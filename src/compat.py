"""Gemini Developer API discovery, bounded retries and privacy-safe diagnostics."""
import asyncio
import hashlib
import io
import threading
import time
import wave
from dataclasses import dataclass, replace

from src.config import DEFAULT_LIVE_MODELS, DEFAULT_TEXT_MODELS


def failure(exc):
    s = str(exc).lower()
    def has(*terms):
        return any(t in s for t in terms)
    if has("portaudio", "audio device", "device -1", "microphone"):
        return "device"
    if has("api key not valid", "invalid api key", "api_key_invalid", "api key expired", "401", "unauthenticated"):
        return "key"
    if has("403", "permission_denied", "permission denied", "forbidden"):
        return "access"
    if has("429", "resource_exhausted", "quota", "rate limit"):
        return "quota"
    if has("404", "not found", "not supported", "unsupported", "1007", "1008",
           "invalid argument", "invalid_argument", "deprecated", "not available", "empty reply"):
        return "model"
    if isinstance(exc, TimeoutError) or has("timeout", "timed out"):
        return "timeout"
    if has("500", "502", "503", "504", "1011", "overload", "unavailable", "capacity", "1006", "connection reset"):
        return "busy"
    if isinstance(exc, ConnectionError) or has("network", "getaddrinfo", "resolve", "dns", "connecterror", "connection refused", "name resolution", "connect failed"):
        return "network"
    if isinstance(exc, ImportError):
        return "install"
    return "other"


MESSAGES = {
    "key": "Invalid or expired API key. Replace it in Settings.",
    "access": "Access denied. Check project permissions and key restrictions.",
    "quota": "Quota or rate limit reached. Check usage and retry later.",
    "model": "Model unavailable or incompatible. Run Test API.",
    "timeout": "Request timed out. Check your connection and retry.",
    "busy": "Gemini is busy. Try again shortly.",
    "network": "Cannot reach Gemini. Check your internet connection.",
    "install": "Missing dependency. Install requirements.txt.",
    "device": "Check microphone and speaker permissions and devices.",
    "other": "Request failed. Check model and voice settings, then run Test API.",
}


def explain(exc):
    if str(exc) == "Speech was unclear. Please repeat.":
        return str(exc)
    if "selected microphone disconnected" in str(exc).lower():
        return "Selected microphone disconnected. Reconnect it or choose another in Mic & Audio."
    if "audio device failed (microphone)" in str(exc).lower():
        return "Cannot open microphone. Check input selection, Windows mic access and device availability."
    if "audio device failed (speaker)" in str(exc).lower():
        return "Cannot open speaker. Check the Windows default output device."
    return MESSAGES[failure(exc)]


def retryable(exc):
    return failure(exc) in ("busy", "timeout", "network")


def switchable(exc):
    return failure(exc) in ("busy", "timeout", "model", "quota", "access")


def client_for(key, timeout=30000):
    from google import genai
    return genai.Client(api_key=key, http_options={
        "api_version": "v1beta", "timeout": timeout, "retry_options": {"attempts": 1}
    })


@dataclass(frozen=True)
class Catalog:
    live: tuple
    text: tuple


def classify(models):
    live, text = [], []
    for model in models:
        name = (model.name or "").removeprefix("models/")
        if not name.startswith("gemini-") or any(x in name for x in (
            "translate", "transcribe", "tts", "robotics", "embedding", "image", "duplex",
            "extended-thinking", "computer-use", "deep-research", "vision-only", "audio-dialog-translate"
        )):
            continue
        methods = {a.lower() for a in (model.supported_actions or [])}
        if "bidigeneratecontent" in methods or (not methods and name in DEFAULT_LIVE_MODELS):
            live.append(name)
        if "generatecontent" in methods and not any(x in name for x in ("live", "native-audio")):
            text.append(name)
    return Catalog(tuple(dict.fromkeys(live)), tuple(dict.fromkeys(text)))


_lock = threading.Lock()
_cache = {}


def forget_catalog(key):
    with _lock:
        _cache.pop(hashlib.sha256(key.encode()).digest(), None)


def discover(key, refresh=False):
    token = hashlib.sha256(key.encode()).digest()
    with _lock:
        expires, result = _cache.get(token, (0, None))
        if not refresh and expires > time.monotonic():
            return result
    for attempt in range(2):
        try:
            with client_for(key, 8000) as client:
                result = classify(client.models.list())
            break
        except Exception as exc:
            if attempt or not retryable(exc):
                raise
            time.sleep(0.6)
    with _lock:
        _cache.clear()
        _cache[token] = (time.monotonic() + 600, result)
    return result


def ordered(settings, kind, catalog):
    live = kind == "live"
    defaults = DEFAULT_LIVE_MODELS if live else DEFAULT_TEXT_MODELS
    preferred = (settings.live_model if live else settings.text_model).removeprefix("models/")
    available = getattr(catalog, kind) if catalog else ()
    # Some API versions omit Bidi models from ListModels. Verify via connection.
    pool = available or defaults
    ranked = sorted(pool, key=lambda m: (m != preferred, m not in defaults,
                    defaults.index(m) if m in defaults else 99, "flash" not in m, "preview" in m))
    if preferred and preferred != "Auto" and not available:
        ranked.insert(0, preferred)
    return list(dict.fromkeys(ranked))[:4]


def candidates(settings, kind):
    key = settings.effective_api_key()
    token = hashlib.sha256(key.encode()).digest()
    with _lock:
        expires, cached = _cache.get(token, (0, None))
        if expires > time.monotonic() and cached is not None:
            return ordered(settings, kind, cached)
    # Don't block the first voice/text reply on a synchronous models.list()
    # round-trip. Use known fast defaults immediately and warm cache in background.
    def _bg_warm():
        try:
            discover(key)
        except Exception:
            pass
    threading.Thread(target=_bg_warm, name="ModelCatalogWarm", daemon=True).start()
    return ordered(settings, kind, None)


_no_thinking_control = set()


def fast_thinking(model):
    """Settings that stop a Flash model from reasoning silently before it answers.

    Gemini 2.5 Flash thinks by default, which delays the first word. Models
    without a known switch keep their own default.
    """
    name = model.removeprefix("models/")
    if name in _no_thinking_control or "flash" not in name:
        return None
    if name.startswith("gemini-2.5-"):
        return {"thinking_budget": 0}
    if name.startswith("gemini-3") and "live" not in name:
        return {"thinking_level": "MINIMAL"}
    return None


def rejects_thinking(exc, model):
    """Remember a model that refuses the switch, so the caller can retry without it."""
    if fast_thinking(model) is None or "thinking" not in str(exc).lower():
        return False
    _no_thinking_control.add(model.removeprefix("models/"))
    return True


def run_text(settings, request, started=lambda: False, stopped=lambda: False):
    """Never replay a partial stream. Allow one transient retry per operation."""
    last = RuntimeError("Model not found")
    retried = False
    for model in candidates(settings, "text"):
        while not stopped():
            try:
                result = request(model)
                if not result:
                    raise ValueError("Empty reply")
                return result
            except Exception as exc:
                last = exc
                if started() or stopped():
                    raise
                if rejects_thinking(exc, model):
                    continue
                if not retried and retryable(exc):
                    retried = True
                    time.sleep(0.75)
                    continue
                if not switchable(exc):
                    raise
                break
    raise last


def live_config(settings, handle=None, system_instruction=None, tools=None, model=""):
    config = {
        "response_modalities": ["AUDIO"],
        "system_instruction": system_instruction if system_instruction is not None else settings.build_system_instruction(),
        "speech_config": {"voice_config": {"prebuilt_voice_config": {"voice_name": settings.voice_name}}},
        "input_audio_transcription": {}, "output_audio_transcription": {},
        "session_resumption": {"handle": handle} if handle else {},
        "realtime_input_config": {
            "automatic_activity_detection": {
                "disabled": False,
                "start_of_speech_sensitivity": "START_SENSITIVITY_LOW" if settings.audio_mode == "Noisy Room" else "START_SENSITIVITY_HIGH",
                "end_of_speech_sensitivity": "END_SENSITIVITY_LOW" if settings.audio_mode == "Noisy Room" else "END_SENSITIVITY_HIGH",
                "prefix_padding_ms": 200,
                "silence_duration_ms": max(250, min(1500, settings.voice_pause_ms)),
            },
        },
    }
    if tools:
        config["tools"] = tools
    thinking = fast_thinking(model)
    if thinking:
        config["thinking_config"] = thinking
    return config


def samples():
    from PIL import Image
    image, audio = io.BytesIO(), io.BytesIO()
    Image.new("RGB", (128, 128), "blue").save(image, "JPEG")
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(32000))
    return image.getvalue(), audio.getvalue()


async def probe_live(client, settings, model, image):
    from google.genai import types
    async with client.aio.live.connect(model=model, config=live_config(settings, model=model)) as session:
        await session.send_realtime_input(video=types.Blob(data=image, mime_type="image/jpeg"))
        await session.send_realtime_input(audio=types.Blob(data=bytes(3200), mime_type="audio/pcm;rate=16000"))
        await session.send_realtime_input(text="Hinglish mein sirf 'Namaste' bolo.")
        async for response in session.receive():
            if response.data:
                return True
        raise ValueError("Empty reply")


def diagnose(settings):
    settings = replace(settings, memory_enabled=False, memory_notes="")
    key = settings.effective_api_key()
    catalog = discover(key, refresh=True)
    lines = ["API key • Model list received"]
    image, audio = samples()
    from google.genai import types
    frame = types.Part.from_bytes(data=image, mime_type="image/jpeg")
    sound = types.Part.from_bytes(data=audio, mime_type="audio/wav")
    text = ordered(settings, "text", catalog)
    live = ordered(settings, "live", catalog)

    def check(label, models, probe):
        errors = []
        for model in models:
            try:
                if probe(model):
                    lines.append(f"{label} • OK ({model})")
                    return model
                errors.append(f"{model} returned an unexpected answer")
            except Exception as exc:
                errors.append(f"{model} — {explain(exc)}")
                if failure(exc) in ("key", "network", "install"):
                    break
        lines.append(f"{label} • " + (" / ".join(errors) or "No other model listed"))
        return None

    with client_for(key, 12000) as client:
        def generate(model, parts):
            return (client.models.generate_content(model=model, contents=parts).text or "").strip()
        primary = check("Text chat", text[:2], lambda m: generate(m, "Reply OK"))
        check("Screen vision", text[:2], lambda m: "blue" in generate(
            m, [frame, "Name the solid color in English in one word."]).lower())
        check("Audio input", text[:2], lambda m: generate(
            m, [sound, frame, "Ignore silence. Reply OK."]))
        async def voice_tests():
            async with client.aio as api:
                for i, model in enumerate(live[:2]):
                    try:
                        await asyncio.wait_for(probe_live(client, settings, model, image), 15)
                        result = "Audio received"
                    except Exception as exc:
                        result = explain(exc)
                    lines.append(f"Live {'backup' if i else 'voice'} ({model}) • {result}")
        asyncio.run(voice_tests())
        if len(live) < 2:
            lines.append("Live backup • No second model listed")
        check("Text backup", [m for m in text if m != primary][:1] if primary else [],
              lambda m: generate(m, "Reply OK"))
    return catalog, "\n\n".join(lines)
