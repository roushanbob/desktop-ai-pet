"""Gemini Live API (WebSocket real-time voice + vision + auto-model fallback + optional idle timeout) & Flash text client."""

from __future__ import annotations

import asyncio
import collections
import logging
from src.audio_stream import Stream
import queue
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
from src import compat
from src.screen_overlay import CaptureBundle, capture_live_frame
from src.voice_fallback import compute_pcm16_rms, enhance_pcm16_chunk

logger = logging.getLogger(__name__)

MIC_SAMPLE_RATE = 16000
SPK_SAMPLE_RATE = 24000
MIC_CHUNK_FRAMES = 1024  # ~64 ms low-latency chunks
SPK_CHUNK_FRAMES = 1200
QUOTA_COOLDOWN_SECONDS = 600  # Remember exhausted Live model for 10 min before retrying
SPEECH_ACTIVITY_RMS = 110.0
SPEAKER_ECHO_TAIL_SECONDS = 0.25  # Short echo-tail guard after speaker finishes
HEADPHONE_ECHO_TAIL_SECONDS = 0.08
INITIAL_CUE_MUTE_SECONDS = 0.0    # Manual activation has no chime to clip the first syllable.
BARGE_IN_RMS = 420.0              # Pre-AGC echo-removed RMS for speaker barge-in
BARGE_IN_HEADPHONE_RMS = 190.0    # Pre-AGC RMS for instant headphone barge-in
BARGE_IN_CONSECUTIVE_CHUNKS = 2   # ~128 ms sustained user speech for snappy, click-safe interrupt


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
        self._history: Deque[_ChatTurn] = collections.deque(maxlen=20)
        self._lock = threading.Lock()

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings

    def cancel_images(self):
        self._image_stop.set()

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()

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
                detected_lang = self._memory.record_turn("user", prompt, source="text", trigger_extract=False)
                extra_ctx = self._memory.build_prompt_context(query=prompt, include_recent_history=not recent)

            config_kwargs = dict(
                system_instruction=settings.build_system_instruction(
                    extra_context=extra_ctx,
                    detected_language=detected_lang,
                ),
                temperature=0.6,
            )
            if self._tools is not None:
                config_kwargs["tools"] = self._tools.build_flash_tools()
            config = types.GenerateContentConfig(**config_kwargs)

            collected = []
            try:
                with compat.client_for(api_key) as client:
                    def request(model):
                        if stop.is_set():
                            raise RuntimeError("Cancelled")
                        turn_contents = list(contents)
                        for _round in range(4):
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
                    if self._memory.is_memory_active() and settings.effective_api_key():
                        self._memory.schedule_background_extraction()
                on_done(full_reply)
            except Exception as exc:
                on_error("Image request cancelled." if stop.is_set() else compat.explain(exc))

        threading.Thread(target=_worker, name="GeminiFlashStream", daemon=True).start()


class GeminiLiveManager(QObject):
    """Real-time voice + vision WebSocket client with auto-model fallback, optional idle timeout, and Flash+TTS handoff."""

    state_changed = Signal(str)  # "idle" | "listening" | "thinking" | "speaking"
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
        self._live_user_buf: List[str] = []
        self._live_model_buf: List[str] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._session_lock = threading.RLock()
        self._restarting = False
        self._session_active = False
        self._had_image = False
        self._resumption_handle: Optional[str] = None
        self._resumption_ts: float = 0.0
        self._last_disconnect_ts: float = 0.0
        self._exhausted_models: Dict[str, float] = {}

        self._out_media_queue: Optional[asyncio.Queue] = None
        self._live_screen_enabled: bool = False
        self._live_screen_event: Optional[asyncio.Event] = None
        self._play_generation = 0
        self._playback_queue: "queue.Queue[bytes]" = queue.Queue(maxsize=250)
        self._pending_initial_bundle: Optional[CaptureBundle] = None
        self._pending_initial_prompt: str = ""
        self._latest = (None, "")
        self._speaker_active_until: float = 0.0
        self._barge_in_hits: int = 0
        self._suppress_playback_until_turn_end: bool = False
        self._active_out_stream = None

    def update_settings(self, settings: AppSettings) -> None:
        self._exhausted_models.clear()
        self._resumption_handle = None
        self._settings = settings

    def _flush_live_transcripts(self) -> None:
        """Persist buffered Live user & assistant speech transcripts into MemoryEngine."""
        user_text = "".join(self._live_user_buf).strip()
        model_text = "".join(self._live_model_buf).strip()
        self._live_user_buf.clear()
        self._live_model_buf.clear()
        if self._memory is None:
            return
        if user_text:
            self._memory.record_turn("user", user_text, source="live", trigger_extract=False)
        if model_text:
            self._memory.record_turn("model", model_text, source="live", trigger_extract=False)
        if user_text and self._memory.is_memory_active() and self._settings.effective_api_key():
            self._memory.schedule_background_extraction()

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
            result = self._tools.execute(name, args)
            if name == "set_reminder" and result.get("ok"):
                self.status_message.emit(f"Reminder set: {result.get('title', '')}")
            if types is not None:
                responses.append(types.FunctionResponse(id=call_id, name=name, response=result))
            else:
                responses.append({"id": call_id, "name": name, "response": result})
        if responses:
            await session.send_tool_response(function_responses=responses)

    def is_active(self) -> bool:
        return self._session_active or bool(self._thread and self._thread.is_alive())

    def is_live_screen_enabled(self) -> bool:
        return self._live_screen_enabled

    def set_live_screen_enabled(self, enabled: bool) -> None:
        """Enable or disable continuous live screen streaming during an active Gemini Live session."""
        flag = bool(enabled)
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
    ) -> None:
        """Start a real-time Gemini Live voice session (or hand off to fallback if all Live models exhausted)."""
        if reset_context:
            self._resumption_handle = None
            self._resumption_ts = 0.0

        with self._session_lock:
            if self._session_active or (self._thread is not None and self._thread.is_alive()):
                if initial_bundle is not None:
                    self.send_screen_bundle(initial_bundle, initial_prompt)
                return

            api_key = self._settings.effective_api_key()
            if not api_key:
                self.error_occurred.emit("Gemini API key is missing. Open Settings to add your key.")
                return

            self._stop_event.clear()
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
        self._stop_event.set()
        self._drain_playback()
        if self._loop and self._loop.is_running():
            try:
                self._loop.call_soon_threadsafe(self._cancel_loop_tasks)
            except Exception:
                pass
        if wait and self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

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
        self._drain_playback()
        self._had_image = True
        self._resumption_handle = None
        self._latest = (bundle, prompt_hint)
        if not self._session_active:
            if self._thread and self._thread.is_alive():
                self._pending_initial_bundle, self._pending_initial_prompt = self._latest
            else:
                self.start_session(initial_bundle=bundle, initial_prompt=prompt_hint)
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
        if not self._session_active or not text:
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
        self._drain_playback()
        out = self._active_out_stream
        if out is not None:
            abort = getattr(out, "abort", None)
            if callable(abort):
                try:
                    abort()
                except Exception:
                    pass
        self._barge_in_hits = 0
        if was_speaking:
            self.interrupted.emit()
            self.state_changed.emit("listening")
            self.status_message.emit("Interrupted — listening...")
        return was_speaking

    def _cancel_loop_tasks(self) -> None:
        if not self._loop:
            return
        for task in asyncio.all_tasks(self._loop):
            task.cancel()

    def _run_async_thread(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        handoff_to_fallback = False
        retried = False
        try:
            available = compat.candidates(self._settings, "live")
            candidates = build_live_model_candidates(
                self._settings.live_model, self._exhausted_models, available=available
            )
            for model_name in candidates:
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
            if self._had_image or self._stop_event.is_set():
                self._resumption_handle = None
            latest = self._latest
            self._latest = (None, "")
            self._pending_initial_bundle = None
            if handoff_to_fallback and not self._stop_event.is_set():
                self.quota_exhausted.emit(*latest)
            elif not self._restarting:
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

        from src.audio_quality import Cleaner, Echo, Speaker, Tempo
        echo=Echo()
        cleaner=Cleaner(self._settings,echo)
        client = compat.client_for(self._settings.effective_api_key())

        handle = self._get_valid_resumption_handle()
        sys_inst = None
        if self._memory is not None:
            extra_ctx = self._memory.build_prompt_context(include_recent_history=True)
            sys_inst = self._settings.build_system_instruction(
                extra_context=extra_ctx,
                detected_language=self._memory.effective_language(use_last_turn=False),
            )
        live_tools = self._tools.live_tools_payload() if self._tools is not None else None
        live_config = compat.live_config(
            self._settings,
            handle,
            system_instruction=sys_inst,
            tools=live_tools,
        )

        self._out_media_queue = asyncio.Queue()
        self._live_screen_event = asyncio.Event()
        if self._live_screen_enabled:
            self._live_screen_event.set()
        mic_async_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=10)
        media_idle_event = asyncio.Event()
        media_idle_event.set()
        reply_done = asyncio.Event()
        loop = asyncio.get_running_loop()
        session_started_ts = time.monotonic()
        last_activity_ts = [session_started_ts]
        idle_limit = max(0, int(self._settings.live_idle_timeout_seconds))

        self.state_changed.emit("thinking")
        self.status_message.emit(f"Connecting to {model_name}...")

        async with client.aio as api, api.live.connect(
            model=model_name,
            config=live_config,
        ) as session:
            self._session_active = True
            now_mono = time.monotonic()
            last_activity_ts[0] = now_mono
            self._speaker_active_until = now_mono + INITIAL_CUE_MUTE_SECONDS
            self.state_changed.emit("listening")
            self.status_message.emit(f"Listening ({model_name})")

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
            barge_rms = (
                BARGE_IN_HEADPHONE_RMS
                if getattr(self._settings, "audio_mode", "Auto") == "Headphones"
                else BARGE_IN_RMS
            )

            def _speaker_worker():
                try:
                    with Stream(sd.RawOutputStream, playback=True,
                        samplerate=SPK_SAMPLE_RATE,
                        channels=1,
                        dtype="int16",
                        blocksize=SPK_CHUNK_FRAMES,
                    ) as out_stream:
                        self._active_out_stream = out_stream
                        generation=self._play_generation
                        tempo,renderer=Tempo(self._settings),Speaker(self._settings)
                        fresh=True
                        while not speaker_stop.is_set() and not self._stop_event.is_set():
                            try:
                                block=self._playback_queue.get(timeout=.05)
                            except queue.Empty:
                                block=b""
                            if generation!=self._play_generation:
                                generation=self._play_generation
                                tempo,renderer=Tempo(self._settings),Speaker(self._settings)
                                fresh=True
                            if fresh and block:
                                # Small jitter buffer on first packet only.
                                try:
                                    block+=self._playback_queue.get(timeout=.04)
                                except queue.Empty:
                                    pass
                            fresh=not block
                            rendered=tempo.push(block)
                            for offset in range(0,len(rendered),2400):
                                if generation!=self._play_generation or speaker_stop.is_set() or self._stop_event.is_set():
                                    break
                                chunk=renderer.process(rendered[offset:offset+2400])
                                self._speaker_active_until=time.monotonic()+.05+echo_tail
                                if cleaner.echo:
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
                if mic_async_queue.full():
                    mic_async_queue.get_nowait()
                mic_async_queue.put_nowait(chunk)

            def _mic_callback(indata, frames, time_info, status):
                if not self._stop_event.is_set():
                    try:
                        loop.call_soon_threadsafe(enqueue_mic,bytes(indata))
                    except RuntimeError:
                        pass

            mic_stream = Stream(sd.RawInputStream,
                settings=self._settings,
                samplerate=MIC_SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=MIC_CHUNK_FRAMES,
                callback=_mic_callback,
            )

            async def _send_mic_loop():
                from collections import deque
                lead=deque(maxlen=5)
                while not self._stop_event.is_set():
                    if speaker_stop.is_set():
                        raise RuntimeError("Audio device failed")
                    await media_idle_event.wait()
                    try:
                        chunk = await asyncio.wait_for(mic_async_queue.get(), timeout=2.5)
                    except asyncio.TimeoutError:
                        if not self._stop_event.is_set() and media_idle_event.is_set():
                            recovery = asyncio.create_task(asyncio.to_thread(mic_stream.recover))
                            try:
                                await asyncio.shield(recovery)
                            except asyncio.CancelledError:
                                await recovery
                                raise
                            lead.clear()
                        continue
                    if not media_idle_event.is_set():
                        continue
                    if self.is_mic_muted_for_echo():
                        if not self._settings.barge_in_enabled:
                            # Keep VAD time moving without sending speaker leakage or
                            # teaching the noise estimator that the pet's voice is noise.
                            await session.send_realtime_input(
                                audio=types.Blob(data=bytes(len(chunk)), mime_type="audio/pcm;rate=16000")
                            )
                            continue
                    enhanced=cleaner.process(chunk)
                    if self.is_mic_muted_for_echo():
                        lead.append(enhanced)
                        pre_gain_rms = float(getattr(cleaner, "raw_level", 0.0) or 0.0)
                        if pre_gain_rms <= 0.0:
                            pre_gain_rms = compute_pcm16_rms(chunk)
                        if pre_gain_rms >= barge_rms and (cleaner.active or pre_gain_rms >= barge_rms * 1.25):
                            self._barge_in_hits+=1
                        else:
                            self._barge_in_hits=0
                        if self._barge_in_hits<BARGE_IN_CONSECUTIVE_CHUNKS:
                            continue
                        self.interrupt_speech()
                        enhanced=b"".join(lead)
                        lead.clear()
                    else:
                        lead.clear()
                        self._barge_in_hits=0
                    if cleaner.active:
                        last_activity_ts[0] = time.monotonic()
                    await session.send_realtime_input(
                        audio=types.Blob(data=enhanced, mime_type="audio/pcm;rate=16000")
                    )

            async def _send_media_loop():
                while not self._stop_event.is_set():
                    kind, bundle, hint = await self._out_media_queue.get()
                    if kind == "proactive" and hint:
                        last_activity_ts[0] = time.monotonic()
                        if not self._stop_event.is_set():
                            await session.send_realtime_input(text=hint)
                        continue
                    if kind == "bundle" and isinstance(bundle, CaptureBundle):
                        last_activity_ts[0] = time.monotonic()
                        media_idle_event.clear()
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
                            while True:
                                try:
                                    mic_async_queue.get_nowait()
                                except asyncio.QueueEmpty:
                                    break
                            media_idle_event.set()

            async def _live_screen_loop():
                """Stream fresh live screen frames (~1.5s) while Screen Vision is ON so Gemini sees page changes."""
                last_fp: Optional[bytes] = None
                last_sent_ts: float = 0.0
                while not self._stop_event.is_set():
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
                        captured = None
                    if captured is not None and not self._stop_event.is_set() and self._live_screen_enabled:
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
                    async for response in session.receive():
                        if self._stop_event.is_set():
                            break
                        last_activity_ts[0] = time.monotonic()

                        resumption = getattr(response, "session_resumption_update", None)
                        if not self._had_image and resumption and getattr(resumption, "new_handle", None):
                            self._resumption_handle = resumption.new_handle
                            self._resumption_ts = time.time()

                        tc = getattr(response, "tool_call", None)
                        if tc is not None and self._tools is not None:
                            await self._handle_tool_call(session, tc)

                        sc = getattr(response, "server_content", None)
                        if sc is None:
                            continue

                        if getattr(sc, "interrupted", False):
                            self._suppress_playback_until_turn_end = False
                            self._drain_playback()
                            self.interrupted.emit()
                            self.turn_finished.emit()
                            self.state_changed.emit("listening")
                            continue

                        in_tr = getattr(sc, "input_transcription", None)
                        if in_tr and getattr(in_tr, "text", None):
                            self._suppress_playback_until_turn_end = False
                            self._live_user_buf.append(in_tr.text)
                            self.user_transcript.emit(in_tr.text)

                        out_tr = getattr(sc, "output_transcription", None)
                        if out_tr and getattr(out_tr, "text", None):
                            if not self._suppress_playback_until_turn_end:
                                self._live_model_buf.append(out_tr.text)
                                self.assistant_transcript.emit(out_tr.text)

                        model_turn = getattr(sc, "model_turn", None)
                        if model_turn and getattr(model_turn, "parts", None):
                            if self._suppress_playback_until_turn_end:
                                continue
                            for part in model_turn.parts:
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    self.state_changed.emit("speaking")
                                    est_dur = len(inline.data) / float(SPK_SAMPLE_RATE * 2)
                                    self._speaker_active_until = max(
                                        self._speaker_active_until,
                                        time.monotonic() + est_dur + echo_tail,
                                    )
                                    try:
                                        self._playback_queue.put_nowait(inline.data)
                                    except queue.Full:
                                        while self._playback_queue.full() and not speaker_stop.is_set() and not self._stop_event.is_set():
                                            await asyncio.sleep(.01)
                                        if not speaker_stop.is_set() and not self._stop_event.is_set():
                                            self._playback_queue.put_nowait(inline.data)

                        if getattr(sc, "turn_complete", False):
                            self._suppress_playback_until_turn_end = False
                            self._flush_live_transcripts()
                            self.reply_completed.emit()
                            self.turn_finished.emit()
                            reply_done.set()
                            if not self._settings.voice_one_turn:
                                self.state_changed.emit("listening")

            async def _finish_single_turn():
                await reply_done.wait()
                # turn_complete arrives before the local speaker has drained.
                while self.is_mic_muted_for_echo() and not self._stop_event.is_set():
                    await asyncio.sleep(.05)
                self.status_message.emit("Jawab poora — mic OFF")

            speaker_thread.start()
            try:
                with mic_stream:
                    tasks = [
                        asyncio.create_task(_send_mic_loop()),
                        asyncio.create_task(_send_media_loop()),
                        asyncio.create_task(_live_screen_loop()),
                        asyncio.create_task(_receive_loop()),
                        asyncio.create_task(_idle_quota_guard()),
                    ]
                    if self._settings.voice_one_turn:
                        tasks.append(asyncio.create_task(_finish_single_turn()))
                    done, pending = await asyncio.wait(
                        tasks, return_when=asyncio.FIRST_COMPLETED
                    )
                    for p in pending:
                        p.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    for d in done:
                        exc = d.exception()
                        if exc and not isinstance(exc, asyncio.CancelledError):
                            raise exc
            finally:
                speaker_stop.set()
                speaker_thread.join(timeout=1.0)
