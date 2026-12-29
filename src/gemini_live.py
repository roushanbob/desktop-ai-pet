"""Gemini Live API (WebSocket real-time voice + vision + auto-model fallback + optional idle timeout) & Flash text client."""

from __future__ import annotations

import asyncio
import collections
from contextlib import asynccontextmanager, nullcontext
import math
import logging
from src.audio_stream import CAPTURE_QUEUE_BLOCKS, Stream
import queue
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Deque, Dict, List, Optional

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:  # Allows running pure-Python tests without Qt installed
    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass
        def emit(self, *args, **kwargs):
            pass

from src.config import AppSettings, DEFAULT_LIVE_MODELS
from src import compat, speech_text
from src.screen_overlay import CaptureBundle, capture_live_frame
from src.voice_dsp import Interruption
from src.voice_latency import VoiceWarmup, HybridVad, PlaybackBuffer

logger = logging.getLogger(__name__)

MIC_SAMPLE_RATE = 16000
SPK_SAMPLE_RATE = 24000
MIC_CHUNK_FRAMES = 320  # 20 ms at 16 kHz
SPK_CHUNK_FRAMES = 480  # 20 ms at 24 kHz
QUOTA_COOLDOWN_SECONDS = 600  # Remember exhausted Live model for 10 min before retrying
SPEAKER_ECHO_TAIL_SECONDS = 0.15  # Short echo-tail guard after speaker finishes
HEADPHONE_ECHO_TAIL_SECONDS = 0.08
INITIAL_CUE_MUTE_SECONDS = 0.0    # Manual activation has no chime to clip the first syllable.


def is_quota_or_capacity_error(err_text: str) -> bool:
    """Return True if an exception message indicates quota/rate-limit/capacity exhaustion."""
    low = (err_text or "").lower()
    markers = (
        "429",
        "resource_exhausted",
        "quota",
        "rate limit",
        "exceeded",
        "1011",
        "service is currently unavailable",
        "overloaded",
    )
    return any(m in low for m in markers)


def build_live_model_candidates(
    preferred: str,
    exhausted_map: Dict[str, float],
    now: Optional[float] = None,
    available=None,
) -> List[str]:
    """Order Live models starting with preferred, skipping recently quota-exhausted models."""
    ts = now if now is not None else time.time()
    ordered = [] if available is not None or preferred == "Auto" else [preferred]
    for m in DEFAULT_LIVE_MODELS if available is None else available:
        if m not in ordered:
            ordered.append(m)
    return [
        m for m in ordered
        if (ts - exhausted_map.get(m, float("-inf"))) >= QUOTA_COOLDOWN_SECONDS
    ]


@dataclass
class _ChatTurn:
    role: str  # "user" | "model"
    text: str
    ts: float


class GeminiTextClient:
    """Fast streaming text + screenshot Q&A client with 10-min memory."""

    def __init__(self, settings: AppSettings, memory_engine=None, tool_executor=None):
        self._settings = settings
        self._memory = memory_engine
        self._tools = tool_executor
        self._image_stop = threading.Event()
        self._current_stop = threading.Event()
        self._history: Deque[_ChatTurn] = collections.deque(maxlen=20)
        self._lock = threading.Lock()

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings

    def cancel_pending(self):
        with self._lock:
            self._current_stop.set()
            self._image_stop.set()

    def cancel_images(self):
        self._image_stop.set()

    def clear_history(self) -> None:
        with self._lock:
            self._current_stop.set()
            self._history.clear()
        if self._memory is not None:
            self._memory.clear_conversations()

    def recap_draft(self):
        """Build a reviewable local extract from recent text-only turns."""
        with self._lock:
            self._prune_expired_history()
            recent = list(self._history)[-6:]
        lines = []
        for turn in recent:
            text = " ".join(turn.text.split())
            line = text.split(". ")[0][:95]
            lines.append(("Q • " if turn.role=="user" else "A • ")+line)
        return "\n".join(lines)

    def _prune_expired_history(self) -> None:
        ttl = max(60, int(self._settings.session_memory_minutes) * 60)
        cutoff = time.time() - ttl
        while self._history and self._history[0].ts < cutoff:
            self._history.popleft()

    def stream_reply(
        self,
        prompt: str,
        capture: Optional[CaptureBundle],
        on_chunk: Callable[[str], None],
        on_done: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        """Run a streaming Gemini Flash request on a background thread with automatic text-model fallback."""

        settings = self._settings
        stop = threading.Event()
        self._current_stop = stop
        if capture is not None:
            self._image_stop = stop

        def _worker():
            api_key = settings.effective_api_key()
            if not api_key:
                on_error("Gemini API key is missing. Open Settings to add your key.")
                return

            try:
                from google.genai import types
            except ImportError:
                on_error("google-genai package is not installed. Run: pip install google-genai")
                return

            with self._lock:
                self._prune_expired_history()
                recent = list(self._history)

            contents: List[types.Content] = []
            for turn in recent:
                contents.append(
                    types.Content(
                        role=turn.role,
                        parts=[types.Part.from_text(text=turn.text)],
                    )
                )

            user_parts: List[types.Part] = []
            if capture is not None:
                user_parts.append(
                    types.Part.from_bytes(data=capture.full_jpeg, mime_type="image/jpeg")
                )
                if capture.crop_jpeg:
                    user_parts.append(
                        types.Part.from_bytes(data=capture.crop_jpeg, mime_type="image/jpeg")
                    )
                kind_note = (
                    "Image 1 is the full screen with a glowing cyan underline; Image 2 is a 2x zoomed close-up of the underlined area."
                    if capture.mode in ("underline", "area") and capture.crop_jpeg
                    else ("The user shared a highlighted screen area." if capture.mode in ("underline", "area") else "The user shared an approved screen view.")
                )
                prompt_text = f"[Approved screen #{capture.capture_id}. {kind_note}]\n{prompt}"
            else:
                prompt_text = prompt

            user_parts.append(types.Part.from_text(text=prompt_text))
            contents.append(types.Content(role="user", parts=user_parts))

            extra_ctx = ""
            detected_lang = None
            if self._memory is not None:
                with self._lock:
                    if stop.is_set():
                        return
                    detected_lang = self._memory.record_turn("user", prompt, source="text", trigger_extract=False)
                extra_ctx = self._memory.build_prompt_context(query=prompt, include_recent_history=not recent)

            language = speech_text.reply_language(prompt, settings.language, detected_lang or "hinglish")
            config_kwargs = dict(
                system_instruction=settings.build_system_instruction(
                    extra_context=extra_ctx,
                    detected_language=detected_lang,
                ) + speech_text.turn_rule(language, auto=settings.language == "Auto"),
                temperature=0.6,
            )
            if self._tools is not None:
                config_kwargs["tools"] = self._tools.build_flash_tools()

            collected = []
            # Outlives a retry: a reminder already set must not be set again.
            turn_contents = list(contents)
            try:
                with compat.client_for(api_key) as client:
                    def request(model):
                        if stop.is_set():
                            raise RuntimeError("Cancelled")
                        config = types.GenerateContentConfig(
                            **config_kwargs, thinking_config=compat.fast_thinking(model))
                        for _round in range(4):
                            if stop.is_set():
                                raise RuntimeError("Cancelled")
                            pending_calls = []
                            for chunk in client.models.generate_content_stream(
                                model=model, contents=turn_contents, config=config
                            ):
                                if stop.is_set():
                                    raise RuntimeError("Cancelled")
                                fcs = getattr(chunk, "function_calls", None)
                                if fcs:
                                    pending_calls.extend(fcs)
                                if chunk.text:
                                    collected.append(chunk.text)
                                    on_chunk(chunk.text)
                            if not pending_calls or self._tools is None:
                                break
                            model_parts = [
                                types.Part.from_function_call(name=fc.name, args=dict(fc.args or {}))
                                for fc in pending_calls
                            ]
                            turn_contents.append(types.Content(role="model", parts=model_parts))
                            resp_parts = []
                            for fc in pending_calls:
                                if stop.is_set():
                                    raise RuntimeError("Cancelled")
                                result = self._tools.execute(fc.name, dict(fc.args or {}))
                                resp_parts.append(
                                    types.Part.from_function_response(name=fc.name, response=result)
                                )
                            turn_contents.append(types.Content(role="user", parts=resp_parts))
                        return "".join(collected).strip()

                    full_reply = compat.run_text(settings, request, lambda: bool(collected), stopped=stop.is_set)
                with self._lock:
                    if capture is None and settings is self._settings and not stop.is_set():
                        now = time.time()
                        self._history.append(_ChatTurn("user", prompt, now))
                        self._history.append(_ChatTurn("model", full_reply, now))
                    if self._memory is not None and not stop.is_set() and full_reply:
                        self._memory.record_turn("model", full_reply, source="text", trigger_extract=False)
                        self._memory.extract_when_due()
                on_done(full_reply)
            except Exception as exc:
                on_error("Image request cancelled." if stop.is_set() else compat.explain(exc))

        threading.Thread(target=_worker, name="GeminiFlashStream", daemon=True).start()


@asynccontextmanager
async def _preparing(warmup, settings):
    """Own the cold-start task even if the connection handshake fails."""
    task = asyncio.create_task(warmup.take(settings))
    try:
        yield task
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def _dbfs(pcm):
    import numpy as np
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    power = float(x @ x) / max(1, len(x))
    return max(-96, round(10 * math.log10(max(power, 0.01) / 32768**2)))


def use_full_duplex(settings):
    """On speakers, confirm a local near-end interruption before sending speech."""
    return settings.audio_mode == "Headphones" and settings.full_duplex and settings.barge_in_enabled


class GeminiLiveManager(QObject):
    """Real-time voice and vision with model fallback and an optional idle timeout."""

    state_changed = Signal(str)
    mic_level = Signal(int, int, int)
    _transcript_event = Signal(int, str, str)
    user_transcript = Signal(str)
    assistant_transcript = Signal(str)
    interrupted = Signal()
    turn_finished = Signal()
    reply_completed = Signal()
    status_message = Signal(str)
    error_occurred = Signal(str)
    quota_exhausted = Signal(object, str)  # (CaptureBundle | None, prompt_hint) -> trigger free TTS fallback

    def __init__(self, settings: AppSettings, parent=None, memory_engine=None, tool_executor=None):
        super().__init__(parent)
        self._settings = settings
        self._memory = memory_engine
        self._tools = tool_executor
        self._history_epoch = 0
        self._transcript_event.connect(self._deliver_transcript)
        self._live_user_buf: List[str] = []
        self._live_model_buf: List[str] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._pending_restart = None
        self._suppress_since = 0.0
        self._stop_event = threading.Event()
        self._session_lock = threading.RLock()
        self._restarting = False
        self._session_active = False
        self._had_image = False
        self._resumption_handle: Optional[str] = None
        self._resumption_ts: float = 0.0
        self._last_disconnect_ts: float = 0.0
        self._cleared = False
        self._exhausted_models: Dict[str, float] = {}

        self._out_media_queue: Optional[asyncio.Queue] = None
        self._live_screen_enabled: bool = False
        self._live_screen_event: Optional[asyncio.Event] = None
        self._play_generation = 0
        self._playback_queue = queue.Queue(maxsize=250)
        self.want_low = lambda: False
        self._switch_mode = False
        self._warmup = VoiceWarmup()
        self._preloading = False
        self._server_only = set()
        self._pending_initial_bundle: Optional[CaptureBundle] = None
        self._pending_initial_prompt: str = ""
        self._latest = (None, "")
        self._speaker_active_until: float = 0.0
        self._suppress_playback_until_turn_end: bool = False
        self._active_out_stream = None
        self.mic_drops = 0
        self._output_only = False

    def _deliver_transcript(self, epoch, role, text):
        if epoch == self._history_epoch:
            (self.user_transcript if role == "user" else self.assistant_transcript).emit(text)

    def clear_history(self) -> None:
        """Invalidate the old turn before removing persistent history."""
        with self._session_lock:
            self._cleared = True
            self._pending_restart = None
            self._history_epoch += 1
            self._resumption_handle = None
            self._live_user_buf.clear()
            self._live_model_buf.clear()
            if self.is_active():
                self.stop_session()

    def update_settings(self, settings: AppSettings) -> None:
        self._exhausted_models.clear()
        self._resumption_handle = None
        self._settings = settings

    def preload(self):
        """Prepare unused local processors only. No API call or device access."""
        self._preloading = True
        if not self._settings.prefer_fallback_voice:
            self._warmup.prepare(self._settings)

    def suspend_preload(self):
        """Release only standby processors. A live session owns its own pair."""
        with self._session_lock:
            self._preloading = False
            self._warmup.discard()

    def close_preload(self):
        self._preloading = False
        self._warmup.close()

    def _models_for_session(self):
        # Discovery is lazy: no ListModels round trip on a working Auto path.
        previous = self._settings.last_live_model
        tried = set()
        if (self._settings.live_model == "Auto" and
                re.fullmatch(r"gemini-[a-zA-Z0-9._-]{1,150}", previous) and
                build_live_model_candidates("Auto", self._exhausted_models, available=[previous])):
            tried.add(previous)
            yield previous
        if self._stop_event.is_set():
            return
        available = compat.candidates(self._settings, "live")
        for model in build_live_model_candidates(
                self._settings.live_model, self._exhausted_models, available=available):
            if model not in tried:
                tried.add(model)
                yield model
        # The first pass may have started before the background catalog was ready.
        # Refresh once on an exhausted default list. Never replay a successful turn.
        if self._stop_event.is_set() or not tried.intersection(DEFAULT_LIVE_MODELS):
            return
        try:
            catalog = compat.discover(self._settings.effective_api_key())
        except Exception:
            return
        for model in build_live_model_candidates(
                self._settings.live_model, self._exhausted_models,
                available=compat.ordered(self._settings, "live", catalog)):
            if model not in tried and not self._stop_event.is_set():
                yield model

    def _flush_live_transcripts(self) -> None:
        with self._session_lock:
            if self._cleared:
                self._live_user_buf.clear()
                self._live_model_buf.clear()
                return
            self._commit_transcripts()

    def _commit_transcripts(self) -> None:
        """Persist buffered Live user & assistant speech transcripts into MemoryEngine."""
        user_text = speech_text.display(speech_text.joined(self._live_user_buf))
        language = speech_text.reply_language(user_text, self._settings.language) if user_text else None
        model_text = speech_text.display(speech_text.joined(self._live_model_buf), language)
        self._live_user_buf.clear()
        self._live_model_buf.clear()
        if self._memory is None:
            return
        if user_text:
            self._memory.record_turn("user", user_text, source="live", trigger_extract=False)
        if model_text:
            self._memory.record_turn("model", model_text, source="live", trigger_extract=False)
        if user_text:
            self._memory.extract_when_due()

    async def _handle_tool_call(self, session, tool_call) -> None:
        """Execute Gemini Live function calls locally and send FunctionResponses back."""
        if self._tools is None or tool_call is None:
            return
        calls = getattr(tool_call, "function_calls", None) or []
        if not calls:
            return
        responses = []
        try:
            from google.genai import types
        except ImportError:
            types = None
        for fc in calls:
            name = getattr(fc, "name", "")
            call_id = getattr(fc, "id", None)
            args = dict(getattr(fc, "args", None) or {})
            # Windows controls and YouTube search take seconds. Off the event loop
            # the mic keeps streaming and an interruption still works.
            result = await asyncio.to_thread(self._tools.execute, name, args)
            if name == "set_reminder" and result.get("ok"):
                self.status_message.emit(f"Reminder set: {result.get('title', '')}")
            if types is not None:
                responses.append(types.FunctionResponse(id=call_id, name=name, response=result))
            else:
                responses.append({"id": call_id, "name": name, "response": result})
        if responses:
            await session.send_tool_response(function_responses=responses)

    def is_active(self) -> bool:
        with self._session_lock:
            return self._session_active or bool(self._thread and self._thread.is_alive())

    def is_live_screen_enabled(self) -> bool:
        return self._live_screen_enabled

    def set_live_screen_enabled(self, enabled: bool) -> None:
        """Enable or disable continuous live screen streaming during an active Gemini Live session."""
        flag = bool(enabled and not self._settings.privacy_locked and self._settings.screen_mode != "Privacy Mode")
        self._live_screen_enabled = flag
        if flag:
            self._had_image = True
            self._resumption_handle = None
        loop = self._loop
        ev = self._live_screen_event
        if loop and loop.is_running() and ev is not None:
            try:
                if flag:
                    loop.call_soon_threadsafe(ev.set)
                else:
                    loop.call_soon_threadsafe(ev.clear)
            except RuntimeError:
                pass

    def start_session(
        self,
        initial_bundle: Optional[CaptureBundle] = None,
        initial_prompt: str = "",
        reset_context: bool = False,
        output_only: bool = False,
    ) -> None:
        """Start a Live session, optionally as a mic-free highlight explanation."""
        if reset_context:
            self._resumption_handle = None
            self._resumption_ts = 0.0

        with self._session_lock:
            if self._settings.privacy_locked or (initial_bundle is not None and self._settings.screen_mode == "Privacy Mode"):
                self.state_changed.emit("idle")
                return
            if self._session_active or (self._thread is not None and self._thread.is_alive()):
                if self._stop_event.is_set():
                    # Only a fresh explicit start may queue a restart. A delayed
                    # image from a stopped session must never reopen a mic.
                    if initial_bundle is None and not output_only:
                        self._pending_restart = (None, "", reset_context, False)
                    return
                if initial_bundle is not None:
                    self.send_screen_bundle(initial_bundle, initial_prompt)
                return

            api_key = self._settings.effective_api_key()
            if not api_key:
                self.error_occurred.emit("Gemini API key is missing. Open Settings to add your key.")
                self.state_changed.emit("idle")
                return

            self._pending_restart = None
            self._stop_event.clear()
            self._output_only = output_only
            self._cleared = False
            self._had_image = initial_bundle is not None
            if self._had_image:
                self._resumption_handle = None
            self._latest = (initial_bundle, initial_prompt)
            self._pending_initial_bundle = initial_bundle
            self._pending_initial_prompt = initial_prompt
            self._drain_playback()

            self._thread = threading.Thread(
                target=self._run_async_thread,
                name="GeminiLiveThread",
                daemon=True,
            )
            self._thread.start()

    def stop_session(self, wait: bool = False) -> None:
        """Close the active Gemini Live session and release audio devices."""
        with self._session_lock:
            self._pending_restart = None
            self._stop_event.set()
            self._live_screen_enabled = False
            loop = self._loop
            thread = self._thread
        self._drain_playback()
        if loop and loop.is_running():
            try:
                loop.call_soon_threadsafe(self._cancel_loop_tasks)
            except Exception:
                pass
        if wait and thread is not None and thread is not threading.current_thread() and thread.is_alive():
            thread.join(timeout=2.0)

    def _enqueue_latest_bundle_on_loop(self, bundle: CaptureBundle, prompt_hint: str) -> None:
        if not self._out_media_queue:
            return
        while True:
            try:
                self._out_media_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        self._out_media_queue.put_nowait(("bundle", bundle, prompt_hint))

    def send_screen_bundle(self, bundle: CaptureBundle, prompt_hint: str = "") -> None:
        """Queue one approved view. Never restart a stopped session from a delayed callback."""
        if self._stop_event.is_set() or not self.is_active() or self._settings.privacy_locked or self._settings.screen_mode == "Privacy Mode":
            return
        self._drain_playback()
        self._had_image = True
        self._resumption_handle = None
        self._latest = (bundle, prompt_hint)
        if not self._session_active:
            if self._thread and self._thread.is_alive():
                self._pending_initial_bundle, self._pending_initial_prompt = self._latest
            return
        loop = self._loop
        if loop and self._out_media_queue:
            try:
                loop.call_soon_threadsafe(self._enqueue_latest_bundle_on_loop, bundle, prompt_hint)
            except RuntimeError:
                self._latest = (None, "")
                self.error_occurred.emit("Voice session closed. Please select the image again.")

    def inject_proactive_text(self, text: str) -> bool:
        """Inject a proactive reminder prompt into an already-active Live session."""
        if not self._session_active or self._output_only or self._settings.voice_one_turn or not text:
            return False
        loop = self._loop
        if loop and self._out_media_queue:
            try:
                loop.call_soon_threadsafe(self._out_media_queue.put_nowait, ("proactive", None, text))
                return True
            except RuntimeError:
                return False
        return False

    def _drain_playback(self) -> None:
        self._play_generation += 1
        self._speaker_active_until = 0.0
        while True:
            try:
                self._playback_queue.get_nowait()
            except queue.Empty:
                break

    def is_mic_muted_for_echo(self, now: Optional[float] = None) -> bool:
        """Return True while speaker is playing or within echo-tail guard window."""
        ts = now if now is not None else time.monotonic()
        return (not self._playback_queue.empty()) or (ts < self._speaker_active_until)

    def is_speaking(self) -> bool:
        """Return True while Live speaker audio is actively playing."""
        return self._session_active and self.is_mic_muted_for_echo()

    def interrupt_speech(self) -> bool:
        """Immediately hard-cut AI playback (barge-in), drop stale in-flight audio, and return to listening."""
        if not self._session_active:
            return False
        was_speaking = self.is_mic_muted_for_echo()
        self._suppress_playback_until_turn_end = True
        self._suppress_since = time.monotonic()
        self._drain_playback()
        out = self._active_out_stream
        if out is not None:
            abort = getattr(out, "abort", None)
            if callable(abort):
                try:
                    abort()
                except Exception:
                    pass
        if was_speaking:
            self.interrupted.emit()
            self.state_changed.emit("listening")
            self.status_message.emit("Interrupted — listening...")
        return was_speaking

    def _cancel_loop_tasks(self) -> None:
        if not self._loop:
            return
        for task in asyncio.all_tasks(self._loop):
            # The owner waits for a pending stream reopen before closing it.
            if task.get_name() != "MicReopen":
                task.cancel()

    def _run_async_thread(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._switch_mode = False
        handoff_to_fallback = False
        retried = False
        try:
            for model_name in self._models_for_session():
                if self._stop_event.is_set():
                    return
                if getattr(self, "_resume_model", None) != model_name:
                    self._resumption_handle = None
                self._resume_model = model_name
                while not self._stop_event.is_set():
                    self._pending_initial_bundle, self._pending_initial_prompt = self._latest
                    had_handle = bool(self._resumption_handle)
                    try:
                        self._loop.run_until_complete(self._live_session_main(model_name))
                        return
                    except asyncio.CancelledError:
                        return
                    except Exception as exc:
                        self._session_active = False
                        self._drain_playback()
                        if self._stop_event.is_set():
                            return
                        detail = str(exc).replace("_", "").lower()
                        if ("audiostreamend" in detail and model_name not in self._server_only
                                and self._settings.hybrid_vad):
                            self._server_only.add(model_name)
                            self._resumption_handle = None
                            self.status_message.emit("Using automatic VAD. Please repeat the question.")
                            continue
                        if compat.rejects_thinking(exc, model_name):
                            self._resumption_handle = None
                            continue
                        if had_handle and ("1008" in str(exc) or "already connected" in str(exc).lower()):
                            self._resumption_handle = None
                            if not retried:
                                retried = True
                                continue
                        if compat.retryable(exc) and not retried:
                            retried = True
                            self.status_message.emit("Reconnecting to Gemini…")
                            self._stop_event.wait(0.75)
                            continue
                        if not compat.switchable(exc):
                            raise
                        if model_name == self._settings.last_live_model:
                            self._settings.last_live_model = ""
                            compat.forget_catalog(self._settings.effective_api_key())
                        self._exhausted_models[model_name] = time.time()
                        self._resumption_handle = None
                        self.status_message.emit(compat.explain(exc))
                        break
            handoff_to_fallback = not self._stop_event.is_set()
        except Exception as exc:
            if not self._stop_event.is_set():
                self.error_occurred.emit(compat.explain(exc))
        finally:
            self._session_active = False
            self._last_disconnect_ts = time.time()
            self._drain_playback()
            try:
                self._loop.close()
            except Exception:
                pass
            self._loop = None

            self._out_media_queue = None
            self._live_screen_event = None
            if self._had_image or self._cleared or self._stop_event.is_set():
                self._resumption_handle = None
            self._live_screen_enabled = False
            with self._session_lock:
                self._latest = (None, "")
                self._pending_initial_bundle = None
                self._pending_initial_prompt = ""
                self._output_only = False
                restart, self._pending_restart = self._pending_restart, None
                if self._thread is threading.current_thread():
                    self._thread = None
                if restart is not None and not self._settings.privacy_locked:
                    self.start_session(*restart)
                else:
                    if self._preloading and not handoff_to_fallback:
                        self._warmup.prepare(self._settings)
                    if handoff_to_fallback and not self._stop_event.is_set():
                        self.error_occurred.emit("Live voice quota/model unavailable. Check API key or try again shortly.")
                    self.state_changed.emit("idle")

    def _get_valid_resumption_handle(self) -> Optional[str]:
        now = time.time()
        if (now - self._last_disconnect_ts) < 2.5:
            return None
        ttl = max(60, int(self._settings.session_memory_minutes) * 60)
        if self._resumption_handle and (now - self._resumption_ts) <= ttl:
            return self._resumption_handle
        return None

    async def _live_session_main(self, model_name: str) -> None:
        try:
            import sounddevice as sd
            from google.genai import types
        except ImportError as exc:
            self.error_occurred.emit(f"Missing dependency for Live voice: {exc.name}")
            return

        from src.audio_quality import Speaker, Tempo
        self.mic_drops = 0
        self._suppress_playback_until_turn_end = False
        self._suppress_since = 0.0
        hybrid = HybridVad(self._settings)
        if model_name in self._server_only or "duplex" in model_name:
            hybrid.enabled = False
        pacing = PlaybackBuffer()
        client = compat.client_for(self._settings.effective_api_key())

        handle = self._get_valid_resumption_handle()
        sys_inst = None
        if self._memory is not None:
            extra_ctx = self._memory.build_prompt_context(include_recent_history=True)
            sys_inst = self._settings.build_system_instruction(
                extra_context=extra_ctx,
                detected_language=self._memory.effective_language(use_last_turn=False),
            )
        live_tools = self._tools.live_tools_payload() if self._tools is not None and not self._output_only else None
        live_config = compat.live_config(
            self._settings,
            handle,
            system_instruction=sys_inst,
            tools=live_tools,
            model=model_name,
        )

        self._out_media_queue = asyncio.Queue()
        self._live_screen_event = asyncio.Event()
        if self._live_screen_enabled:
            self._live_screen_event.set()
        # Keep the normal 240 ms latency bound. Allow up to 3 s during
        # serialised screenshot transfer, then drain the backlog in order.
        media_capacity = 150
        mic_async_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=media_capacity)
        draining = False
        ready = False
        muted = False
        media_idle_event = asyncio.Event()
        media_idle_event.set()
        reply_done = asyncio.Event()
        loop = asyncio.get_running_loop()
        session_started_ts = time.monotonic()
        last_activity_ts = [session_started_ts]
        idle_limit = 60 if self._output_only else max(0, int(self._settings.live_idle_timeout_seconds))

        history_epoch = self._history_epoch
        output_only = self._output_only
        single_reply = output_only or self._settings.voice_one_turn
        input_finished = threading.Event()
        self.state_changed.emit("output" if output_only else "connecting")
        self.status_message.emit(f"Connecting to {model_name}..." + (" • mic OFF" if output_only else ""))

        # Warm up Silero VAD + WebRTC DSP in parallel with WebSocket handshake.
        async with _preparing(self._warmup, self._settings) as warmup_task, client.aio as api, api.live.connect(
            model=model_name,
            config=live_config,
        ) as session:
            if self._stop_event.is_set():
                warmup_task.cancel()
                return
            echo, cleaner = await warmup_task
            if self._stop_event.is_set():
                return
            self._session_active = True
            now_mono = time.monotonic()
            last_activity_ts[0] = now_mono
            self._speaker_active_until = now_mono + INITIAL_CUE_MUTE_SECONDS


            if self._pending_initial_bundle is not None:
                await self._out_media_queue.put(
                    ("bundle", self._pending_initial_bundle, self._pending_initial_prompt)
                )
                self._pending_initial_bundle = None
                self._pending_initial_prompt = ""

            speaker_stop = threading.Event()

            echo_tail = (
                HEADPHONE_ECHO_TAIL_SECONDS
                if getattr(self._settings, "audio_mode", "Auto") == "Headphones"
                else SPEAKER_ECHO_TAIL_SECONDS
            )
            headphones = self._settings.audio_mode == "Headphones"
            gate = Interruption(headphones)
            duplex = use_full_duplex(self._settings)

            def _speaker_worker():
                try:
                    with Stream(sd.RawOutputStream, playback=True,
                        samplerate=SPK_SAMPLE_RATE,
                        channels=1,
                        dtype="int16",
                        blocksize=SPK_CHUNK_FRAMES,
                    ) as out_stream:
                        self._active_out_stream = out_stream
                        echo.output_ms = getattr(out_stream, "latency_ms", 0)
                        generation=self._play_generation
                        tempo,renderer=Tempo(self._settings),Speaker(self._settings)
                        fresh = True
                        pending = None
                        while not speaker_stop.is_set() and not self._stop_event.is_set():
                            try:
                                if pending is not None:
                                    packet, pending = pending, None
                                else:
                                    try:
                                        packet = self._playback_queue.get_nowait()
                                    except queue.Empty:
                                        # Re-evaluate the buffer after an underrun even
                                        # if the next packet arrives within 50 ms.
                                        fresh = True
                                        packet = self._playback_queue.get(timeout=.05)
                            except queue.Empty:
                                packet = (self._play_generation, b"")
                            packet_generation, block = packet
                            if packet_generation != self._play_generation:
                                continue
                            if generation != packet_generation:
                                generation = packet_generation
                                tempo, renderer = Tempo(self._settings), Speaker(self._settings)
                                fresh = True
                            if fresh and block:
                                # Only hold undersized initial packets. Do not join
                                # a packet from a new reply onto interrupted audio.
                                wait = pacing.first_wait(len(block))
                                if wait > 0:
                                    try:
                                        extra = self._playback_queue.get(timeout=wait)
                                        if extra[0] != generation:
                                            pending = extra
                                            continue
                                        block += extra[1]
                                    except queue.Empty:
                                        pass
                            fresh = not block
                            rendered=tempo.push(block)
                            for offset in range(0,len(rendered),SPK_CHUNK_FRAMES*2):
                                if generation!=self._play_generation or speaker_stop.is_set() or self._stop_event.is_set():
                                    break
                                chunk=renderer.process(rendered[offset:offset+SPK_CHUNK_FRAMES*2])
                                self._speaker_active_until=time.monotonic()+.02+echo_tail+echo.output_ms/1000
                                if cleaner.echo and cleaner.apm:
                                    echo.feed(chunk)
                                try:
                                    out_stream.write(chunk)
                                except Exception:
                                    if generation!=self._play_generation:
                                        break
                                    raise
                except Exception:
                    logger.exception("Live playback error")
                    speaker_stop.set()
                finally:
                    self._active_out_stream = None

            speaker_thread = threading.Thread(target=_speaker_worker, name="LiveSpeaker", daemon=True)

            def enqueue_mic(chunk):
                nonlocal draining
                if self._stop_event.is_set() or input_finished.is_set():
                    return
                if not media_idle_event.is_set():
                    draining = True
                limit = media_capacity if draining else CAPTURE_QUEUE_BLOCKS
                if mic_async_queue.qsize() >= limit:
                    mic_async_queue.get_nowait()
                    self.mic_drops += 1
                # Retain the capture-time guard across an image upload.
                guarded = self.is_mic_muted_for_echo() and (
                    not self._settings.barge_in_enabled or
                    (not headphones and not (cleaner.apm and cleaner.detector)))
                mic_async_queue.put_nowait((chunk, guarded))

            def _mic_callback(indata, frames, time_info, status):
                if not self._stop_event.is_set() and not input_finished.is_set() and not speaker_stop.is_set():
                    try:
                        loop.call_soon_threadsafe(enqueue_mic,bytes(indata))
                    except RuntimeError:
                        pass

            mic_stream = nullcontext() if output_only else Stream(sd.RawInputStream,
                settings=self._settings,
                samplerate=MIC_SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=MIC_CHUNK_FRAMES,
                callback=_mic_callback,
            )

            def input_state():
                if not ready or input_finished.is_set() or self._stop_event.is_set():
                    return
                if not media_idle_event.is_set():
                    self.state_changed.emit("uploading")
                elif muted:
                    self.state_changed.emit("silent")
                    self.status_message.emit("No mic signal • check mute, input and Windows access")
                else:
                    self.state_changed.emit("listening")
                    info = getattr(cleaner, "description", "Mic ON")
                    if self._settings.barge_in_enabled and not headphones and not (cleaner.apm and cleaner.detector):
                        info += " • speaker interrupt unavailable"
                    elif self._settings.barge_in_enabled and duplex:
                        info += " • full duplex"
                    if hybrid.enabled and cleaner.detector is not None:
                        info += " • Hybrid VAD"
                    self.status_message.emit(f"Listening • {info}")

            async def _send_mic_loop():
                nonlocal ready, muted, draining
                async def send(data):
                    if not self._stop_event.is_set() and not input_finished.is_set():
                        await session.send_realtime_input(
                            audio=types.Blob(data=data, mime_type="audio/pcm;rate=16000")
                        )

                def reopen():
                    if getattr(mic_stream, "cancellable_recovery", False):
                        return mic_stream.recover(self._stop_event)
                    return mic_stream.recover()

                stream_ended = False
                zero_frames = levels = previous_drops = 0
                last_engine = (bool(cleaner.apm), bool(cleaner.detector))
                while not self._stop_event.is_set():
                    if speaker_stop.is_set():
                        raise RuntimeError("Audio device failed (speaker)")
                    if (self._suppress_playback_until_turn_end and self._suppress_since
                            and time.monotonic() - self._suppress_since > 2.5):
                        self._suppress_playback_until_turn_end = False
                    if input_finished.is_set():
                        # _after_playback owns shutdown. No reopen or sends here.
                        await asyncio.Event().wait()
                    await media_idle_event.wait()
                    try:
                        # Keep the queue read in the sender task. wait_for can
                        # consume an external cancellation as a packet arrives.
                        if getattr(mic_stream, "pump_failed", False):
                            raise asyncio.TimeoutError()
                        async with asyncio.timeout(2.5):
                            chunk, guarded = await mic_async_queue.get()
                    except asyncio.TimeoutError:
                        if not self._stop_event.is_set() and not input_finished.is_set() and media_idle_event.is_set():
                            ready = muted = stream_ended = False
                            zero_frames = 0
                            self.state_changed.emit("recovering")
                            self.status_message.emit("No microphone packets • reopening input…")
                            recovery = asyncio.create_task(asyncio.to_thread(reopen), name="MicReopen")
                            try:
                                await asyncio.shield(recovery)
                            except asyncio.CancelledError:
                                await recovery
                                raise
                            gate.reset()
                            hybrid.reset()
                            echo.clear()
                            echo.input_ms = getattr(mic_stream, "latency_ms", 0)
                        continue
                    await media_idle_event.wait()
                    if input_finished.is_set() or self._stop_event.is_set():
                        continue
                    if mic_async_queue.qsize() < CAPTURE_QUEUE_BLOCKS:
                        draining = False
                    drops = self.mic_drops + getattr(mic_stream, "dropped", 0) + getattr(mic_stream, "overflows", 0)
                    if drops != previous_drops:
                        previous_drops = drops
                        gate.reset()
                        hybrid.reset()
                    playing = self.is_mic_muted_for_echo()
                    zero_frames = zero_frames + 1 if not any(chunk) else 0
                    was_muted = muted
                    muted = zero_frames >= 125
                    first = not ready
                    ready = True
                    if not playing and (first or muted != was_muted):
                        input_state()
                    if playing:
                        hybrid.reset()
                        stream_ended = False
                    if guarded or (playing and not self._settings.barge_in_enabled):
                        await send(bytes(len(chunk)))
                        continue
                    enhanced = cleaner.process(chunk)
                    engine = (bool(cleaner.apm), bool(cleaner.detector))
                    if engine != last_engine:
                        last_engine = engine
                        if playing:
                            self.status_message.emit("Audio processing changed • " + cleaner.description)
                        else:
                            input_state()
                    levels += 1
                    if levels % 10 == 1:
                        self.mic_level.emit(_dbfs(chunk), _dbfs(enhanced), drops)
                    if playing:
                        # Speaker interruption is safe only with functioning AEC + VAD.
                        if not headphones and (not cleaner.apm or not cleaner.detector):
                            gate.reset()
                            await send(bytes(len(chunk)))
                            continue
                        lead = gate.push(enhanced, cleaner)
                        if duplex:
                            # Each cleaned packet reaches Gemini exactly once. Server VAD
                            # and the local gate can both interrupt speaker playback.
                            await send(enhanced)
                            if cleaner.active:
                                last_activity_ts[0] = time.monotonic()
                        if lead is None:
                            if not duplex:
                                await send(bytes(len(chunk)))
                            continue
                        completed = reply_done.is_set()
                        if not single_reply:
                            reply_done.clear()
                        self.interrupt_speech()
                        if completed:
                            self._suppress_playback_until_turn_end = False
                        echo.trim_to_tail(echo.output_ms)
                        last_activity_ts[0] = time.monotonic()
                        if not duplex:
                            for part in lead:
                                await send(part)
                    else:
                        gate.reset()
                        if stream_ended:
                            if not cleaner.active and not getattr(cleaner, "onset", 0):
                                continue
                            stream_ended = False
                        if cleaner.active:
                            last_activity_ts[0] = time.monotonic()
                        await send(enhanced)
                        if (not self._stop_event.is_set() and not input_finished.is_set() and media_idle_event.is_set()
                                and not self.is_mic_muted_for_echo()
                                and hybrid.push(cleaner, len(chunk) // 2)):
                            # One separate end marker after the last audio packet.
                            # Silence and ambiguous speech still use server VAD.
                            await hybrid.finish(session)
                            stream_ended = hybrid.enabled

            async def _send_media_loop():
                while not self._stop_event.is_set():
                    kind, bundle, hint = await self._out_media_queue.get()
                    if input_finished.is_set() or self._settings.privacy_locked:
                        continue
                    if kind == "proactive" and hint:
                        last_activity_ts[0] = time.monotonic()
                        if not self._stop_event.is_set():
                            await session.send_realtime_input(text=hint)
                        continue
                    if kind == "bundle" and isinstance(bundle, CaptureBundle):
                        last_activity_ts[0] = time.monotonic()
                        media_idle_event.clear()
                        if not output_only:
                            self.state_changed.emit("uploading")
                            self.status_message.emit("Sending highlight • buffering mic audio")
                        hybrid.reset()
                        gate.reset()
                        try:
                            if self._stop_event.is_set():
                                return
                            if self._latest[0] is bundle:
                                self._latest = (None, "")
                            crop_note = (
                                " The second image is a 2x zoomed close-up of the exact glowing cyan underlined area — use it to read small text accurately."
                                if bundle.crop_jpeg else ""
                            )
                            prompt_text = (
                                f"[NEW SCREENSHOT #{bundle.capture_id} — IGNORE ALL PREVIOUS SCREENSHOTS/WINDOWS. "
                                f"Answer ONLY from THIS brand-new image #{bundle.capture_id}.{crop_note}] {hint}"
                            )
                            sent_atomic = False
                            send_cc = getattr(session, "send_client_content", None)
                            if callable(send_cc):
                                try:
                                    parts = [
                                        types.Part.from_bytes(data=bundle.full_jpeg, mime_type="image/jpeg"),
                                    ]
                                    if bundle.crop_jpeg:
                                        parts.append(
                                            types.Part.from_bytes(data=bundle.crop_jpeg, mime_type="image/jpeg")
                                        )
                                    parts.append(types.Part.from_text(text=prompt_text))
                                    await send_cc(
                                        turns=[types.Content(role="user", parts=parts)],
                                        turn_complete=True,
                                    )
                                    sent_atomic = True
                                except Exception as exc:
                                    logger.debug("send_client_content fallback to realtime_input: %s", exc)
                            if not sent_atomic and not self._stop_event.is_set():
                                # Cold-start settle so realtime video stream registers the first frame before text.
                                age = time.monotonic() - session_started_ts
                                if age < 0.45:
                                    await asyncio.sleep(0.45 - age)
                                await session.send_realtime_input(
                                    video=types.Blob(data=bundle.full_jpeg, mime_type="image/jpeg")
                                )
                                if bundle.crop_jpeg and not self._stop_event.is_set():
                                    await asyncio.sleep(1.05)
                                    await session.send_realtime_input(
                                        video=types.Blob(data=bundle.crop_jpeg, mime_type="image/jpeg")
                                    )
                                if not self._stop_event.is_set():
                                    await asyncio.sleep(0.35)
                                if not self._stop_event.is_set():
                                    await session.send_realtime_input(text=prompt_text)
                        finally:
                            bundle = None
                            media_idle_event.set()
                            if not self.is_mic_muted_for_echo():
                                input_state()

            async def _live_screen_loop():
                """Stream fresh live screen frames (~1.5s) while Screen Vision is ON so Gemini sees page changes."""
                last_fp: Optional[bytes] = None
                last_sent_ts: float = 0.0
                hidden = False
                while not self._stop_event.is_set():
                    if input_finished.is_set():
                        await asyncio.Event().wait()
                    if not self._live_screen_enabled:
                        last_fp = None
                        try:
                            await asyncio.wait_for(self._live_screen_event.wait(), timeout=1.0)
                        except asyncio.TimeoutError:
                            continue
                        if self._stop_event.is_set() or not self._live_screen_enabled:
                            continue
                    await media_idle_event.wait()
                    if self._stop_event.is_set() or not self._live_screen_enabled:
                        continue
                    try:
                        captured = await asyncio.to_thread(
                            capture_live_frame,
                            getattr(self._settings, "blocked_apps", ""),
                        )
                    except Exception as exc:
                        logger.debug("Live screen capture skipped: %s", exc)
                        await asyncio.sleep(1.5)
                        continue
                    if (captured is None) != hidden:
                        hidden = not hidden
                        if hidden:
                            self.status_message.emit("Screen Vision paused • a blocked app is visible")
                    if (captured is not None and not self._stop_event.is_set() and self._live_screen_enabled
                            and not input_finished.is_set() and not self._settings.privacy_locked):
                        frame_jpeg, fp = captured
                        now_m = time.monotonic()
                        changed = True
                        if last_fp is not None and len(fp) == len(last_fp):
                            diff = sum(abs(a - b) for a, b in zip(fp, last_fp)) / float(len(fp))
                            changed = diff >= 3.5
                        if changed or (now_m - last_sent_ts) >= 6.0:
                            self._had_image = True
                            self._resumption_handle = None
                            await session.send_realtime_input(
                                video=types.Blob(data=frame_jpeg, mime_type="image/jpeg")
                            )
                            last_fp = fp
                            last_sent_ts = now_m
                    await asyncio.sleep(1.5)

            async def _speaker_watch():
                while not self._stop_event.is_set():
                    await asyncio.sleep(.1)
                    if speaker_stop.is_set():
                        raise RuntimeError("Audio device failed (speaker)")

            async def _idle_quota_guard():
                """Auto-disconnect Live WebSocket after N seconds of silence to preserve free API quota."""
                if idle_limit <= 0:
                    while not self._stop_event.is_set():
                        await asyncio.sleep(5.0)
                    return
                while not self._stop_event.is_set():
                    await asyncio.sleep(2.0)
                    if (time.monotonic() - last_activity_ts[0]) >= idle_limit:
                        self.status_message.emit(f"Voice auto-paused ({idle_limit}s silence — quota saved)")
                        self._stop_event.set()
                        return

            async def _receive_loop():
                while not self._stop_event.is_set():
                    received = False
                    async for response in session.receive():
                        received = True
                        if self._stop_event.is_set() or self._cleared:
                            return
                        if input_finished.is_set():
                            continue
                        last_activity_ts[0] = time.monotonic()

                        resumption = getattr(response, "session_resumption_update", None)
                        if not self._had_image and resumption and getattr(resumption, "new_handle", None):
                            self._resumption_handle = resumption.new_handle
                            self._resumption_ts = time.time()

                        tc = getattr(response, "tool_call", None)
                        if tc is not None and self._tools is not None and not output_only:
                            await self._handle_tool_call(session, tc)

                        sc = getattr(response, "server_content", None)
                        if sc is None:
                            continue

                        if getattr(sc, "interrupted", False):
                            self._suppress_playback_until_turn_end = False
                            self._drain_playback()
                            hybrid.reset()
                            pacing.end_turn()
                            echo.trim_to_tail(echo.output_ms)
                            gate.reset()
                            reply_done.clear()
                            if self._active_out_stream is not None:
                                try:
                                    self._active_out_stream.abort()
                                except Exception:
                                    logger.debug("Output already closed", exc_info=True)
                            self._flush_live_transcripts()
                            self.interrupted.emit()
                            self.turn_finished.emit()
                            input_state()
                            # Some events also carry the beginning of the new question.
                            next_input = getattr(sc, "input_transcription", None)
                            if next_input and getattr(next_input, "text", None):
                                self._live_user_buf.append(next_input.text)
                                self._transcript_event.emit(history_epoch, "user", next_input.text)
                            continue

                        in_tr = getattr(sc, "input_transcription", None)
                        if in_tr and getattr(in_tr, "text", None):
                            self._suppress_playback_until_turn_end = False
                            self._live_user_buf.append(in_tr.text)
                            self._transcript_event.emit(history_epoch, "user", in_tr.text)

                        out_tr = getattr(sc, "output_transcription", None)
                        if out_tr and getattr(out_tr, "text", None):
                            if not self._suppress_playback_until_turn_end:
                                self._live_model_buf.append(out_tr.text)
                                self._transcript_event.emit(history_epoch, "model", out_tr.text)

                        model_turn = getattr(sc, "model_turn", None)
                        if (model_turn and getattr(model_turn, "parts", None)
                                and not self._suppress_playback_until_turn_end):
                            for part in model_turn.parts:
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    audio = inline.data
                                    if len(audio) <= 4 and not any(audio):
                                        continue
                                    hybrid.reset()
                                    self._settings.last_live_model = model_name
                                    pacing.observe(time.monotonic(), len(audio))
                                    if not self.is_mic_muted_for_echo():
                                        if output_only or not self._settings.barge_in_enabled or (
                                                not headphones and not (cleaner.apm and cleaner.detector)):
                                            policy = "mic OFF" if output_only else "mic guarded"
                                        else:
                                            policy = "full duplex" if duplex else "interrupt available"
                                        self.state_changed.emit("speaking")
                                        self.status_message.emit(f"Speaking • {policy}")
                                    est_dur = len(audio) / float(SPK_SAMPLE_RATE * 2)
                                    self._speaker_active_until = max(
                                        self._speaker_active_until,
                                        time.monotonic() + est_dur + echo_tail,
                                    )
                                    generation = self._play_generation
                                    while (self._playback_queue.full() and not speaker_stop.is_set()
                                           and not self._stop_event.is_set() and generation == self._play_generation):
                                        await asyncio.sleep(.005)
                                    if (generation == self._play_generation and not speaker_stop.is_set()
                                            and not self._stop_event.is_set()):
                                        self._playback_queue.put_nowait((generation, audio))

                        if getattr(sc, "turn_complete", False):
                            if single_reply:
                                # The first reply is final even during local playout.
                                # Shut the capture path before another packet can go out.
                                input_finished.set()
                            pacing.end_turn()
                            hybrid.reset()
                            self._suppress_playback_until_turn_end = False
                            self._flush_live_transcripts()
                            self.reply_completed.emit()
                            self.turn_finished.emit()
                            reply_done.set()
                    if input_finished.is_set():
                        # Do not reconnect a one-turn session while audio drains.
                        await asyncio.Event().wait()
                    if not received and not self._stop_event.is_set():
                        raise ConnectionError("Live stream ended without a response")

            async def _after_playback():
                # Server completion can precede local playback by several seconds.
                # Don't invite the user to speak while the mic is still guarded.
                while not self._stop_event.is_set():
                    await reply_done.wait()
                    if self.is_mic_muted_for_echo():
                        await asyncio.sleep(.02)
                        continue
                    reply_done.clear()
                    if single_reply:
                        return
                    input_state()

            if not output_only:
                self.state_changed.emit("starting")
            speaker_thread.start()
            try:
                with mic_stream:
                    if self._stop_event.is_set():
                        return
                    echo.input_ms = getattr(mic_stream, "latency_ms", 0)
                    tasks = []
                    if not output_only:
                        tasks.append(asyncio.create_task(_send_mic_loop()))
                        tasks.append(asyncio.create_task(_live_screen_loop()))
                    tasks.extend([
                        asyncio.create_task(_send_media_loop()),
                        asyncio.create_task(_receive_loop()),
                        asyncio.create_task(_idle_quota_guard()),
                        asyncio.create_task(_speaker_watch()),
                    ])
                    tasks.append(asyncio.create_task(_after_playback()))
                    try:
                        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                        for task in done:
                            if not task.cancelled():
                                task.result()
                    finally:
                        speaker_stop.set()
                        for task in tasks:
                            if not task.done() and not task.cancelling():
                                task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                speaker_stop.set()
                if self.mic_drops:
                    logger.warning("Dropped %d late mic packets", self.mic_drops)
                speaker_thread.join(timeout=1.0)
                # Never join a stopped or disconnected turn to the next session.
                if self._live_user_buf or self._live_model_buf:
                    self._live_user_buf.clear()
                    self._live_model_buf.clear()
                    self.turn_finished.emit()
