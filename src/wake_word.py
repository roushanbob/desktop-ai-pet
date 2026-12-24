"""Offline openWakeWord (.onnx) + Custom Spoken Phrase wake word listener (e.g., 'hey bob', 'hey chotu')."""

from __future__ import annotations

from difflib import SequenceMatcher
import logging
from src.audio_stream import Stream
import re
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:  # Allows pure-Python tests without Qt installed
    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

from src import compat
from src.config import get_resource_path, get_settings_path
from src.voice_fallback import (
    MAX_ADAPTIVE_RMS,
    MIN_ADAPTIVE_RMS,
    compute_pcm16_rms,
    normalize_pcm16,
    pcm16_to_wav_bytes,
)

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 1280  # ~80 ms required by openWakeWord
COOLDOWN_SECONDS = 2.5
MODEL_RATE_LIMIT_COOLDOWN = 90.0

BUILTIN_WAKE_MODELS = [
    "hey_jarvis",
    "alexa",
    "hey_mycroft",
]


def discover_available_wake_models() -> List[str]:
    """List built-in openWakeWord names plus any custom .onnx files in assets/wakewords/."""
    models: List[str] = []
    custom_dir = get_resource_path("assets/wakewords")
    if custom_dir.exists():
        for onnx_file in sorted(custom_dir.glob("*.onnx")):
            models.append(str(onnx_file))
    models.extend(BUILTIN_WAKE_MODELS)
    return models


def is_onnx_wake_model(model_name: str) -> bool:
    """Return True if model_name points to a built-in openWakeWord model or an existing .onnx file."""
    spec = (model_name or "").strip()
    if not spec:
        return True
    if spec.lower() in BUILTIN_WAKE_MODELS:
        return True
    if Path(spec).exists() and spec.lower().endswith(".onnx"):
        return True
    custom_onnx = get_resource_path(f"assets/wakewords/{spec}.onnx")
    return custom_onnx.exists()


def _normalize_phrase(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\u0900-\u097f\s]+", " ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


_WAKE_GREETINGS = {"hey", "hay", "he", "hi", "hello", "ok", "okay", "suno", "a", "eh", "ey", "ae", "oye", "yo"}


def _phonetic_wake_key(word: str) -> str:
    w = re.sub(r"[^a-z]", "", (word or "").lower())
    w = w.replace("p", "b").replace("v", "b")
    w = re.sub(r"[aou]+", "o", w)
    w = re.sub(r"(.)\1+", r"\1", w)
    return w


def matches_custom_wake_phrase(
    transcript: str,
    target_phrase: str,
    threshold: float = 0.55,
) -> bool:
    """Strictly match ONLY the user's configured wake word/phrase (prevents video/random false triggers)."""
    t_norm = _normalize_phrase(transcript)
    p_norm = _normalize_phrase(target_phrase)
    if not t_norm or not p_norm:
        return False
    # Ignore empty/timestamp/noise artifacts like "00 00" or "none"
    if t_norm in {"none", "empty", "silence", "noise"} or re.fullmatch(r"[\d\s]+", t_norm):
        return False

    t_words = t_norm.split()
    p_words = p_norm.split()

    # Reject long background speech / YouTube videos (>5 words is almost never a wake call)
    if len(t_words) > max(4, len(p_words) + 2):
        return False

    # 1. Exact word-boundary match of the FULL target phrase (e.g., "hey bob" in "hey bob" or "hey bob open chrome")
    if re.search(rf"(?<!\w){re.escape(p_norm)}(?!\w)", t_norm):
        return True

    # 2. For 2+ word phrases starting with a greeting (e.g., "hey bob"), require BOTH greeting + exact/very-close name
    if len(p_words) >= 2 and p_words[0] in _WAKE_GREETINGS:
        target_name = "".join(p_words[1:])
        # Check prefix of spoken words: [greeting, name] or fused "heybob"
        if len(t_words) >= 2 and t_words[0] in _WAKE_GREETINGS:
            spoken_name = "".join(t_words[1 : len(p_words)])
            if spoken_name == target_name:
                return True
            if len(target_name) >= 3 and _phonetic_wake_key(spoken_name) == _phonetic_wake_key(target_name):
                return True
            if len(target_name) >= 4 and SequenceMatcher(None, spoken_name, target_name).ratio() >= 0.80:
                return True
        # Fused exact token match only (e.g. "heybob"), no loose fuzzy matching that triggers on random sounds
        if len(t_words) <= 2 and t_norm.replace(" ", "") == p_norm.replace(" ", ""):
            return True
        return False

    # 3. For single-word wake phrases (e.g., "bob", "chotu"), require exact word match (or greeting + exact word)
    if len(p_words) == 1:
        if len(t_words) <= 3 and p_words[0] in t_words:
            return True
        if len(t_words) == 1 and len(p_words[0]) >= 4:
            min_ratio = max(0.80, min(0.92, 0.68 + float(threshold) * 0.24))
            if SequenceMatcher(None, t_words[0], p_words[0]).ratio() >= min_ratio:
                return True

    return False


class WakeWordListener(QObject):
    """Runs offline openWakeWord detection OR custom spoken phrase wake mode in a background thread."""

    wake_detected = Signal(str, float)  # (model_name, confidence_score)
    status_changed = Signal(str)

    def __init__(
        self,
        model_name: str = "hey_jarvis",
        threshold: float = 0.55,
        settings_provider: Optional[Callable[[], object]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._model_name = model_name
        self._threshold = float(threshold)
        self._settings_provider = settings_provider
        self._stop_event = threading.Event()
        self._paused_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_trigger_ts: float = 0.0
        self._preferred_audio_model: Optional[str] = None
        self._bad_audio_models: set[str] = set()
        self._cooldown_models: Dict[str, float] = {}

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def set_settings_provider(self, provider: Callable[[], object]) -> None:
        self._settings_provider = provider

    def configure(self, model_name: str, threshold: float) -> None:
        needs_restart = self.is_running() and (model_name != self._model_name)
        self._model_name = model_name
        self._threshold = float(threshold)
        if needs_restart:
            self.stop()
            self.start()

    def pause(self) -> None:
        """Pause mic processing (e.g., while Gemini Live voice session owns the mic)."""
        self._paused_event.set()

    def resume(self) -> None:
        """Resume mic processing after Gemini Live session closes."""
        self._paused_event.clear()

    def start(self) -> None:
        if self.is_running():
            return
        self._stop_event.clear()
        self._paused_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="WakeWordListener",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self.status_changed.emit("Wake word stopped")

    def _load_oww_model(self):
        import openwakeword
        from openwakeword.model import Model

        model_spec = (self._model_name or "").strip() or "hey_jarvis"
        if not Path(model_spec).exists():
            custom_onnx = get_resource_path(f"assets/wakewords/{model_spec}.onnx")
            if custom_onnx.exists():
                model_spec = str(custom_onnx)
            elif model_spec.lower() not in BUILTIN_WAKE_MODELS:
                model_spec = "hey_jarvis"
                self._model_name = model_spec

        cache_dir = get_settings_path().parent / "wakeword_models"
        cache_dir.mkdir(parents=True, exist_ok=True)

        if not Path(model_spec).exists():
            try:
                openwakeword.utils.download_models(
                    model_names=[model_spec],
                    target_directory=str(cache_dir),
                )
                cached_onnx = list(cache_dir.glob(f"{model_spec}*.onnx"))
                if cached_onnx:
                    model_spec = str(cached_onnx[0])
            except Exception as exc:
                logger.warning("openWakeWord model download check failed: %s", exc)

        melspec_path = cache_dir / "melspectrogram.onnx"
        embedding_path = cache_dir / "embedding_model.onnx"
        if not (melspec_path.exists() and embedding_path.exists()):
            try:
                openwakeword.utils.download_models(
                    model_names=[self._model_name if self._model_name in BUILTIN_WAKE_MODELS else "hey_jarvis"],
                    target_directory=str(cache_dir),
                )
            except Exception as exc:
                logger.warning("openWakeWord feature model download failed: %s", exc)

        kwargs = {
            "wakeword_models": [model_spec],
            "inference_framework": "onnx",
        }
        if melspec_path.exists():
            kwargs["melspec_model_path"] = str(melspec_path)
        if embedding_path.exists():
            kwargs["embedding_model_path"] = str(embedding_path)
        return Model(**kwargs)

    def _run_loop(self) -> None:
        if is_onnx_wake_model(self._model_name):
            self._run_oww_loop()
        else:
            self._run_custom_phrase_loop()

    def _ordered_audio_models(self, raw_models: List[str]) -> List[str]:
        now = time.monotonic()
        # Expire old rate-limit cooldowns
        self._cooldown_models = {m: until for m, until in self._cooldown_models.items() if until > now}

        ordered: List[str] = []
        # 1. Try last known working model first for instant response
        if (
            self._preferred_audio_model
            and self._preferred_audio_model not in self._bad_audio_models
            and self._preferred_audio_model not in self._cooldown_models
        ):
            ordered.append(self._preferred_audio_model)

        # 2. Try other non-cooled, non-bad models
        for m in raw_models:
            if m not in ordered and m not in self._bad_audio_models and m not in self._cooldown_models:
                ordered.append(m)

        # 3. Fallback if everything is temporarily in cooldown
        if not ordered:
            ordered = [m for m in raw_models if m not in self._bad_audio_models]
        if not ordered:
            self._bad_audio_models.clear()
            ordered = list(raw_models)
        return ordered

    def _transcribe_short_clip(self, wav_bytes: bytes, target_phrase: str = "") -> str:
        if not self._settings_provider:
            return ""
        settings = self._settings_provider()
        if not settings or not settings.effective_api_key():
            return ""
        from google.genai import types

        hint = f" The speaker may be saying the wake phrase '{target_phrase}' (Indian English/Hinglish accent) or something else." if target_phrase else ""
        parts = [
            types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
            types.Part.from_text(
                text=(
                    "Transcribe ONLY the short spoken words in Roman letters (English/Hinglish)."
                    f"{hint} Do NOT output timestamps. If there is only silence or background noise, reply NONE."
                )
            ),
        ]
        raw_models = compat.candidates(settings, "text")
        ordered = self._ordered_audio_models(raw_models)

        last_exc = None
        with compat.client_for(settings.effective_api_key(), timeout=8000) as client:
            for model in ordered:
                if self._stop_event.is_set() or self._paused_event.is_set():
                    return ""
                try:
                    resp = client.models.generate_content(
                        model=model,
                        contents=types.Content(role="user", parts=parts),
                        config=types.GenerateContentConfig(temperature=0.0),
                    )
                    self._preferred_audio_model = model
                    return (resp.text or "").strip()
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc)
                    if "400" in msg or "INVALID_ARGUMENT" in msg or "not supported" in msg.lower():
                        self._bad_audio_models.add(model)
                        if self._preferred_audio_model == model:
                            self._preferred_audio_model = None
                        logger.warning("Wake audio model '%s' rejected audio (400); skipping.", model)
                        continue
                    if any(k in msg for k in ("429", "RESOURCE_EXHAUSTED", "504", "503", "DEADLINE_EXCEEDED")):
                        self._cooldown_models[model] = time.monotonic() + MODEL_RATE_LIMIT_COOLDOWN
                        if self._preferred_audio_model == model:
                            self._preferred_audio_model = None
                        continue
                    continue
        if last_exc is not None:
            raise last_exc
        return ""

    def _run_custom_phrase_loop(self) -> None:
        """Listen for ANY user-defined wake phrase (e.g., 'hey bob', 'hey chotu') using adaptive VAD + Flash check."""
        try:
            import sounddevice as sd
        except ImportError as exc:
            msg = f"Wake word unavailable (missing dependency: {exc.name})"
            logger.warning(msg)
            self.status_changed.emit(msg)
            return

        phrase = (self._model_name or "").strip()
        self.status_changed.emit(f"Custom wake phrase active ({phrase})")
        logger.info("Custom spoken wake phrase active: '%s'", phrase)

        block_frames = 800  # 50 ms
        while not self._stop_event.is_set():
            if self._paused_event.is_set():
                time.sleep(0.15)
                continue

            try:
                from src.audio_quality import Cleaner
                settings=self._settings_provider() if self._settings_provider else None
                cleaner=Cleaner(settings)
                with Stream(sd.RawInputStream,
                    settings=settings,
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=block_frames,
                ) as stream:
                    chunks: list[bytes] = []
                    heard = False
                    speech_blocks = 0
                    speech_start = 0.0
                    last_speech = 0.0

                    while not self._stop_event.is_set() and not self._paused_event.is_set():
                        data, _overflow = stream.read(block_frames)
                        raw = cleaner.process(bytes(data))
                        now = time.monotonic()
                        if cleaner.active:
                            if not heard:
                                heard = True
                                speech_start = now
                                speech_blocks = 0
                            speech_blocks += 1
                            last_speech = now

                        if heard:
                            chunks.append(raw)
                            # Wake word is a short call (<2.4s) followed by a brief pause; continuous audio (e.g. YouTube video) is ignored
                            dur = now - speech_start
                            paused_after_speech = (now - last_speech) >= 0.35
                            if paused_after_speech or dur >= 2.4:
                                clip_bytes = b"".join(chunks)
                                blocks_heard = speech_blocks
                                chunks.clear()
                                heard = False
                                speech_blocks = 0
                                # If audio never paused (continuous video/conversation), skip it!
                                if not paused_after_speech and dur >= 2.4:
                                    continue
                                if (now - self._last_trigger_ts) < COOLDOWN_SECONDS:
                                    continue
                                # Require at least ~100ms of actual speech energy (picks up soft/fast "Hey Bob")
                                if blocks_heard < 2 or len(clip_bytes) < int(SAMPLE_RATE * 0.35):
                                    continue
                                norm_pcm = normalize_pcm16(clip_bytes)
                                try:
                                    transcript = ""
                                    use_local = True
                                    if self._settings_provider:
                                        st = self._settings_provider()
                                        use_local = getattr(st, "offline_voice_commands_enabled", True)
                                    if use_local:
                                        from src import local_stt
                                        if local_stt.is_available():
                                            # Empty hint_prompt prevents Whisper from hallucinating the wake word on TV/movie noise
                                            transcript = local_stt.transcribe_pcm16(
                                                norm_pcm,
                                                SAMPLE_RATE,
                                                hint_prompt="",
                                                language="en" if phrase.isascii() else None,
                                            )
                                        else:
                                            wav_bytes = pcm16_to_wav_bytes(norm_pcm, SAMPLE_RATE)
                                            transcript = self._transcribe_short_clip(wav_bytes, target_phrase=phrase)
                                    else:
                                        wav_bytes = pcm16_to_wav_bytes(norm_pcm, SAMPLE_RATE)
                                        transcript = self._transcribe_short_clip(wav_bytes, target_phrase=phrase)
                                    if transcript and _normalize_phrase(transcript) != "none":
                                        logger.info("Wake check heard: %r (target=%r)", transcript, phrase)
                                    if matches_custom_wake_phrase(transcript, phrase, threshold=self._threshold):
                                        self._last_trigger_ts = time.monotonic()
                                        self.wake_detected.emit(phrase, 1.0)
                                        break
                                except Exception as exc:
                                    logger.warning("Custom wake phrase check failed: %s", exc)
                                    time.sleep(1.5)
                        else:
                            chunks.append(raw)
                            if len(chunks) > 6:
                                chunks.pop(0)
            except Exception as exc:
                logger.warning("Custom wake mic stream error: %s", exc)
                self.status_changed.emit(f"Mic error: {exc}")
                time.sleep(1.5)

    def _run_oww_loop(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:
            msg = f"Wake word unavailable (missing dependency: {exc.name})"
            logger.warning(msg)
            self.status_changed.emit(msg)
            return

        try:
            oww_model = self._load_oww_model()
        except Exception as exc:
            msg = f"Wake word init failed: {exc}"
            logger.warning(msg)
            self.status_changed.emit(msg)
            return

        self.status_changed.emit(f"Wake word active ({Path(self._model_name).stem})")

        while not self._stop_event.is_set():
            if self._paused_event.is_set():
                time.sleep(0.15)
                continue

            try:
                from src.audio_quality import Cleaner
                settings=self._settings_provider() if self._settings_provider else None
                cleaner=Cleaner(settings)
                with Stream(sd.InputStream,
                    settings=settings,
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=CHUNK_SAMPLES,
                ) as stream:
                    while not self._stop_event.is_set() and not self._paused_event.is_set():
                        data, _overflowed = stream.read(CHUNK_SAMPLES)
                        audio_int16 = np.frombuffer(cleaner.process(data.tobytes()),dtype=np.int16).copy()
                        predictions = oww_model.predict(audio_int16)

                        now = time.monotonic()
                        if now - self._last_trigger_ts < COOLDOWN_SECONDS:
                            continue

                        for name, score in predictions.items():
                            if float(score) >= self._threshold:
                                self._last_trigger_ts = now
                                try:
                                    oww_model.reset()
                                except Exception:
                                    pass
                                self.wake_detected.emit(str(name), float(score))
                                break
            except Exception as exc:
                logger.warning("Wake word mic stream error: %s", exc)
                self.status_changed.emit(f"Mic error: {exc}")
                time.sleep(1.5)
