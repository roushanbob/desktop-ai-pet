"""No real Gemini requests, microphone or desktop access."""
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, AsyncMock
import threading

import pytest

from src import compat
from src.config import AppSettings
from src.gemini_live import GeminiLiveManager


def model(name, action):
    return NS(name="models/" + name, supported_actions=[action])


def test_discovery_uses_actions_and_excludes_specialists():
    catalog = compat.classify([
        model("gemini-new-live", "bidiGenerateContent"),
        model("gemini-4-live-translate", "bidiGenerateContent"),
        model("gemini-new-flash", "generateContent"),
        model("gemini-flash-tts", "generateContent"),
        model("gemini-new-pro", "countTokens"),
        model("gemini-new-flash", "generateContent"),
    ])
    assert catalog == compat.Catalog(("gemini-new-live",), ("gemini-new-flash",))
    s = AppSettings(live_model="removed")
    assert compat.ordered(s, "live", catalog) == ["gemini-new-live"]
    assert "Auto" not in compat.ordered(s, "text", None)


def test_cache_is_key_specific(monkeypatch):
    client = MagicMock()
    client.__enter__.return_value.models.list.return_value = []
    factory = MagicMock(return_value=client)
    monkeypatch.setattr(compat, "client_for", factory)
    monkeypatch.setattr(compat, "_cache", {})
    for key in ("test-a", "test-a", "test-b"):
        compat.discover(key)
    assert factory.call_count == 2
    compat.discover("test-b", refresh=True)
    assert factory.call_count == 3


@pytest.mark.parametrize("error,kind", [
    ("400 API_KEY_INVALID", "key"), ("403 Forbidden", "access"),
    ("404 model not found", "model"), ("429 RESOURCE_EXHAUSTED", "quota"),
    ("503 overloaded", "busy"), ("getaddrinfo failed", "network"),
    ("request timed out", "timeout"), ("invalid audio device", "device"),
])
def test_safe_errors(error, kind):
    exc = RuntimeError(error + " ?key=SECRET")
    assert compat.failure(exc) == kind
    assert "SECRET" not in compat.explain(exc)


@pytest.mark.parametrize("errors,expected", [
    ([RuntimeError("429"), "OK"], ["A", "B"]),
    ([RuntimeError("not supported"), "OK"], ["A", "B"]),
    ([TimeoutError(), "OK"], ["A", "A"]),
    ([RuntimeError("503"), RuntimeError("503"), "OK"], ["A", "A", "B"]),
    (["", "OK"], ["A", "B"]),
])
def test_retry_policy(monkeypatch, errors, expected):
    monkeypatch.setattr(compat, "candidates", lambda *_: ["A", "B"])
    monkeypatch.setattr(compat.time, "sleep", lambda _: None)
    request = MagicMock(side_effect=errors)
    assert compat.run_text(AppSettings(), request) == "OK"
    assert [call.args[0] for call in request.call_args_list] == expected


@pytest.mark.parametrize("error,partial", [("429", True), ("Invalid API key", False)])
def test_no_replay(monkeypatch, error, partial):
    monkeypatch.setattr(compat, "candidates", lambda *_: ["A", "B"])
    request = MagicMock(side_effect=RuntimeError(error))
    with pytest.raises(RuntimeError):
        compat.run_text(AppSettings(), request, lambda: partial)
    assert request.call_count == 1


def test_live_handoff_and_cooldown(monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setattr(compat, "candidates", lambda *_: ["A", "B"])
    live = GeminiLiveManager(AppSettings(api_key="test"))
    live._latest = (None, "hint")
    live._live_session_main = AsyncMock(side_effect=RuntimeError("429"))
    signals = []
    live.quota_exhausted.connect(lambda *args: signals.append(args))
    live._run_async_thread()
    live._latest = (None, "hint")
    live._run_async_thread()
    assert signals == [(None, "hint")] * 2
    assert live._live_session_main.await_count == 2


def test_diagnostic_checks_audio_and_vision(monkeypatch):
    pytest.importorskip("google.genai")
    catalog = compat.Catalog(("A", "B"), ("C", "D"))
    monkeypatch.setattr(compat, "discover", lambda *a, **kw: catalog)
    client = MagicMock()
    client.__enter__.return_value = client
    client.models.generate_content.return_value = NS(text="Blue")
    monkeypatch.setattr(compat, "client_for", lambda *args: client)
    session = MagicMock()
    session.send_realtime_input = AsyncMock()
    session.receive.return_value.__aiter__.return_value = [NS(data=b"audio")]
    client.aio.live.connect.return_value.__aenter__.return_value = session
    _, report = compat.diagnose(AppSettings(api_key="test"))
    assert "Screen vision • OK" in report
    assert "Text backup • OK (D)" in report
    assert report.count("Audio received") == 2
    assert session.send_realtime_input.await_count == 6




def test_sdk_configuration_and_actions():
    genai = pytest.importorskip("google.genai")
    with compat.client_for("test") as client:
        assert callable(client.aio.live.connect)
        config = genai.types.LiveConnectConfig(**compat.live_config(AppSettings()))
        assert config.response_modalities == ["AUDIO"]
        entry = genai.types.Model(name="models/gemini-example", supported_actions=["generateContent"])
        assert compat.classify([entry]).text == ("gemini-example",)




def test_streaming_chat_uses_backup(monkeypatch):
    pytest.importorskip("google.genai")
    from src.gemini_live import GeminiTextClient
    client = MagicMock()
    client.__enter__.return_value = client
    client.models.generate_content_stream.side_effect = [RuntimeError("404"), [NS(text="Hello")]]
    monkeypatch.setattr(compat, "client_for", lambda _: client)
    monkeypatch.setattr(compat, "candidates", lambda *_: ["first", "second"])
    done = threading.Event()
    chunks, errors = [], []
    GeminiTextClient(AppSettings(api_key="test")).stream_reply(
        "Hi", None, chunks.append, lambda _: done.set(), errors.append
    )
    assert done.wait(3)
    assert chunks == ["Hello"] and not errors


def test_fallback_keeps_text_when_tts_fails(monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from src.voice_fallback import FallbackVoiceManager
    voice = FallbackVoiceManager(AppSettings(api_key="test", voice_one_turn=True))
    monkeypatch.setattr(voice, "_record_utterance_wav", lambda: b"test")
    monkeypatch.setattr(voice, "_ask_gemini_flash_audio", lambda *_: "Namaste")
    monkeypatch.setattr(voice, "_try_edge_tts", lambda _: False)
    monkeypatch.setattr(voice, "_try_windows_sapi5", lambda _: False)
    replies, errors = [], []
    voice.assistant_reply.connect(replies.append)
    voice.error_occurred.connect(errors.append)
    voice._run_turn(None, "")
    assert replies == ["Namaste"]
    assert "text chat" in errors[0]
