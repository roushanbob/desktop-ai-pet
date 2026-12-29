"""Fast Live path tests. No cloud or physical devices required."""
import asyncio
import json
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, Mock, call

import pytest
import sounddevice as sd

from src import audio_quality, compat, gemini_live as live, voice_latency as latency
from src.config import AppSettings, load_settings, save_settings


def test_previous_duplex_profile_keeps_manual_choices(tmp_path):
    path = tmp_path / "settings.json"
    for previous, new in [(800, 800), (900, 900), (650, 650), (500, 500)]:
        path.write_text(json.dumps(dict(voice_controls_version=3, voice_pause_ms=previous,
                                        audio_mode="Low CPU", barge_in_enabled=False,
                                        full_duplex=False, prefer_fallback_voice=True)))
        s = load_settings(tmp_path)
        assert s.voice_pause_ms == new
        assert not s.barge_in_enabled and not s.full_duplex
        assert s.audio_mode == "Low CPU" and s.prefer_fallback_voice
        s.voice_pause_ms, s.hybrid_vad = 800, False
        save_settings(s, tmp_path)
        restored = load_settings(tmp_path)
        assert restored.voice_pause_ms == 800 and not restored.hybrid_vad


def test_real_warmup_uses_no_devices_or_client(monkeypatch):
    forbidden = Mock(side_effect=AssertionError("No device or cloud access"))
    for name in ("RawInputStream", "RawOutputStream", "query_devices"):
        monkeypatch.setattr(sd, name, forbidden)
    monkeypatch.setattr(compat, "client_for", forbidden)
    s = AppSettings()
    manager = live.GeminiLiveManager(s)
    manager.preload()
    slot = manager._warmup.slot
    manager.preload()
    assert slot is manager._warmup.slot and not hasattr(slot[0], "api_key")
    echo, cleaner = slot[1].result(timeout=30)
    assert cleaner.detector and cleaner.apm and cleaner.echo is echo
    assert asyncio.run(manager._warmup.take(s)) == (echo, cleaner)
    assert manager._warmup.slot is None
    manager.close_preload()
    manager.preload()
    assert manager._warmup.slot is None
    forbidden.assert_not_called()


def test_warmup_profile_and_failure(monkeypatch):
    factory = Mock(side_effect=["stale", "fresh", RuntimeError(), "retry", "unused"])
    monkeypatch.setattr(latency, "make_processors", factory)
    s = AppSettings()
    w = latency.VoiceWarmup()
    w.prepare(s)
    assert w.slot[1].result(timeout=10) == "stale"
    s.mic_floor += 1
    assert asyncio.run(w.take(s)) == "fresh"
    w.prepare(s)
    assert asyncio.run(w.take(s)) == "retry"
    assert asyncio.run(w.take(s)) == "unused"
    assert factory.call_count == 5
    w.close()


def test_fallback_does_not_preload_live():
    manager = live.GeminiLiveManager(AppSettings(prefer_fallback_voice=True))
    manager.preload()
    assert manager._warmup.slot is None
    manager.close_preload()


def push(vad, frames, score=0., detector=True):
    c = NS(prob=score, detector=detector, active=score > .5)
    return [i+1 for i in range(frames) if vad.push(c, 320)]


@pytest.mark.parametrize("mode,pause,expected", [
    ("Auto", 500, 25), ("Headphones", 500, 25), ("Noisy Room", 500, 25),
    ("Auto", 900, 45), ("Low CPU", 500, None)])
def test_hybrid_endpoints(mode, pause, expected):
    s = AppSettings(audio_mode=mode, voice_pause_ms=pause)
    server = compat.live_config(s)["realtime_input_config"]["automatic_activity_detection"]
    assert not server["disabled"] and server["silence_duration_ms"] == pause
    vad = latency.HybridVad(s)
    for _ in range(2):
        assert not push(vad, 45)
        assert not push(vad, 6, .94)
        assert not push(vad, 17)
        assert not push(vad, 5, .3)  # ambiguous sound restarts silence
        assert push(vad, 100) == ([expected] if expected else [])


def test_hybrid_needs_sustained_speech_and_working_detector():
    vad = latency.HybridVad(AppSettings())
    for _ in range(3):
        assert not push(vad, 4, .9)
        assert not push(vad, 32)
    assert not push(vad, 12, .9)
    assert not push(vad, 1, detector=None)
    assert not push(vad, 60)
    vad.enabled = False
    assert not push(vad, 15, .95) and not push(vad, 60)


def test_marker_rejection_preserves_server_detection():
    vad = latency.HybridVad(AppSettings())
    session = NS(send_realtime_input=AsyncMock(side_effect=TypeError()))
    asyncio.run(vad.finish(session))
    session.send_realtime_input.assert_awaited_once_with(audio_stream_end=True)
    assert not vad.enabled
    session.send_realtime_input.side_effect = ConnectionError()
    with pytest.raises(ConnectionError):
        asyncio.run(latency.HybridVad(AppSettings()).finish(session))


def test_adaptive_buffer_tracks_late_packets_and_recovers():
    b = latency.PlaybackBuffer()
    assert b.first_wait(960) == 0 and b.first_wait(480) == .01
    for i in range(10):
        b.observe(i*.075, 960)
    assert .035 <= b.first_wait(960) <= .040
    b.end_turn()
    before = b.delay
    b.observe(100, 960)
    assert b.delay == before
    for i in range(1, 100):
        b.observe(100+i*.02, 960)
    assert b.first_wait(960) < .00001
    assert b.first_wait(5000) == 0


def test_auto_model_first_without_discovery(monkeypatch):
    discover = Mock(return_value=["gemini-alt"])
    monkeypatch.setattr(compat, "candidates", discover)
    s = AppSettings(last_live_model="gemini-fast")
    m = live.GeminiLiveManager(s)
    assert next(m._models_for_session()) == "gemini-fast"
    discover.assert_not_called()
    m._exhausted_models["gemini-fast"] = time.time()
    assert list(m._models_for_session()) == ["gemini-alt"]
    m._exhausted_models.clear()
    s.live_model = "gemini-alt"
    assert list(m._models_for_session()) == ["gemini-alt"]


@pytest.mark.parametrize("message,retry", [("404 model not found", "gemini-alt"),
                                           ("1008 unsupported audio_stream_end", "gemini-fast")])
def test_recover_cached_model_or_endpoint_error(monkeypatch, message, retry):
    s = AppSettings(last_live_model="gemini-fast", api_key="dummy")
    m = live.GeminiLiveManager(s)
    monkeypatch.setattr(compat, "candidates", lambda *_: ["gemini-fast", "gemini-alt"])
    clear = Mock()
    monkeypatch.setattr(compat, "forget_catalog", clear)
    m._live_session_main = AsyncMock(side_effect=[RuntimeError(message), None])
    m._run_async_thread()
    assert m._live_session_main.await_args_list == [call("gemini-fast"), call(retry)]
    if retry == "gemini-fast":
        assert retry in m._server_only
        clear.assert_not_called()
    else:
        assert s.last_live_model == ""
        clear.assert_called_once()


def test_streaming_two_utterances_and_muted_tail(monkeypatch):
    callbacks, data, markers = [], [], []
    class Stream:
        def __init__(self, factory, **options):
            if "callback" in options:
                callbacks.append(options["callback"])
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def write(self, _): pass
        def abort(self): pass

    c = NS(detector=True, apm=True, echo=None, sensitivity=1, raw_level=1000)
    processed = []
    def process(block):
        processed.append(block)
        c.active = any(block)
        c.prob = .9 if c.active else 0.
        return block
    c.process = process
    monkeypatch.setattr(audio_quality, "Cleaner", lambda *_: c)
    monkeypatch.setattr(live, "Stream", Stream)
    api = MagicMock()
    session = MagicMock()
    api.aio.__aenter__.return_value = api.aio
    api.aio.live.connect.return_value.__aenter__.return_value = session
    monkeypatch.setattr(compat, "client_for", lambda _: api)
    s = AppSettings(api_key="dummy", barge_in_enabled=False)
    m = live.GeminiLiveManager(s)
    async def send(**kw):
        if "audio" in kw:
            data.append(kw["audio"].data)
        else:
            assert kw == {"audio_stream_end": True}
            markers.append(len(data))
    async def receive():
        for i in range(3):
            if i == 2:
                m._speaker_active_until = time.monotonic()+2
            for block in [b"\x01\x00"*320]*10 + [bytes(640)]*30:
                before = len(data)
                count = len(processed)
                callbacks[0](block, 320, None, None)
                # Suppressed silence gets processed without reopening the audio stream.
                if i < 2 and len(markers) > i and not any(block):
                    while len(processed) == count:
                        await asyncio.sleep(0)
                else:
                    while len(data) == before:
                        await asyncio.sleep(0)
        m._suppress_playback_until_turn_end = True
        turn = NS(parts=[NS(inline_data=NS(data=bytes(960)))])
        yield NS(server_content=NS(model_turn=turn, turn_complete=True))
        assert not m._suppress_playback_until_turn_end and not s.last_live_model
        yield NS(server_content=NS(model_turn=turn, turn_complete=True))
        m.stop_session()
    session.receive, session.send_realtime_input = receive, send
    async def run():
        await asyncio.wait_for(m._live_session_main("gemini-test"), 4)
    asyncio.run(run())
    assert markers == [26, 52] and len(data) == 92
    assert data[:52] == ([b"\x01\x00"*320]*10 + [bytes(640)]*16)*2
    assert not any(b"".join(data[52:]))
    assert s.last_live_model == "gemini-test"


@pytest.mark.parametrize("burst", [10, 18])
def test_capture_scheduler_stall_preserves_recent_audio(burst):
    from src.audio_stream import CAPTURE_QUEUE_BLOCKS, Converter, Stream
    import queue

    stream = Stream(None, settings=AppSettings(), samplerate=16000, blocksize=320)
    received = queue.Queue()
    capture, worker, close = stream._bridge(Converter(16000, 1),
        lambda block, *_: received.put(block[0]))
    try:
        # Simulate a resampler that cannot run during a batch of callbacks.
        for i in range(burst):
            capture(bytes([i])*640, 320, None, None)
        lost = max(0, burst-CAPTURE_QUEUE_BLOCKS)
        assert stream.dropped == lost
        if burst == 10:
            assert lost == 0
        worker.start()
        assert [received.get(timeout=1) for _ in range(burst-lost)] == list(range(lost,burst))
    finally:
        close()
