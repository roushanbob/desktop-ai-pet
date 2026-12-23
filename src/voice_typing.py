"""Pro Voice Typing / Dictation Engine: Continuous VAD + Hybrid faster-whisper/Gemini + App-Aware Cleanup + Spoken Edits."""

from __future__ import annotations

import logging
import queue
import copy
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

DICTATION_SILENCE_STOP = 0.6
DICTATION_MAX_SECONDS = 12.0
DICTATION_WAIT_TIMEOUT = 11.0

DICTATION_SCRIPTS = [
    "Auto (Hinglish)",
    "Roman Hindi",
    "English",
    "Hindi (Devanagari)",
]

DICTATION_MODES = [
    "Clean (Smart)",
    "Fast Offline (0 API)",
    "Professional Email",
    "Raw Exact",
]


COMMANDS = {
    "stop": ("typing bandh karo","typing band kar do","टाइपिंग बंद करो","रुक जाओ","stop typing now"),
    "pause": ("pause typing","thoda ruko","थोड़ा रुको","थोड़ा रुको","pause dictation"),
    "resume": ("resume typing","resume dictation","fir se shuru karo","phir se shuru karo","फिर से शुरू करो"),
    "undo": ("galti ho gayi","galti ho gai","गलती हो गई"),
    "delete_sentence": ("delete last sentence","pichla sentence hatao","pichhla sentence hatao","पिछला वाक्य हटाओ"),
    "newline": ("new line","nayi line","nai line","नई लाइन"),
    "paragraph": ("new paragraph","naya paragraph","नया पैराग्राफ"),
    "English": ("english mein likho","english me likho","switch to english","इंग्लिश में लिखो"),
    "Hindi (Devanagari)": ("hindi mein likho","hindi me likho","switch to hindi","हिंदी में लिखो"),
    "Roman Hindi": ("roman hindi","roman hindi mein likho","hinglish mein likho","हिंग्लिश में लिखो"),
}


def parse_dictation_action(text: str) -> Optional[str]:
    """Detect spoken editing/control commands during voice typing (returns action key or None)."""
    low = re.sub(r"[^a-z0-9\u0900-\u097f\s]+", " ", (text or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    low = low.replace("।","").strip()
    for key, variants in COMMANDS.items():
        if low in variants:
            return key
    if not low or len(low.split()) > 5:
        return None
    if low in ("stop typing", "stop type", "stop dictation", "stop dictating", "bas karo", "typing band karo", "dictation band karo", "बस करो"):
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
    elif mode == "roman hindi":
        script_rule = "Use only Roman Hindi (Latin characters) for Hindi. Keep English words in English."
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
        "Standalone editing commands including stop typing, typing band karo, bas karo, thoda ruko, "
        "fir se shuru karo, nayi line, galti ho gayi, pichla sentence hatao and language switches "
        "must be returned exactly in Roman script, never executed or paraphrased. "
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


class Session:
    """One isolated recording. Cancellation never revives an older request."""
    def __init__(self, settings, title="", hold=False):
        self._settings = copy.copy(settings)
        self.title = title
        self.hold = hold
        self._preferred_model = None
        self._bad_models = set()
        self._stop_event = threading.Event()
        self.finish = threading.Event()
        self.paused = threading.Event()
        self.done = threading.Event()
        self.audio = queue.Queue(maxsize=12)
        self.events = queue.Queue()
        self.preview = ""
        self.partial = None
        self.level = 0
        self.voice_pause = False
        self.error = ""
        self.epoch = 0

    def _transcribe_pcm(self, pcm_bytes: bytes, window_title: str = "") -> str:
        from src import local_stt

        settings = self._settings
        tone_mode = getattr(settings, "voice_typing_mode", "Clean (Smart)")
        want_offline = ("offline" in tone_mode.lower()) or (not settings.effective_api_key())

        if want_offline:
            if not local_stt.is_available():
                raise RuntimeError("Offline transcription unavailable. Check faster-whisper and model files.")
            script = settings.voice_typing_script
            lang = "en" if script=="English" else ("hi" if script=="Hindi (Devanagari)" else None)
            hint = "Namaste, aaj main Hindi mein likh raha hoon." if script=="Roman Hindi" else ""
            return local_stt.transcribe_pcm16(pcm_bytes, SAMPLE_RATE, hint_prompt=hint, language=lang)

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


    def enqueue(self, frames, epoch=None):
        try:
            self.audio.put_nowait((self.epoch if epoch is None else epoch, normalize_pcm16(b"".join(frames), max_gain=2.0)))
        except queue.Full:
            self.error = "Transcription is behind. Recording stopped. Please repeat the last phrase."
            self.finish.set()

    def record(self):
        """Keep one stream open across phrases, including while transcription runs."""
        try:
            import sounddevice as sd
            from src.audio_quality import Cleaner,microphone
            cleaner=Cleaner(self._settings)
            if self.finish.is_set() or self._stop_event.is_set():
                return
            with sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                   device=microphone(self._settings),
                                   blocksize=BLOCK_FRAMES) as stream:
                self.capture(stream,cleaner)
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.done.set()

    def capture(self, stream, cleaner=None):
        frames, quiet, heard, epoch = [], 0, False, self.epoch
        floor = SPEECH_RMS_THRESHOLD
        continuous = self._settings.voice_typing_continuous or self.hold
        per_second = SAMPLE_RATE // BLOCK_FRAMES
        while not self._stop_event.is_set() and not self.finish.is_set():
            data, overflow = stream.read(BLOCK_FRAMES)
            if overflow:
                self.events.put(("status","Mic overflow • repeat missing words"))
            if epoch != self.epoch or self.paused.is_set():
                frames, quiet, heard, epoch = [], 0, False, self.epoch
                self.level = 0
                continue
            raw = cleaner.process(bytes(data)) if cleaner else bytes(data)
            rms = compute_pcm16_rms(raw)
            self.level = min(100, int(rms/12))
            frames.append(raw)
            if (cleaner.active if cleaner else rms >= floor):
                heard, quiet = True, 0
            else:
                quiet += 1
                if not heard:
                    floor = max(MIN_ADAPTIVE_RMS,min(MAX_ADAPTIVE_RMS,.95*floor+.05*(rms*1.75+28)))
                    frames = frames[-9:]
                    if not continuous and quiet >= DICTATION_WAIT_TIMEOUT * per_second:
                        break
                    continue
            # Prefer a word boundary after 4 seconds. Cap continuous sound at 12s.
            if quiet >= DICTATION_SILENCE_STOP*per_second or (len(frames)>=80 and quiet>=4) or len(frames)>=DICTATION_MAX_SECONDS*per_second:
                self.enqueue(frames,epoch)
                frames, quiet, heard = [], 0, False
                if not continuous or self.finish.is_set():
                    break
            elif len(frames)%32==0 and self.audio.empty() and not self.hold:
                from src import local_stt
                if local_stt._model_instance is not None and not self.voice_pause:
                    self.partial = (epoch,b"".join(frames))
        if heard and not self._stop_event.is_set() and epoch==self.epoch and not self.paused.is_set():
            self.enqueue(frames,epoch)

    def consume(self):
        try:
            while not self._stop_event.is_set():
                try:
                    epoch,pcm = self.audio.get(timeout=.06)
                except queue.Empty:
                    if self.done.is_set() and self.audio.empty():
                        break
                    partial = getattr(self,"partial",None)
                    if partial and not self.finish.is_set() and not self.paused.is_set():
                        from src import local_stt
                        self.partial = None
                        guess = local_stt.transcribe_pcm16(partial[1],SAMPLE_RATE,hint_prompt="")
                        if partial[0]==self.epoch and not self.paused.is_set():
                            self.preview = guess
                    continue
                self.partial = None
                if epoch!=self.epoch or self.paused.is_set():
                    continue
                self.preview = ""
                text = self._transcribe_pcm(pcm,self.title).strip()
                if self._stop_event.is_set() or epoch!=self.epoch or self.paused.is_set():
                    continue
                action = parse_dictation_action(text)
                if action=="stop":
                    self.finish.set()
                    break
                if action=="resume":
                    self.voice_pause = False
                    continue
                if self.voice_pause:
                    continue
                if action=="pause":
                    self.voice_pause = True
                    continue
                if action in DICTATION_SCRIPTS:
                    self._settings.voice_typing_script = action
                    self.events.put(("status",action))
                    continue
                if action in ("newline","paragraph"):
                    self.events.put(("text","\n" if action=="newline" else "\n\n"))
                elif action:
                    self.events.put(("action",action))
                elif text:
                    phrase = format_phrase(text,self._settings,self.title)
                    if phrase:
                        self.events.put(("text",phrase))
                else:
                    self.events.put(("status","Speech unclear • try again"))
        except Exception as exc:
            self.error = compat.explain(exc)
        finally:
            self.finish.set()
            self.done.wait(1)
            if not self._stop_event.is_set():
                self.events.put(("end",self.error))

def format_phrase(text,settings,title):
    text = apply_dictation_commands(re.sub(r"\b(?:nayi|nai) line\b","new line",text,flags=re.I))
    if settings.voice_typing_script=="Roman Hindi" and re.search("[ऀ-ॿ]",text):
        from src.roman_hindi import romanize
        text = romanize(text)
    if "Raw" not in settings.voice_typing_mode and "IDE" not in _detect_app_context(title):
        text = re.sub(r"^(yes|no|hello|hi|haan|nahi) +",r"\1, ",text,flags=re.I)
        if "Professional" in settings.voice_typing_mode:
            text = re.sub(r"([.!?])\s+(?=Regards\b|Best regards\b|Thank you\b)",r"\1\n\n",text,flags=re.I)
        if len(text.split())>=4 and text[-1].isalnum():
            text += "?" if re.match(r"^(how|why|what|when|where|kya|kaise|kab|kyun)\b",text,re.I) else "."
    return text

class VoiceTypingManager(QObject):
    state_changed = Signal(str)
    text_ready = Signal(str)
    action_ready = Signal(str)
    status_message = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self.session = None

    def update_settings(self,settings):
        self.stop()
        self._settings = settings

    def is_active(self):
        return self.session is not None

    def start_dictation(self,title="",hold=False):
        if self.session:
            self.finish()
            return
        session = self.session = Session(self._settings,title,hold)
        self.state_changed.emit("listening")
        for fn in (session.record, session.consume):
            threading.Thread(target=fn,daemon=True,name="Dictation-"+fn.__name__).start()

    def finish(self):
        if self.session:
            self.session.finish.set()

    def pause(self):
        s = self.session
        if not s or s.finish.is_set():
            return
        if s.voice_pause or s.paused.is_set():
            s.voice_pause = False
            s.paused.clear()
        else:
            s.paused.set()
            s.epoch += 1
            s.preview = ""
            s.partial = None

    def stop(self):
        session,self.session = self.session,None
        if session:
            session._stop_event.set()
            session.finish.set()
            self.state_changed.emit("idle")

    def poll(self):
        """Only the GUI thread delivers events, and only for its current session."""
        s = self.session
        if not s or ((s.hold or s.paused.is_set()) and not s.finish.is_set()):
            return
        while self.session is s:
            try:
                kind,value = s.events.get_nowait()
            except queue.Empty:
                return
            if kind=="end":
                self.stop()
                if value:
                    self.error_occurred.emit(value)
                else:
                    self.status_message.emit("Typing off")
                return
            if kind=="text":
                self.text_ready.emit(value)
            elif kind=="action":
                self.action_ready.emit(value)
            else:
                self.status_message.emit(value)
