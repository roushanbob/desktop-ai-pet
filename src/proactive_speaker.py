"""Headless mic-free API voice speaker for proactive online-only reminders."""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Tuple

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:  # Allows running pure-Python tests without Qt installed
    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            self._callbacks = []

        def connect(self, cb):
            self._callbacks.append(cb)

        def emit(self, *args, **kwargs):
            for cb in list(self._callbacks):
                cb(*args, **kwargs)


from src import compat
from src.brain_db import ReminderRow
from src.clock_service import ClockService
from src.config import AppSettings, get_settings_path
from src.language_engine import LANG_ENGLISH, LANG_HINDI, LANG_HINGLISH, edge_tts_voice

logger = logging.getLogger(__name__)

SPK_SAMPLE_RATE = 24000
SPK_CHUNK_FRAMES = 1200


def _spoken_due_time(reminder: ReminderRow, lang: str) -> str:
    try:
        dt = datetime.fromisoformat(reminder.due_at_local)
        return ClockService.format_time_for_speech(dt, lang)
    except Exception:
        return reminder.due_at_local


def build_spoken_fallback_text(reminder: ReminderRow, is_late: bool = False) -> str:
    """Build deterministic language-matched reminder text (including missed-offline apology)."""
    lang = (reminder.language or LANG_HINGLISH).lower()
    due_str = _spoken_due_time(reminder, lang)
    task = reminder.message or reminder.title

    if is_late:
        if lang == LANG_ENGLISH:
            return (
                f"Sorry, I wasn't available at {due_str} because I was offline, "
                f"so I couldn't remind you on time. Your reminder was: {task}."
            )
        if lang == LANG_HINDI:
            return (
                f"माफ़ कीजिए, मैं {due_str} पर उपलब्ध नहीं था क्योंकि ऑफलाइन था, "
                f"इसलिए समय पर याद नहीं दिला पाया। आपको याद दिलाना था: {task}।"
            )
        return (
            f"Sorry, main {due_str} par available nahi tha kyunki offline tha, "
            f"isliye time par remind nahi kar paya. Aapko yaad dilana tha: {task}."
        )

    if lang == LANG_ENGLISH:
        return f"Hey! It's {due_str} — quick reminder: {task}."
    if lang == LANG_HINDI:
        return f"नमस्ते! {due_str} हो गए हैं — याद दिला रहा हूँ: {task}।"
    return f"Hey! {due_str} ho gaye hain — yaad dila raha hoon: {task}."


def build_reminder_live_prompt(reminder: ReminderRow, is_late: bool = False, user_name: str = "") -> str:
    """Build the instruction prompt sent to Gemini Live API voice for speaking a reminder."""
    lang = (reminder.language or LANG_HINGLISH).lower()
    due_str = _spoken_due_time(reminder, lang)
    task = reminder.message or reminder.title
    name_note = f" Address the user as {user_name}." if user_name else ""

    lang_directive = {
        LANG_HINDI: "Speak ONLY in natural conversational Hindi (Devanagari).",
        LANG_ENGLISH: "Speak ONLY in concise, friendly English.",
        LANG_HINGLISH: "Speak ONLY in natural friendly Hinglish (Hindi + English mix).",
    }.get(lang, "Speak in natural Hinglish.")

    if is_late:
        return (
            f"[PROACTIVE MISSED REMINDER — SPEAK NOW] {lang_directive}{name_note} "
            f"Politely apologize in 1-2 short sentences that you were not available / offline at {due_str} "
            f"so you could not remind them on time, and clearly deliver the missed reminder: '{task}'. "
            "Do not ask unnecessary follow-up questions."
        )
    return (
        f"[PROACTIVE REMINDER — SPEAK NOW] {lang_directive}{name_note} "
        f"Warmly remind the user in 1-2 short sentences that it is {due_str} and their reminder is: '{task}'."
    )


class ProactiveSpeaker(QObject):
    """Speaks reminders autonomously via Gemini Live API voice (mic NEVER opened) when online."""

    state_changed = Signal(str)  # "surprised" | "speaking" | "idle"
    reminder_spoken = Signal(str)
    status_message = Signal(str)

    def __init__(
        self,
        settings: AppSettings,
        is_online_fn: Callable[[], bool],
        live_manager=None,
        user_name_fn: Optional[Callable[[], str]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._settings = settings
        self._is_online = is_online_fn
        self._live_manager = live_manager
        self._user_name_fn = user_name_fn
        self._speak_lock = threading.Lock()

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings

    def speak_reminder(self, reminder: ReminderRow, is_late: bool = False) -> Tuple[bool, str]:
        """
        Speak a reminder aloud ONLY when online.
        Returns (success, spoken_text). Never opens the microphone and never uses offline SAPI5.
        """
        if not self._is_online():
            return False, ""

        with self._speak_lock:
            if not self._is_online():
                return False, ""

            user_name = ""
            if self._user_name_fn is not None:
                try:
                    user_name = self._user_name_fn() or ""
                except Exception:
                    user_name = ""

            live_prompt = build_reminder_live_prompt(reminder, is_late=is_late, user_name=user_name)
            fallback_text = build_spoken_fallback_text(reminder, is_late=is_late)

            # 1. Collision guard: if user already has an active Live session, inject into it directly
            if self._live_manager is not None and self._live_manager.is_active():
                if self._live_manager.inject_proactive_text(live_prompt):
                    self.reminder_spoken.emit(fallback_text)
                    self.status_message.emit(f"Reminder: {reminder.title}")
                    return True, fallback_text

            self.state_changed.emit("surprised")
            self.status_message.emit(f"Reminder: {reminder.title}")
            try:
                # 2. Primary: Headless output-only Gemini Live API voice (zero mic opened)
                ok, transcript = self._speak_via_gemini_live_output_only(live_prompt)
                if ok:
                    spoken = transcript or fallback_text
                    self.reminder_spoken.emit(spoken)
                    return True, spoken

                # 3. Online-only fallback: Edge Neural TTS (still requires online; never offline SAPI5)
                if self._is_online() and self._speak_via_online_edge_tts(fallback_text, reminder.language):
                    self.reminder_spoken.emit(fallback_text)
                    return True, fallback_text

                return False, ""
            finally:
                self.state_changed.emit("idle")

    def _speak_via_gemini_live_output_only(self, prompt: str) -> Tuple[bool, str]:
        """Connect to Gemini Live API for a single output-only spoken turn (no mic stream)."""
        api_key = self._settings.effective_api_key()
        if not api_key:
            return False, ""

        try:
            candidates = compat.candidates(self._settings, "live")
        except Exception as exc:
            logger.warning("Proactive Live model lookup failed: %s", exc)
            return False, ""

        for model_name in candidates:
            try:
                ok, transcript = asyncio.run(
                    asyncio.wait_for(self._run_live_output_turn(api_key, model_name, prompt), timeout=25.0)
                )
                if ok:
                    return True, transcript
            except Exception as exc:
                logger.warning("Proactive Live voice failed on %s: %s", model_name, exc)
                if not compat.switchable(exc):
                    break
        return False, ""

    async def _run_live_output_turn(self, api_key: str, model_name: str, prompt: str) -> Tuple[bool, str]:
        import sounddevice as sd
        from src.audio_quality import Speaker, Tempo
        from src.audio_stream import Stream

        client = compat.client_for(api_key, timeout=20000)
        cfg = {
            "response_modalities": ["AUDIO"],
            "system_instruction": (
                f"You are {self._settings.pet_name}, a warm AI desktop companion delivering a spoken reminder. "
                "Follow the prompt's exact language and keep it concise (1-2 natural spoken sentences)."
            ),
            "speech_config": {
                "voice_config": {"prebuilt_voice_config": {"voice_name": self._settings.voice_name}}
            },
            "output_audio_transcription": {},
        }

        transcript_parts = []
        audio_received = False
        tempo, renderer = Tempo(self._settings), Speaker(self._settings)

        async with client.aio as api, api.live.connect(model=model_name, config=cfg) as session:
            sent_cc = False
            send_cc = getattr(session, "send_client_content", None)
            if callable(send_cc):
                try:
                    from google.genai import types
                    await send_cc(
                        turns=[types.Content(role="user", parts=[types.Part.from_text(text=prompt)])],
                        turn_complete=True,
                    )
                    sent_cc = True
                except Exception as exc:
                    logger.debug("Proactive send_client_content fallback: %s", exc)
            if not sent_cc:
                await session.send_realtime_input(text=prompt)
            with Stream(
                sd.RawOutputStream,
                playback=True,
                samplerate=SPK_SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=SPK_CHUNK_FRAMES,
            ) as out_stream:
                async for response in session.receive():
                    sc = getattr(response, "server_content", None)
                    if sc is None:
                        continue
                    out_tr = getattr(sc, "output_transcription", None)
                    if out_tr and getattr(out_tr, "text", None):
                        transcript_parts.append(out_tr.text)

                    model_turn = getattr(sc, "model_turn", None)
                    if model_turn and getattr(model_turn, "parts", None):
                        for part in model_turn.parts:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                if not audio_received:
                                    audio_received = True
                                    self.state_changed.emit("speaking")
                                rendered = tempo.push(inline.data)
                                for offset in range(0, len(rendered), 2400):
                                    out_stream.write(renderer.process(rendered[offset : offset + 2400]))

                    if getattr(sc, "turn_complete", False):
                        tail = tempo.push()
                        for offset in range(0, len(tail), 2400):
                            out_stream.write(renderer.process(tail[offset : offset + 2400]))
                        break

        return audio_received, "".join(transcript_parts).strip()

    def _speak_via_online_edge_tts(self, text: str, language: str) -> bool:
        """Online-only Edge Neural TTS fallback when Live quota is exhausted."""
        try:
            import edge_tts
            import sounddevice as sd
            from src.audio_quality import Speaker, Tempo, decode
            from src.audio_stream import Stream
        except ImportError:
            return False

        voice = edge_tts_voice(language)
        tmp_mp3: Optional[str] = None
        try:
            cache = get_settings_path().parent / "voice_temp"
            cache.mkdir(exist_ok=True)
            fd, tmp_mp3 = tempfile.mkstemp(prefix="pet_rem_", suffix=".mp3", dir=cache)
            os.close(fd)

            async def _synth():
                comm = edge_tts.Communicate(text, voice=voice)
                await comm.save(tmp_mp3)

            asyncio.run(asyncio.wait_for(_synth(), timeout=15.0))
            tempo, renderer = Tempo(self._settings), Speaker(self._settings)
            pcm = tempo.push(decode(tmp_mp3)) + tempo.push()
            if not pcm:
                return False
            self.state_changed.emit("speaking")
            with Stream(
                sd.RawOutputStream,
                playback=True,
                samplerate=SPK_SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=SPK_CHUNK_FRAMES,
            ) as out_stream:
                for pos in range(0, len(pcm), 2400):
                    out_stream.write(renderer.process(pcm[pos : pos + 2400]))
            return True
        except Exception as exc:
            logger.warning("Proactive Edge-TTS fallback failed: %s", exc)
            return False
        finally:
            if tmp_mp3 and Path(tmp_mp3).exists():
                try:
                    Path(tmp_mp3).unlink()
                except Exception:
                    pass
