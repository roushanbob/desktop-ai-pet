"""Regression tests covering all mic, DSP, stream, settings, Live, and model fixes."""
import asyncio
import json
import sys
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src import audio_quality as aq, audio_stream as transport, compat, gemini_live as live, voice_dsp, voice_latency as vl
from src.config import AppSettings, DEFAULT_LIVE_MODELS, DEFAULT_TEXT_MODELS, load_settings


def _fake_apm():
    return type("FakeAPM", (), {"reference": None, "process": lambda self, d: d})()


def test_cleaner_rejects_low_noise_and_noisy_room_bypass_and_smooths_gain():
    # Auto mode: -63 dBFS hiss with prob=0.04 must NOT trigger active or jump to 2.97x
    c = aq.Cleaner(AppSettings(audio_mode="Auto"))
    c.apm = _fake_apm()
    c.detector = lambda x: 0.04
    c.noise = 25
    for _ in range(10):
        c.process(aq.pcm(np.full(320, 23.0)))
    assert c.active is False
    assert type(c.active) is bool
    assert c.gain < 1.0

    # Noisy Room mode: prob=0.04 must NEVER bypass the stricter 0.50 Silero threshold
    nr = aq.Cleaner(AppSettings(audio_mode="Noisy Room"))
    nr.apm = _fake_apm()
    nr.detector = lambda x: 0.04
    nr.noise = 25
    for _ in range(10):
        nr.process(aq.pcm(np.full(320, 45.0)))
    assert nr.active is False
    assert nr.gain < 1.0

    # Smooth gain attack (no single-frame +26 dB jump to 2.97x) and capped <= 1.8x with WebRTC AGC
    sp = aq.Cleaner(AppSettings(audio_mode="Auto", mic_sensitivity=180))
    sp.apm = _fake_apm()
    sp.detector = lambda x: 0.90
    sp.gain = 0.14
    sp.process(aq.pcm(np.full(320, 200.0)))
    assert 0.14 < sp.gain < 0.85
    for _ in range(40):
        sp.process(aq.pcm(np.full(320, 200.0)))
    assert sp.gain <= 1.8001


def test_cleaner_holds_first_syllable_gain_while_detector_buffers():
    c = aq.Cleaner(AppSettings(audio_mode="Auto"))
    c.apm = _fake_apm()

    class BufferingDetector:
        def __init__(self):
            self.updated = False

        def __call__(self, x):
            self.updated = False
            return 0.0

    c.detector = BufferingDetector()
    c.noise = 25
    c.gain = 0.9
    c.process(aq.pcm(np.full(320, 80.0)))
    assert c.gain >= 0.85


def test_low_cpu_keeps_human_vowels_and_rejects_low_fan_hum():
    vowel_150 = aq.pcm(1500 * np.sin(2 * np.pi * 150 * np.arange(320) / 16000))
    vowel_200 = aq.pcm(1500 * np.sin(2 * np.pi * 200 * np.arange(320) / 16000))
    for block in (vowel_150, vowel_200):
        lc = aq.Cleaner(AppSettings(audio_mode="Low CPU"))
        active = []
        for _ in range(10):
            lc.process(block)
            active.append(lc.active)
        assert sum(active) >= 6

    fan_100 = aq.pcm(80 * np.sin(2 * np.pi * 100 * np.arange(320) / 16000))
    lc_fan = aq.Cleaner(AppSettings(audio_mode="Low CPU"))
    for _ in range(20):
        lc_fan.process(fan_100)
    assert lc_fan.active is False


def test_hybrid_vad_ignores_stale_frames_and_caps_soft_hold():
    s = AppSettings(audio_mode="Auto", voice_pause_ms=500)
    hv = vl.HybridVad(s)
    assert hv.required == 500 * 16  # Local and server pause must agree.

    # Stale frames must not double-count into silence/voiced
    stale = NS(prob=0.9, detector=True, active=True, detector_updated=False)
    for _ in range(30):
        assert not hv.push(stale, 320)
    assert hv.voiced == 0

    # Real voiced frames followed by persistent borderline hum (0.18) must still finalize
    voiced = NS(prob=0.9, detector=True, active=True, detector_updated=True)
    for _ in range(8):
        assert not hv.push(voiced, 320)
    hum = NS(prob=0.18, detector=True, active=False, detector_updated=True)
    fired = any(hv.push(hum, 320) for _ in range(80))
    assert fired


def test_render_reference_trim_to_tail_and_empty_delay():
    ref = voice_dsp.RenderReference()
    ref.input_ms = 20
    ref.output_ms = 40
    # Empty reference returns valid clamped delay
    frame, delay = ref.next_frame()
    assert frame == bytes(320) and delay == 60

    # Feed 100 ms (10 frames) of 24 kHz audio and trim to 30 ms tail (3 frames)
    sig = aq.pcm(1000 * np.sin(2 * np.pi * 440 * np.arange(2400) / 24000))
    ref.feed(sig)
    ref.trim_to_tail(30)
    assert len(ref.frames) == 3


def test_render_reference_has_no_packet_seam():
    data = aq.pcm(1400*np.sin(2*np.pi*670*np.arange(2400)/24000))
    a,b=voice_dsp.RenderReference(),voice_dsp.RenderReference()
    a.feed(data)
    for i in range(0,len(data),480):
        b.feed(data[i:i+480])
    assert len(a.frames) == len(b.frames) == 10
    assert list(a.frames) == list(b.frames)
    b.clear()
    b.feed(data)
    assert list(a.frames) == list(b.frames)


def test_stream_write_recovers_when_start_fails_after_abort():
    dev = MagicMock()
    dev.start.side_effect = OSError("WASAPI start failed")
    fresh = MagicMock()
    fresh.write.return_value = False

    s = transport.Stream(lambda **kw: fresh, playback=True, samplerate=24000, channels=1, blocksize=480)
    s.device = dev
    s.rate = 24000
    s.channels = 1
    s.aborted = True

    def fake_recover():
        s.device = fresh
        s.aborted = False

    s.recover = MagicMock(side_effect=fake_recover)
    s.write(bytes(960))
    assert s.recover.call_count == 1
    assert s.aborted is False
    fresh.write.assert_called_once()


def test_stream_open_surfaces_import_error_instead_of_portaudio_error():
    def fake_factory(**kw):
        raise RuntimeError("Invalid sample rate 16000")

    def fake_converter(rate, ch):
        if rate != 16000:
            raise ModuleNotFoundError("No module named 'soxr'")
        return NS()

    with patch.object(transport, "input_formats", lambda _: [(0, 16000, 1), (0, 48000, 1)]):
        with patch.object(transport, "Converter", fake_converter):
            with pytest.raises(ImportError, match="soxr"):
                transport.Stream(fake_factory, samplerate=16000, channels=1, blocksize=320)._open()


def test_stream_enter_does_not_retry_disconnected_mic():
    calls = []

    def fail_disconnected():
        calls.append(1)
        raise RuntimeError("Selected microphone disconnected. Choose another in Audio Quality.")

    s = transport.Stream(lambda **kw: None, samplerate=16000, channels=1, blocksize=320)
    s._open = fail_disconnected
    s.recover = MagicMock()
    with pytest.raises(RuntimeError, match="disconnected"):
        s.__enter__()
    assert len(calls) == 1
    s.recover.assert_not_called()


def test_converter_stereo_one_sided_mic_preserves_level():
    conv = transport.Converter(16000, 2)
    left = (1200 * np.sin(2 * np.pi * 440 * np.arange(320) / 16000)).astype("<i2")
    right = np.zeros(320, dtype="<i2")
    interleaved = np.column_stack([left, right]).ravel().tobytes()
    conv.push(interleaved)
    out = aq.samples(conv.take(320))
    assert aq.rms(out) > aq.rms(left.astype(np.float32)) * 0.9


def test_audio_panel_preserves_and_exposes_controls(monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from src import main
    app = main.QApplication.instance() or main.QApplication([])
    s = AppSettings(
        speaker_eq="Warm",
        voice_speed=85,
        mic_floor=87,
        hybrid_vad=False,
        full_duplex=False,
        barge_in_enabled=True,
    )
    dlg = main.SettingsDialog(s)
    try:
        up = dlg.build_updated_settings()
        assert up.speaker_eq == "Warm"
        assert up.voice_speed == 85
        assert up.mic_floor == 87
        assert up.hybrid_vad is False
        assert up.full_duplex is False

        dlg.audio.duplex.setChecked(True)
        dlg.barge.setChecked(False)
        assert not dlg.audio.duplex.isEnabled() and not dlg.audio.duplex.isChecked()
        dlg.barge.setChecked(True)
        assert dlg.audio.duplex.isEnabled() and not dlg.audio.duplex.isChecked()
        assert dlg.build_updated_settings().full_duplex is False
    finally:
        dlg.close()
        app.processEvents()


def test_live_models_and_compat_1007_and_extended_thinking():
    assert "gemini-2.0-flash-live-001" not in DEFAULT_LIVE_MODELS
    assert DEFAULT_LIVE_MODELS[0] == "gemini-3.8-live"
    assert "gemini-2.0-flash" not in DEFAULT_TEXT_MODELS
    assert "gemini-3.5-flash-lite" in DEFAULT_TEXT_MODELS

    assert compat.failure(RuntimeError("1007 Invalid argument")) == "model"
    assert compat.switchable(RuntimeError("1007 Invalid argument")) is True

    catalog = compat.classify([
        NS(name="models/gemini-3.8-live", supported_actions=["bidiGenerateContent"]),
        NS(name="models/gemini-3.8-live-extended-thinking", supported_actions=["bidiGenerateContent"]),
    ])
    assert catalog.live == ("gemini-3.8-live",)


def test_upgrade_preserves_explicit_pause(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"voice_controls_version": 5, "voice_pause_ms": 320}))
    assert load_settings(tmp_path).voice_pause_ms == 320
    (tmp_path / "settings.json").write_text(json.dumps({"voice_controls_version": 5, "voice_pause_ms": 700}))
    assert load_settings(tmp_path).voice_pause_ms == 700


def test_live_restart_queued_while_stopping(monkeypatch):
    mgr = live.GeminiLiveManager(AppSettings(api_key="test"))
    started = []
    release = threading.Event()
    entered = threading.Event()

    async def fake_session(model):
        started.append(model)
        entered.set()
        while not release.is_set() and not mgr._stop_event.is_set():
            await asyncio.sleep(0.01)

    monkeypatch.setattr(compat, "candidates", lambda *_: ["mock-live"])
    mgr._live_session_main = fake_session
    mgr.start_session()
    assert entered.wait(2)
    entered.clear()
    mgr.stop_session(wait=False)
    mgr.start_session()  # Must NOT be silently dropped while old thread winds down
    release.set()
    assert entered.wait(2)
    assert len(started) == 2
    mgr.stop_session(wait=True)


def test_quick_controls_prompt_and_chat_status_and_finished_state(monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from src import main
    off = AppSettings(quick_controls_enabled=False).build_system_instruction()
    assert "turned off in Settings" in off
    assert "Always call the matching tool before confirming any control" not in off

    monkeypatch.setattr(main, "load_settings", lambda: AppSettings(api_key="test", shortcut_privacy_lock="Alt+L"))
    monkeypatch.setattr(main, "save_settings", lambda *_: None)
    app = main.QApplication.instance() or main.QApplication([])
    owner = main.DesktopPetApp(app)
    try:
        owner.live.is_active = lambda: True
        owner.voice_state("listening")
        owner.finished("done")
        assert owner._pet._core_state == "listening"

        owner.voice_state("speaking")
        assert "Speaking" in owner._chat._status_pill.text()
        owner.voice_state("thinking")
        assert "Connecting" in owner._chat._status_pill.text()

        owner.live.is_active = lambda: False
        owner._locked = True
        owner.toggle_voice()
        assert "Alt+L" in owner._pet._bubble.text()
    finally:
        owner.shutdown()
