"""Manual activation, profile migration and real-time shutdown regressions.

No microphone, generated speech or cloud requests are used.
"""
import asyncio
import ctypes
import json
import threading
import time
from ctypes import wintypes
from types import SimpleNamespace as NS
from unittest.mock import Mock, MagicMock, AsyncMock

import pytest
from src.config import AppSettings, load_settings, save_settings
from src.hotkeys import GlobalHotkeys, parse_shortcut
from src import main, compat


def test_profile_migrates_duplex_once(tmp_path):
    (tmp_path / 'settings.json').write_text(json.dumps({'barge_in_enabled': True, 'wake_word_enabled': True}))
    settings = load_settings(tmp_path)
    assert settings.barge_in_enabled and settings.full_duplex and not settings.voice_one_turn
    assert not hasattr(settings, 'wake_word_enabled')
    settings.barge_in_enabled = settings.full_duplex = False
    save_settings(settings, tmp_path)
    restored = load_settings(tmp_path)
    assert not restored.barge_in_enabled and not restored.full_duplex


def test_previous_zip_preserves_explicit_one_turn(tmp_path):
    (tmp_path / 'settings.json').write_text(json.dumps({
        'voice_controls_version': 1, 'voice_one_turn': True,
        'live_idle_timeout_seconds': 45, 'voice_pause_ms': 900,
    }))
    settings = load_settings(tmp_path)
    assert settings.voice_one_turn and settings.live_idle_timeout_seconds == 45
    assert settings.voice_pause_ms == 900 and settings.voice_controls_version == 5
    settings.voice_one_turn = False  # A later explicit choice still persists.
    save_settings(settings, tmp_path)
    assert not load_settings(tmp_path).voice_one_turn


@pytest.mark.skip(reason="Legacy fallback voice backend removed in v4.0.0")
def test_fallback_continues_until_manual_stop(monkeypatch):
    from src.voice_fallback import FallbackVoiceManager
    voice = FallbackVoiceManager(AppSettings(api_key='test'))
    monkeypatch.setattr(voice, '_record_utterance_wav', lambda: b'fake-recording')
    monkeypatch.setattr(voice, '_ask_gemini_flash_audio', lambda *_: 'Namaste')
    replies = []
    def speak(text):
        replies.append(text)
        if len(replies) == 2:
            voice.stop()
    monkeypatch.setattr(voice, '_speak_text', speak)
    voice._run_turn(None, '')
    assert replies == ['Namaste', 'Namaste']
    assert not voice.is_active()


def test_hotkey_repeat_conflict_dispatch_and_cleanup():
    app = main.QApplication.instance() or main.QApplication([])
    hotkeys = GlobalHotkeys(app)
    api = hotkeys.api = Mock()
    api.RegisterHotKey.side_effect = [True, False]
    callback = Mock()
    try:
        errors = hotkeys.register([('Ctrl+Shift+V', callback), ('Ctrl+Shift+H', Mock())])
        assert len(errors) == 1
        assert api.RegisterHotKey.call_args_list[0].args == (None, 0x5600, 0x4006, ord('V'))
        message = wintypes.MSG()
        message.message, message.wParam = 0x0312, 0x5600
        assert hotkeys.nativeEventFilter(b'windows_generic_MSG', ctypes.addressof(message)) == (True, 0)
        app.processEvents()
        callback.assert_called_once()
        hotkeys.clear()
        api.UnregisterHotKey.assert_called_once_with(None, 0x5600)
        assert not hotkeys.callbacks
    finally:
        hotkeys.close()


@pytest.mark.parametrize('key', ['V', 'Ctrl+A+B', 'Win+V', 'Ctrl+F13'])
def test_bad_shortcuts(key):
    with pytest.raises(ValueError):
        parse_shortcut(key)


def test_click_toggle_and_privacy_lock(monkeypatch):
    monkeypatch.setattr(main, 'load_settings', lambda: AppSettings(api_key='test'))
    monkeypatch.setattr(main, 'save_settings', lambda *_: None)
    app = main.QApplication.instance() or main.QApplication([])
    owner = main.DesktopPetApp(app)
    owner.register_shortcuts = Mock()
    owner.live.start_session = Mock()
    owner.live.stop_session = Mock()
    owner.live.is_active = Mock(return_value=False)
    owner.network.start = Mock()
    owner.reminder_engine.start = Mock()
    try:
        owner.start()
        owner.live.start_session.assert_not_called()
        assert not owner._voice_requested
        owner._pet.left_clicked.emit()
        owner.live.start_session.assert_called_once()
        assert owner._voice_requested
        owner.live.is_active.return_value = True
        owner.toggle_voice()
        assert not owner._voice_requested
        owner.live.stop_session.assert_called_once()
        owner.live.is_active.return_value = False
        owner.toggle_lock()
        owner.toggle_voice()
        assert owner.live.start_session.call_count == 1
    finally:
        owner.shutdown()


def test_settings_audio_and_fast_vad(monkeypatch):
    from src import audio_quality
    monkeypatch.setattr(audio_quality, 'devices', lambda: [(1, 'USB microphone')])
    app = main.QApplication.instance() or main.QApplication([])
    dialog = main.SettingsDialog(AppSettings())
    try:
        dialog.audio.device.setCurrentIndex(1)
        dialog.audio.mode.setCurrentText('Noisy Room')
        assert dialog.pause.value() == 320
        dialog.audio.mode.setCurrentText('Low CPU')
        dialog.audio.mode.setCurrentText('Noisy Room')
        assert not dialog.audio.duplex.isChecked()
        dialog.audio.duplex.setChecked(True)
        dialog.pause.setValue(800)
        settings = dialog.build_updated_settings()
        assert settings.mic_name == 'USB microphone' and settings.hybrid_vad
        assert settings.barge_in_enabled and settings.full_duplex and not settings.voice_one_turn
        vad = compat.live_config(settings)['realtime_input_config']['automatic_activity_detection']
        assert vad['silence_duration_ms'] == 800 and vad['prefix_padding_ms'] == 200
        assert vad['start_of_speech_sensitivity'] == 'START_SENSITIVITY_LOW'
    finally:
        dialog.close()


@pytest.mark.parametrize('one_turn', [True, False])
def test_live_reply_and_manual_stop_release_mic(monkeypatch, one_turn):
    from google.genai import types  # exclude cold SDK import from the mock transport timer
    from src import gemini_live as live, audio_quality
    closed, written, sent = [], [], []
    callbacks = []

    class FakeStream:
        def __init__(self, factory, **kw):
            self.kw = kw
            self.stop = threading.Event()
            self.thread = None
        def __enter__(self):
            callback = self.kw.get('callback')
            if callback:
                def capture():
                    while not self.stop.wait(.01):
                        callback(bytes(640), 320, None, None)
                self.thread = threading.Thread(target=capture)
                self.thread.start()
            return self
        def write(self, data):
            written.append(len(data))
        def __exit__(self, *args):
            self.stop.set()
            if self.thread:
                self.thread.join(1)
                closed.append(True)

    session = MagicMock()
    async def send(**kwargs):
        sent.append(kwargs)
    session.send_realtime_input = send
    async def receive():
        yield NS(server_content=NS(model_turn=NS(parts=[NS(inline_data=NS(data=bytes(2400)))])))
        await asyncio.sleep(.12)
        yield NS(server_content=NS(turn_complete=True))
        await asyncio.sleep(10)
    session.receive = receive
    client = MagicMock()
    client.aio.__aenter__.return_value = client.aio
    client.aio.live.connect.return_value.__aenter__.return_value = session
    monkeypatch.setattr(compat, 'client_for', lambda _: client)
    monkeypatch.setattr(live, 'Stream', FakeStream)
    monkeypatch.setattr(live, 'SPEAKER_ECHO_TAIL_SECONDS', .15)
    monkeypatch.setattr(audio_quality, 'Cleaner', lambda *a: NS(echo=None, active=False, apm=True, detector=True, prob=0., raw_level=0., sensitivity=1., process=lambda b: b))
    manager = live.GeminiLiveManager(AppSettings(api_key='test', voice_one_turn=one_turn))
    async def run():
        task = asyncio.create_task(manager._live_session_main('fake-model'))
        if not one_turn:
            await asyncio.sleep(.5)
            assert not task.done(), 'Continuous voice stopped after one reply'
            assert not closed, 'Mic closed before manual stop'
            manager.stop_session()
        await asyncio.wait_for(task, 3)
    asyncio.run(run())
    assert closed == [True] and sum(written) == 2400
    assert sent and all(not any(item['audio'].data) for item in sent)


@pytest.mark.parametrize("followup",[False,True])
def test_direct_highlight_explicit_mic_no_chat_popup(monkeypatch,followup):
    from src.screen_overlay import CaptureBundle
    monkeypatch.setattr(main, 'load_settings', lambda: AppSettings(api_key='test'))
    monkeypatch.setattr(main, 'save_settings', lambda *_: None)
    app = main.QApplication.instance() or main.QApplication([])
    owner = main.DesktopPetApp(app)
    owner.register_shortcuts = Mock()
    owner.live.start_session = Mock()
    owner._settings.highlight_followup_mic = followup
    owner.live.send_screen_bundle = Mock()
    owner.live.is_active = Mock(return_value=False)
    bundle = CaptureBundle(
        full_jpeg=b'full', crop_jpeg=b'crop', cursor_pos=(10, 10), mode='underline', capture_id=1
    )
    try:
        owner._on_direct_highlight(bundle)
        assert not owner._chat.isVisible(), 'Chat popup must stay closed on underline'
        assert owner._voice_requested is followup
        owner.live.start_session.assert_called_once()
        kwargs = owner.live.start_session.call_args.kwargs
        assert kwargs['initial_bundle'] is bundle
        assert kwargs['output_only'] is (not followup)
        assert 'underlined' in kwargs['initial_prompt'].lower()
    finally:
        owner.shutdown()


@pytest.mark.skip(reason="Legacy fallback voice backend removed in v4.0.0")
def test_fallback_auto_explain_then_listens_for_followup(monkeypatch):
    from src.screen_overlay import CaptureBundle
    from src.voice_fallback import FallbackVoiceManager

    voice = FallbackVoiceManager(AppSettings(api_key='test', voice_one_turn=False))
    bundle = CaptureBundle(
        full_jpeg=b'full', crop_jpeg=b'crop', cursor_pos=(10, 10), mode='underline', capture_id=2
    )
    calls = []
    recorded = []

    def fake_record():
        recorded.append(True)
        return b'followup-audio'

    def fake_ask(wav_bytes, bnd, hint):
        calls.append((wav_bytes, bnd, hint))
        return 'First explanation' if wav_bytes is None else 'Followup answer'

    spoken = []
    def fake_speak(text):
        spoken.append(text)
        if len(spoken) == 2:
            voice.stop()

    monkeypatch.setattr(voice, '_record_utterance_wav', fake_record)
    monkeypatch.setattr(voice, '_ask_gemini_flash_audio', fake_ask)
    monkeypatch.setattr(voice, '_speak_text', fake_speak)

    voice._run_turn(bundle, 'Explain underline', auto_explain=True)
    assert len(calls) == 2
    assert calls[0][0] is None and calls[0][1] is bundle  # Turn 1: direct explain without mic wait
    assert calls[1][0] == b'followup-audio' and calls[1][1] is None  # Turn 2: mic ON for follow-up
    assert len(recorded) == 1
    assert spoken == ['First explanation', 'Followup answer']


def test_live_first_underline_atomic_and_live_screen_stream(monkeypatch):
    from google.genai import types  # exclude cold SDK import from the mock transport timer
    from src import gemini_live as live, audio_quality
    from src.screen_overlay import CaptureBundle

    class FakeStream:
        def __init__(self, factory, **kw):
            self.kw = kw
        def __enter__(self):
            return self
        def write(self, data):
            pass
        def __exit__(self, *args):
            pass

    cc_calls, rt_calls = [], []
    session = MagicMock()
    async def send_cc(turns, turn_complete=True):
        cc_calls.append((turns, turn_complete))
    async def send_rt(**kwargs):
        rt_calls.append(kwargs)
    async def receive():
        await asyncio.sleep(5)
        if False:
            yield None

    session.send_client_content = send_cc
    session.send_realtime_input = send_rt
    session.receive = receive
    client = MagicMock()
    client.aio.__aenter__.return_value = client.aio
    client.aio.live.connect.return_value.__aenter__.return_value = session

    monkeypatch.setattr(compat, 'client_for', lambda _: client)
    monkeypatch.setattr(live, 'Stream', FakeStream)
    monkeypatch.setattr(live, 'capture_live_frame', lambda _blocked='': (b'live-frame-1', bytes([20] * 256)))
    monkeypatch.setattr(audio_quality, 'Cleaner', lambda *a: NS(echo=None, active=False, apm=True, detector=True, prob=0., raw_level=0., sensitivity=1., process=lambda b: b))

    manager = live.GeminiLiveManager(AppSettings(api_key='test', voice_one_turn=False))
    manager.set_live_screen_enabled(True)
    manager._pending_initial_bundle = CaptureBundle(
        full_jpeg=b'full-jpg', crop_jpeg=b'crop-jpg', cursor_pos=(10, 10), mode='underline', capture_id=1
    )
    manager._pending_initial_prompt = 'Explain this underlined text'

    async def run():
        task = asyncio.create_task(manager._live_session_main('fake-model'))
        await asyncio.sleep(0.35)
        manager.stop_session()
        await asyncio.wait_for(task, 3)

    asyncio.run(run())
    assert len(cc_calls) == 1
    turns, turn_complete = cc_calls[0]
    assert turn_complete is True and len(turns) == 1 and len(turns[0].parts) == 3
    assert any('video' in item and item['video'].data == b'live-frame-1' for item in rt_calls)


def test_fresh_mic_defaults_and_auto_noise_tracking(tmp_path):
    from src.audio_quality import Cleaner
    settings = load_settings(tmp_path)
    assert settings.audio_mode == "Auto" and settings.mic_sensitivity == 135
    assert settings.barge_in_enabled and settings.full_duplex
    assert not settings.prefer_fallback_voice and not settings.voice_one_turn
    vad = compat.live_config(settings)["realtime_input_config"]["automatic_activity_detection"]
    assert vad["silence_duration_ms"] == 320
    c = Cleaner(settings)
    for _ in range(30):
        c.process(bytes(640))
    assert c.noise < settings.mic_floor


def test_upgrade_previous_mic_pro_and_keep_later_choices(tmp_path):
    (tmp_path/"settings.json").write_text(json.dumps(dict(
        voice_controls_version=2, barge_in_enabled=False, full_duplex=False,
        prefer_fallback_voice=True, audio_mode="Low CPU", mic_name="USB",
        mic_floor=87, voice_pause_ms=650, privacy_locked=True)))
    upgraded = load_settings(tmp_path)
    assert not upgraded.full_duplex and not upgraded.barge_in_enabled
    assert not upgraded.prefer_fallback_voice and upgraded.audio_mode == "Low CPU"
    assert upgraded.mic_name == "USB" and upgraded.mic_floor == 87
    assert upgraded.privacy_locked and upgraded.voice_pause_ms == 650
    app = main.QApplication.instance() or main.QApplication([])
    dialog = main.SettingsDialog(upgraded)
    try:
        dialog.barge.setChecked(False)
        dialog.audio.mode.setCurrentText("Low CPU")
        dialog.pause.setValue(650)
        save_settings(dialog.build_updated_settings(), tmp_path)
        restored = load_settings(tmp_path)
        assert not restored.full_duplex and not restored.barge_in_enabled
        assert restored.audio_mode == "Low CPU"
        assert restored.voice_pause_ms == 650 and restored.privacy_locked
    finally:
        dialog.close()
