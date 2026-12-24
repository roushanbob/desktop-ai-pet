import json
from pathlib import Path
from unittest.mock import Mock
from src import config, main

def test_old_profile(tmp_path):
    (tmp_path/'settings.json').write_text(json.dumps({'pet_name':'Pixel','reminders':'old','voice_typing_enabled':True,'pc_control_enabled':True}))
    settings=config.load_settings(tmp_path)
    assert settings.pet_name=='Pixel'
    assert not hasattr(settings,'reminders')
    assert not hasattr(settings,'voice_typing_enabled')

def test_app_and_chat(monkeypatch):
    monkeypatch.setattr(main,'load_settings',lambda:config.AppSettings(api_key='test'))
    monkeypatch.setattr(main,'save_settings',lambda *_:None)
    app=main.QApplication.instance() or main.QApplication([])
    owner=main.DesktopPetApp(app)
    owner.text.stream_reply=Mock()
    owner.send('Hello',False)
    assert owner.text.stream_reply.call_args.kwargs['capture'] is None
    owner.finished()
    dialog=main.SettingsDialog(owner._settings)
    assert dialog.build_updated_settings().pet_name=='Chotu'
    assert not hasattr(owner,'_voice_typing') and not hasattr(owner,'_reminder_timer')
    owner.live.start_session=Mock()
    owner.toggle_voice()
    owner.live.start_session.assert_called_once()
    owner.shutdown()
    dialog.close()

def test_removed_engines():
    root=Path(config.get_base_dir())
    for name in ('voice_typing','dictation_ui','dictation_edits','smart_reminders','daily','quick_timer','local_stt','pc_control','automation'):
        assert not (root/'src'/f'{name}.py').exists()
    code=(root/'src/screen_overlay.py').read_text()
    assert 'GlobalShiftDragHook' not in code
    assert 'SendInput' not in '\n'.join(p.read_text(encoding='utf-8') for p in (root/'src').glob('*.py'))
