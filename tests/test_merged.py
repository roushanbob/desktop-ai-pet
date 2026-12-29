"""Cross-build regressions. Only temporary profiles, synthetic audio and images."""
import io
import sys
import json
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import Mock, MagicMock, patch

import pytest
from PIL import Image
from src import config, main, compat, gemini_live, voice_latency, privacy_ui
from src.config import AppSettings
from src.screen_overlay import CaptureBundle


@pytest.fixture
def owner(monkeypatch):
    app = main.QApplication.instance() or main.QApplication([])
    monkeypatch.setattr(main, "load_settings", lambda: AppSettings(api_key="fake", sound_cues_enabled=False))
    obj = main.DesktopPetApp(app)
    obj.live.start_session = Mock()
    try:
        yield obj
    finally:
        obj.shutdown()


@pytest.mark.skipif(sys.platform != 'win32', reason="Windows DPAPI")
def test_protect_key_and_migrate_both_files(tmp_path):
    raw = "Private-test-value-X"
    path = tmp_path/"settings.json"
    path.write_text(json.dumps(dict(api_key=raw, pet_name="Neo")))
    s = config.load_settings(tmp_path)
    assert s.api_key == raw and s.pet_name == "Neo"
    for p in (path, tmp_path/"settings.bak"):
        assert raw not in p.read_text()
        assert config._read_settings(p).api_key == raw
    s.api_key = ""
    config.save_settings(s,tmp_path)
    assert all(not config._read_settings(p).api_key for p in (path, tmp_path/"settings.bak"))


def test_key_protection_failure_never_writes_plaintext(tmp_path, monkeypatch):
    import win32crypt
    monkeypatch.setattr(win32crypt,"CryptProtectData",Mock(side_effect=RuntimeError("unavailable")))
    config.save_settings(AppSettings(api_key="sensitive",pet_name="B"),tmp_path)
    assert "sensitive" not in (tmp_path/"settings.json").read_text()
    s = config.load_settings(tmp_path)
    assert s.pet_name == "B" and not s.api_key


def test_ghost_and_saved_position(owner):
    owner._pet.show()
    owner.ghost_monitor.fullscreen_changed.emit(True)
    assert not owner._pet.isVisible()
    owner.ghost_monitor.fullscreen_changed.emit(False)
    assert owner._pet.isVisible()
    owner.ghost_monitor.activity_mood_changed.emit("coding")
    assert owner._pet._activity_mood=="coding"
    owner._pet.position_changed.emit(112,213)
    restored=config.load_settings()
    assert (restored.pet_x,restored.pet_y)==(112,213)
    dlg=main.SettingsDialog(restored)
    dlg.auto_ghost.setChecked(False)
    dlg.context_moods.setChecked(False)
    dlg.audio.speed.setValue(110)
    dlg.audio.eq.setCurrentText("Warm")
    settings=dlg.build_updated_settings()
    dlg.close()
    owner._apply_settings(settings)
    assert not owner.ghost_monitor._auto_ghost_enabled
    assert not owner.ghost_monitor._context_moods_enabled
    assert (settings.voice_speed,settings.speaker_eq)==(110,"Warm")


def test_highlight_permission_and_cancellation(owner,monkeypatch):
    buf=io.BytesIO()
    Image.new("RGB",(200,120),"red").save(buf,"JPEG")
    full=io.BytesIO()
    Image.new("RGB",(800,450),"green").save(full,"JPEG")
    bundle=CaptureBundle(full.getvalue(),buf.getvalue(),(0,0),"underline",1)
    assert owner._settings.review_highlights and owner._settings.review_before_sharing
    dlg=MagicMock()
    dlg.canvas.image=Image.new("RGB",(20,30),"blue")
    dlg.exec.return_value=False
    monkeypatch.setattr(privacy_ui,"Review",Mock(return_value=dlg))
    owner.underline_monitor.bundle_ready.emit(bundle)
    owner.live.start_session.assert_not_called()
    assert privacy_ui.Review.call_args.args[0].size == (200,120)
    dlg.exec.return_value=True
    dlg.confirm.isChecked.return_value=True
    dlg.canvas.image=Image.new("RGB",(20,30),"blue")
    owner.direct_draw.bundle_ready.emit(bundle)
    args=owner.live.start_session.call_args.kwargs
    assert args["output_only"]
    outgoing=args["initial_bundle"]
    assert not outgoing.crop_jpeg
    assert Image.open(io.BytesIO(outgoing.full_jpeg)).size==(20,30)
    owner.live.start_session.reset_mock()
    dlg.exec.side_effect=lambda: (owner._cancel_highlights(), True)[1]
    dlg.canvas.image=Image.new("RGB",(20,30),"blue")
    owner.underline_monitor.bundle_ready.emit(bundle)
    owner.live.start_session.assert_not_called()


def test_speaker_policy():
    for mode,want in [("Auto",False),("Quiet Room",False),("Noisy Room",False),("Low CPU",False),("Headphones",True)]:
        s=AppSettings(audio_mode=mode)
        assert gemini_live.use_full_duplex(s) is want
        s.full_duplex=False
        assert not gemini_live.use_full_duplex(s)


@pytest.mark.parametrize("pause",[320,500,800])
def test_20ms_blocks_against_32ms_detector(pause):
    s=AppSettings(voice_pause_ms=pause)
    vad=voice_latency.HybridVad(s)
    c=NS(detector=True,prob=.9,active=True)
    for i in range(16):
        c.detector_updated=((i+1)*320//512 != i*320//512)
        assert not vad.push(c,320)
    c.prob,c.active=0.,False
    for i in range(pause//20):
        c.detector_updated=((i+1)*320//512 != i*320//512)
        assert vad.push(c,320) == (i+1==pause//20)


def test_empty_stream_does_not_spin(monkeypatch):
    api, session=MagicMock(),MagicMock()
    api.aio.__aenter__.return_value=api.aio
    api.aio.live.connect.return_value.__aenter__.return_value=session
    monkeypatch.setattr(compat,"client_for",lambda *_:api)
    monkeypatch.setattr(gemini_live,"Stream",MagicMock())
    calls=[]
    async def empty():
        calls.append(1)
        if len(calls)>1:
            raise AssertionError("closed stream re-entered")
        if False:
            yield
    session.receive=empty
    m=gemini_live.GeminiLiveManager(AppSettings(api_key="fake"))
    async def run():
        await asyncio.wait_for(m._live_session_main("fake"),10)
    with pytest.raises(ConnectionError):
        asyncio.run(run())


def test_benchmark_has_real_settings_type():
    import benchmark
    assert benchmark.AppSettings is AppSettings


def test_no_queued_start_after_stop_or_lock():
    m=gemini_live.GeminiLiveManager(AppSettings(api_key="fake"))
    m._thread=Mock()
    m._thread.is_alive.return_value=True
    m.stop_session()
    m.start_session()
    assert m._pending_restart is not None
    m.clear_history()
    assert m._pending_restart is None
    m._settings.privacy_locked=True
    m.start_session()
    assert m._pending_restart is None

def test_api_diagnostics_uses_blank_profile(owner,monkeypatch):
    owner._settings.pet_name="Private profile name"
    owner._settings.memory_notes="private notes"
    dlg=main.SettingsDialog(owner._settings)
    diag=Mock(return_value=(None,"Sample checks successful"))
    monkeypatch.setattr(compat,"diagnose",diag)
    dlg.live_model.setCurrentText("gemini-3.8-live")
    dlg.text_model.setCurrentText("gemini-3.5-flash-lite")
    dlg.voice_name.setCurrentText("Puck")
    dlg.test_api.click()
    from PySide6.QtTest import QTest
    for _ in range(100):
        if dlg.test_api.isEnabled():
            break
        QTest.qWait(10)
    assert dlg.api_report.toPlainText()=="Sample checks successful"
    sample=diag.call_args.args[0]
    assert not sample.memory_notes and sample.pet_name!=owner._settings.pet_name
    assert sample.voice_name=="Puck" and not sample.quick_controls_enabled
    assert dlg.build_updated_settings().live_model=="gemini-3.8-live"
    dlg.close()


def test_bad_preview_no_fallback_to_raw_screen(owner):
    owner._review_highlight(CaptureBundle(b"invalid",b"invalid",(1,1),"underline",2))
    owner.live.start_session.assert_not_called()


def test_privacy_mode_stops_all_screen_sources(owner,monkeypatch):
    owner._settings.screen_mode="Privacy Mode"
    owner._settings.review_highlights=False
    owner._review_highlight(CaptureBundle(b"raw",b"crop",(1,1),"underline",3))
    owner.live.start_session.assert_not_called()
    owner._on_screen_vision_toggled(True)
    assert not owner.live.is_live_screen_enabled()
    owner.text.stream_reply=Mock()
    owner.send("describe this",True)
    owner.text.stream_reply.assert_not_called()


def test_screen_opt_in_and_clear(owner,monkeypatch):
    monkeypatch.setattr(main.QMessageBox,"question",Mock(return_value=main.QMessageBox.No))
    owner._on_screen_vision_toggled(True)
    assert not owner.live.is_live_screen_enabled()
    main.QMessageBox.question.return_value=main.QMessageBox.Yes
    owner._on_screen_vision_toggled(True)
    assert owner.live.is_live_screen_enabled()
    owner.clear_chat()
    assert not owner.live.is_live_screen_enabled()
    assert not owner._chat._include_screen


def test_clear_no_late_text_or_voice_db_writes(owner):
    owner._settings.auto_memory_enabled=True
    owner.live._live_user_buf.append("pending test phrase")
    owner.clear_chat()
    owner.live._flush_live_transcripts()
    assert not owner.brain_db.get_recent_conversations(limit=10)
    owner._chat.append_assistant_chunk=Mock()
    owner._handle_text_event(owner._text_epoch-1,"chunk","cancelled")
    owner._chat.append_assistant_chunk.assert_not_called()


def test_real_sdk_accepts_live_config_with_tools(owner):
    from google.genai import types
    s=AppSettings()
    cfg=compat.live_config(s,tools=owner.tool_executor.live_tools_payload(),model="gemini-3.8-live")
    assert "thinking_config" not in cfg
    model=types.LiveConnectConfig(**cfg)
    assert model.realtime_input_config.automatic_activity_detection.silence_duration_ms==320
    assert len(model.tools[0].function_declarations)>=5


def test_moving_pet_does_not_erase_old_audio_settings(owner,tmp_path):
    dlg=main.SettingsDialog(AppSettings(voice_pause_ms=700,voice_speed=93,speaker_eq="Natural"))
    s=dlg.build_updated_settings()
    assert (s.voice_pause_ms,s.voice_speed,s.speaker_eq)==(700,93,"Natural")
    dlg.close()


def test_setup_choices_for_new_profile():
    s=AppSettings()
    assert not s.quick_controls_enabled
    assert s.review_highlights and s.review_before_sharing
    assert not s.highlight_followup_mic and not s.include_screen_default
    assert "sensitive" not in repr(AppSettings(api_key="sensitive"))
