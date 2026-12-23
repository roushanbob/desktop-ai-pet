"""Fast offline Speech-to-Text using faster-whisper (tiny, CPU int8, zero API calls)."""

from __future__ import annotations

import logging
import os
import threading
from typing import Optional

from src.config import get_resource_path, get_settings_path

logger = logging.getLogger(__name__)

DEFAULT_WHISPER_MODEL = "tiny"
_COMMAND_HINT_PROMPT = (
    "Hey Bob, open Chrome, open Notepad, open VS Code, take screenshot, "
    "volume up, volume down, mute, pause music, next song, battery status, "
    "time kya hua, aaj ki date, Chrome kholo, screenshot lelo, downloads kholo."
)

_model_lock = threading.Lock()
_model_instance = None
_model_unavailable = False
_warned_missing = False


def is_available() -> bool:
    """Return True if faster-whisper is installed and ready (or loadable)."""
    if _model_unavailable:
        return False
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _load_model():
    global _model_instance, _model_unavailable, _warned_missing
    if _model_instance is not None:
        return _model_instance
    if _model_unavailable:
        return None
    with _model_lock:
        if _model_instance is not None:
            return _model_instance
        if _model_unavailable:
            return None
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            _model_unavailable = True
            if not _warned_missing:
                _warned_missing = True
                logger.info(
                    "faster-whisper not installed; offline voice commands will fall back to Gemini API. "
                    "Install with: pip install faster-whisper"
                )
            return None

        try:
            cpu_threads = max(2, min(4, os.cpu_count() or 4))
            bundled_dir = get_resource_path("assets/whisper_models")
            bundled_direct = bundled_dir / "tiny"
            if (bundled_direct / "model.bin").is_file():
                logger.info("Loading bundled offline faster-whisper 'tiny' from installer (%d threads)...", cpu_threads)
                _model_instance = WhisperModel(
                    str(bundled_direct),
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=cpu_threads,
                    local_files_only=True,
                )
            elif bundled_dir.is_dir() and any(bundled_dir.rglob("model.bin")):
                logger.info("Loading bundled offline faster-whisper cache (%d threads)...", cpu_threads)
                _model_instance = WhisperModel(
                    DEFAULT_WHISPER_MODEL,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=cpu_threads,
                    download_root=str(bundled_dir),
                    local_files_only=True,
                )
            else:
                cache_dir = get_settings_path().parent / "whisper_models"
                cache_dir.mkdir(parents=True, exist_ok=True)
                logger.info("Loading local faster-whisper '%s' (CPU int8, %d threads)...", DEFAULT_WHISPER_MODEL, cpu_threads)
                _model_instance = WhisperModel(
                    DEFAULT_WHISPER_MODEL,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=cpu_threads,
                    download_root=str(cache_dir),
                )
            logger.info("Local faster-whisper '%s' ready (offline zero-API STT active).", DEFAULT_WHISPER_MODEL)
            return _model_instance
        except Exception as exc:
            _model_unavailable = True
            logger.warning("Local faster-whisper init failed (falling back to API): %s", exc)
            return None


def warmup_async() -> None:
    """Pre-load the tiny Whisper model in a daemon thread so the first voice command has zero lag."""
    if _model_instance is not None or _model_unavailable:
        return
    threading.Thread(target=_load_model, name="WhisperWarmup", daemon=True).start()


def transcribe_pcm16(
    pcm16_bytes: bytes,
    sample_rate: int = 16000,
    hint_prompt: Optional[str] = None,
    language: Optional[str] = None,
) -> str:
    """Transcribe 16-bit mono PCM audio locally in ~0.25-0.5s with zero disk I/O and zero API cost."""
    if not pcm16_bytes or sample_rate != 16000:
        return ""
    model = _load_model()
    if model is None:
        return ""
    try:
        import numpy as np

        audio = np.frombuffer(pcm16_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if audio.size < 3200:  # < 0.2s
            return ""
        kwargs = {
            "beam_size": 3 if audio.size >= 12000 else 1,
            "best_of": 1,
            "temperature": 0.0,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "without_timestamps": True,
        }
        if hint_prompt is None:
            kwargs["initial_prompt"] = _COMMAND_HINT_PROMPT
        elif hint_prompt:
            kwargs["initial_prompt"] = hint_prompt
        if language:
            kwargs["language"] = language
        segments, _info = model.transcribe(audio, **kwargs)
        kept = []
        for seg in segments:
            txt = getattr(seg, "text", "").strip()
            if not txt:
                continue
            no_speech = getattr(seg, "no_speech_prob", 0.0)
            avg_lp = getattr(seg, "avg_logprob", 0.0)
            if no_speech > 0.78 or avg_lp < -1.45:
                continue
            kept.append(txt)
        return " ".join(kept).strip()
    except Exception as exc:
        logger.debug("Local STT transcription error: %s", exc)
        return ""
