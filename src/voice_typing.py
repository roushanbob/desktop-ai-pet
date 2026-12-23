"""Pro Voice Typing / Dictation Engine: Continuous VAD + Hybrid faster-whisper/Gemini + App-Aware Cleanup + Spoken Edits."""

from __future__ import annotations

import logging
import re
import sys
import threading
import time
from typing import Optional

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

from src import compat
from src.config import AppSettings
from src.voice_fallback import (
    BLOCK_FRAMES,
    MAX_ADAPTIVE_RMS,
    MIN_ADAPTIVE_RMS,
    SAMPLE_RATE,
    SPEECH_RMS_THRESHOLD,
    compute_pcm16_rms,
    normalize_pcm16,
    pcm16_to_wav_bytes,
)

logger = logging.getLogger(__name__)

DICTATION_SILENCE_STOP = 1.35
DICTATION_MAX_SECONDS = 25.0
DICTATION_WAIT_TIMEOUT = 11.0

DICTATION_SCRIPTS = [
    "Auto (Hinglish)",
    "English",
    "Hindi (Devanagari)",
]

DICTATION_MODES = [
    "Clean (Smart)",
    "Fast Offline (0 API)",
    "Professional Email",
    "Raw Exact",
]


def parse_dictation_action(text: str) -> Optional[str]:
    """Detect spoken editing/control commands during voice typing (returns action key or None)."""
    low = re.sub(r"[^a-z0-9\u0900-\u097f\s]+", " ", (text or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    if not low or len(low.split()) > 5:
        return None
    if low in ("stop typing", "stop dictation", "stop dictating", "bas karo", "typing band karo", "dictation band karo", "बस करो"):
        return "stop"
    if low in ("press enter", "send karo", "send message", "send it", "enter dabao", "enter", "सेंड करो"):
        return "enter"
    if low in ("undo", "undo karo", "undo that", "wapas karo", "अनडू"):
        return "undo"
    if low in ("delete last word", "remove last word", "pichla word hatao", "ek word mitao", "backspace"):
        return "delete_word"
    if low in ("select all", "sab select karo"):
        return "select_all"
    if low in ("clear all", "delete all", "sab mita do", "sab delete karo", "clear everything"):
        return "clear_all"
    return None


def apply_dictation_commands(text: str) -> str:
    """Apply spoken punctuation and formatting replacements cleanly."""
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    replacements = [
        (r"\s*\bnew\s+paragraph\b\s*", "\n\n"),
        (r"\s*\bnew\s+line\b\s*", "\n"),
        (r"\s*\bbullet\s+point\b\s*", "\n- "),
        (r"\s*\bfull\s+stop\b", "."),
        (r"\s*\bquestion\s+mark\b", "?"),
        (r"\s*\bexclamation\s+mark\b", "!"),
        (r"\s*\bsemicolon\b", ";"),
        (r"\s*\bcolon\b", ":"),
        (r"\s*\bcomma\b", ","),
    ]
    for pat, repl in replacements:
        cleaned = re.sub(pat, repl, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


def _detect_app_context(window_title: str) -> str:
    low = (window_title or "").lower()
    if any(k in low for k in ("whatsapp", "telegram", "discord", "slack", "messages")):
        return "Active app is a messaging chat: keep formatting concise, natural, and conversational."
    if any(k in low for k in ("gmail", "outlook", "mail", "thunderbird")):
        return "Active app is an email client: use clean paragraph breaks and polite formatting."
    if any(k in low for k in ("visual studio code", "vs code", "pycharm", "cursor", "powershell", "terminal", "cmd", "github")):
        return "Active app is a developer IDE/terminal: preserve technical terms accurately (Python, PySide6, API, JSON, Git, HTML, CSS)."
    return ""


def build_dictation_prompt(
    script_mode: str,
    tone_mode: str = "Clean (Smart)",
    window_title: str = "",
) -> str:
    """Return a strict app-aware speech-to-text dictation prompt for Gemini Flash."""
    mode = (script_mode or "Auto (Hinglish)").lower()
    if "devanagari" in mode or mode.strip() == "hindi":
        script_rule = "Write Hindi speech in Devanagari script and English words naturally."
    elif "english" in mode:
        script_rule = "Transcribe in clear natural English."
    else:
        script_rule = "Transcribe in natural Hinglish (Roman script for Hindi words) or English matching the speaker."

    tone = (tone_mode or "Clean (Smart)").lower()
    if "professional" in tone or "email" in tone:
        tone_rule = (
            "Rewrite the spoken thoughts into a crisp, polite, grammatically correct professional English message/email "
            "(remove fillers like umm/uhh/matlab and fix phrasing while keeping the exact meaning)."
        )
    elif "raw" in tone:
        tone_rule = "Output the exact spoken words verbatim with only minimal punctuation."
    else:
        tone_rule = (
            "Remove filler words (umm, uhh, ah, hmm, matlab, actually when used as filler), "
            "fix minor stutters/self-corrections, and add clean punctuation and capitalization."
        )

    app_hint = _detect_app_context(window_title)
    app_part = f" {app_hint}" if app_hint else ""

    return (
        "You are a pro speech-to-text dictation engine. "
        f"{script_rule} {tone_rule}{app_part} "
        "Output ONLY the final text ready to be typed at the cursor. "
        "Do NOT reply, answer questions, add quotes, or add commentary. "
        "If there is no clear human speech, output nothing."
    )


def _send_win_key_combo(vk_keys: list[int]) -> None:
    import ctypes
    user32 = ctypes.windll.user32
    KEYEVENTF_KEYUP = 0x0002
    for vk in vk_keys:
        user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.02)
    for vk in reversed(vk_keys):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def execute_dictation_key_action(action: str) -> bool:
    """Execute a spoken editing/send keyboard shortcut in the currently focused Windows app."""
    if sys.platform != "win32":
        return False
    VK_BACK = 0x08
    VK_RETURN = 0x0D
    VK_CONTROL = 0x11
    VK_A = 0x41
    VK_Z = 0x5A
    try:
        time.sleep(0.05)
        if action == "enter":
            _send_win_key_combo([VK_RETURN])
            return True
        if action == "undo":
            _send_win_key_combo([VK_CONTROL, VK_Z])
            return True
        if action == "delete_word":
            _send_win_key_combo([VK_CONTROL, VK_BACK])
            return True
        if action == "select_all":
            _send_win_key_combo([VK_CONTROL, VK_A])
            return True
        if action == "clear_all":
            _send_win_key_combo([VK_CONTROL, VK_A])
            time.sleep(0.03)
            _send_win_key_combo([VK_BACK])
            return True
    except Exception as exc:
        logger.warning("Dictation key action '%s' failed: %s", action, exc)
    return False


def paste_text_at_cursor(text: str) -> bool:
    """Inject Unicode text into the currently focused window via clipboard + native Windows Ctrl+V."""
    if not text:
        return False
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QGuiApplication

        clipboard = QGuiApplication.clipboard()
        previous = clipboard.text() if clipboard is not None else None
        if clipboard is not None:
            clipboard.setText(text)
            QGuiApplication.processEvents()

        time.sleep(0.07)
        if sys.platform == "win32":
            _send_win_key_combo([0x11, 0x56])  # Ctrl+V
        else:
            from pynput import keyboard
            ctrl = keyboard.Controller()
            with ctrl.pressed(keyboard.Key.ctrl):
                ctrl.tap("v")

        if clipboard is not None and previous is not None:
            QTimer.singleShot(600, lambda prev=previous: clipboard.setText(prev))
        return True
    except Exception as exc:
        logger.warning("Voice typing paste failed: %s", exc)
        return False


class VoiceTypingManager(QObject):
    """Pro dictation engine: continuous multi-sentence VAD + hybrid offline/Gemini + spoken edit actions."""

    state_changed = Signal(str)      # "idle" | "listening" | "thinking"
    text_ready = Signal(str)         # Clean transcribed text ready to paste on Qt main thread
    action_ready = Signal(str)       # Spoken edit/send keyboard action ("enter", "undo", "delete_word", etc.)
    status_message = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._stop_event = threading.Event()
        self._finish_early = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._active = False
        self._preferred_model: Optional[str] = None
        self._bad_models: set[str] = set()

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings

    def is_active(self) -> bool:
        return self._active or bool(self._thread and self._thread.is_alive())

    def start_dictation(self) -> None:
        if self.is_active():
            # Pressing the hotkey a second time stops continuous dictation cleanly
            self._stop_event.set()
            self._finish_early.set()
            return
        mode = getattr(self._settings, "voice_typing_mode", "Clean (Smart)")
        has_api = bool(self._settings.effective_api_key())
        from src import local_stt
        if not has_api and not local_stt.is_available():
            self.error_occurred.emit("Add a Gemini API key or install faster-whisper for offline Voice Typing.")
            return
        self._stop_event.clear()
        self._finish_early.clear()
        self._active = True
        self._thread = threading.Thread(
            target=self._run_dictation,
            name="VoiceTypingThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._finish_early.set()
        self._active = False

    def _record_dictation_pcm(self, skip_initial_blocks: int = 4) -> Optional[bytes]:
        import sounddevice as sd

        chunks: list[bytes] = []
        heard_speech = False
        noise_samples: list[float] = []
        threshold = SPEECH_RMS_THRESHOLD

        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=BLOCK_FRAMES,
        ) as stream:
            for _ in range(skip_initial_blocks):
                if self._stop_event.is_set():
                    return None
                stream.read(BLOCK_FRAMES)

            start_ts = time.monotonic()
            last_speech_ts = start_ts

            while not self._stop_event.is_set():
                data, _overflow = stream.read(BLOCK_FRAMES)
                raw = bytes(data)
                rms = compute_pcm16_rms(raw)
                now = time.monotonic()

                if not heard_speech and len(noise_samples) < 6:
                    noise_samples.append(rms)
                    if len(noise_samples) == 6:
                        ambient = sorted(noise_samples)[len(noise_samples) // 2]
                        threshold = max(MIN_ADAPTIVE_RMS, min(MAX_ADAPTIVE_RMS, ambient * 1.75 + 28.0))

                if rms >= threshold:
                    heard_speech = True
                    last_speech_ts = now

                if heard_speech:
                    chunks.append(raw)
                    if self._finish_early.is_set():
                        break
                    if (now - last_speech_ts) >= DICTATION_SILENCE_STOP:
                        break
                    if (now - start_ts) >= DICTATION_MAX_SECONDS:
                        break
                else:
                    if self._finish_early.is_set():
                        return None
                    chunks.append(raw)
                    if len(chunks) > 10:
                        chunks.pop(0)
                    if (now - start_ts) >= DICTATION_WAIT_TIMEOUT:
                        return None

        if not heard_speech or not chunks or self._stop_event.is_set():
            return None
        return normalize_pcm16(b"".join(chunks))

    def _transcribe_pcm(self, pcm_bytes: bytes, window_title: str = "") -> str:
        from src import local_stt

        settings = self._settings
        tone_mode = getattr(settings, "voice_typing_mode", "Clean (Smart)")
        want_offline = ("offline" in tone_mode.lower()) or (not settings.effective_api_key())

        if want_offline and local_stt.is_available():
            lang = "en" if "english" in (settings.voice_typing_script or "").lower() else None
            return local_stt.transcribe_pcm16(pcm_bytes, SAMPLE_RATE, hint_prompt="", language=lang)

        # Online Gemini Flash transcription with automatic faster-whisper fallback
        try:
            wav_bytes = pcm16_to_wav_bytes(pcm_bytes, SAMPLE_RATE)
            text = self._transcribe_wav_gemini(wav_bytes, window_title)
            if text:
                return text
        except Exception as exc:
            logger.warning("Gemini dictation failed, trying offline fallback: %s", exc)
            if local_stt.is_available():
                return local_stt.transcribe_pcm16(pcm_bytes, SAMPLE_RATE, hint_prompt="")
            raise
        return ""

    def _transcribe_wav_gemini(self, wav_bytes: bytes, window_title: str = "") -> str:
        from google.genai import types

        settings = self._settings
        tone_mode = getattr(settings, "voice_typing_mode", "Clean (Smart)")
        parts = [
            types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
            types.Part.from_text(
                text=build_dictation_prompt(settings.voice_typing_script, tone_mode, window_title)
            ),
        ]
        raw_models = compat.candidates(settings, "text")
        ordered = []
        if self._preferred_model and self._preferred_model not in self._bad_models:
            ordered.append(self._preferred_model)
        for m in raw_models:
            if m not in ordered and m not in self._bad_models:
                ordered.append(m)
        if not ordered:
            self._bad_models.clear()
            ordered = list(raw_models)

        last_exc = None
        with compat.client_for(settings.effective_api_key(), timeout=15000) as client:
            for model in ordered:
                if self._stop_event.is_set():
                    return ""
                try:
                    resp = client.models.generate_content(
                        model=model,
                        contents=types.Content(role="user", parts=parts),
                        config=types.GenerateContentConfig(temperature=0.0),
                    )
                    self._preferred_model = model
                    return (resp.text or "").strip()
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc)
                    if "400" in msg or "INVALID_ARGUMENT" in msg:
                        self._bad_models.add(model)
                        if self._preferred_model == model:
                            self._preferred_model = None
                    continue
        if last_exc is not None:
            raise last_exc
        return ""

    def _run_dictation(self) -> None:
        try:
            continuous = bool(getattr(self._settings, "voice_typing_continuous", True))
            tone_mode = getattr(self._settings, "voice_typing_mode", "Clean (Smart)")
            short_mode = "Offline" if "offline" in tone_mode.lower() else tone_mode.split()[0]
            first_turn = True

            while not self._stop_event.is_set():
                self.state_changed.emit("listening")
                if continuous:
                    self.status_message.emit(f"● Dictating ({short_mode}) • hotkey or 'stop typing'")
                else:
                    self.status_message.emit(f"● Voice Typing ({short_mode}): Speak now...")

                pcm_bytes = self._record_dictation_pcm(skip_initial_blocks=4 if first_turn else 1)
                first_turn = False
                if self._stop_event.is_set():
                    self.status_message.emit("Dictation stopped")
                    return
                if not pcm_bytes:
                    self.status_message.emit("Dictation finished (silence)")
                    return

                self.state_changed.emit("thinking")
                self.status_message.emit("Transcribing...")

                from src.screen_overlay import _active_window_title
                win_title = _active_window_title()
                raw_text = self._transcribe_pcm(pcm_bytes, window_title=win_title)
                if self._stop_event.is_set():
                    return

                action = parse_dictation_action(raw_text)
                if action == "stop":
                    self.status_message.emit("Dictation stopped")
                    return
                if action is not None:
                    self.action_ready.emit(action)
                    if not continuous:
                        return
                    continue

                final_text = apply_dictation_commands(raw_text)
                if final_text:
                    self.text_ready.emit(final_text + (" " if continuous else ""))
                elif not continuous:
                    self.status_message.emit("No clear speech recognized")
                    return

                if not continuous:
                    return
        except Exception as exc:
            if not self._stop_event.is_set():
                self.error_occurred.emit(compat.explain(exc))
        finally:
            self._active = False
            self.state_changed.emit("idle")
