from unittest.mock import Mock
import pytest
from src import spoken_controls as sc, automation, config
from src.config import AppSettings


def pet():
    o=Mock()
    o._locked=o._reviewing=o._settings_open=o._voice_shortcut_running=False
    o._settings=AppSettings(pet_name="Pixel",pc_control_enabled=True)
    o._voice_typing.is_active.return_value=False
    o._pc_allowed.return_value=True
    o._own_hwnds.return_value=[12]
    o._live.is_active.return_value=True
    o._fallback_voice.is_active.return_value=False
    return o


@pytest.mark.parametrize("text,action",[
 ("Chotu, voice typing shuru karo.","typing"),("Start voice typing","typing"),
 ("Pixel voice typing kholo","typing"),("वॉइस टाइपिंग शुरू करो","typing"),
 ("hide pet","hide"),("pet dikhao","show"),("privacy lock lagao","lock"),
 ("pet chat kholo","chat_show"),("stop voice chat","voice_off"),
 ("start voice chat","voice_on"),("screen area select karo","area"),
 ("apna character change karo","nextskin"),("size bada karo","larger"),
 ("pet size 160","size"),("pet chhota karo","smaller"),("focus mode shuru karo","focus"),
 ("stop focus","stopfocus"),("run shortcut study time","custom")])
def test_commands(text,action):
    assert sc.parse(text,"Pixel")[0]==action


@pytest.mark.parametrize("text",["typing shuru mat karo","what is voice typing","do not lock privacy","/queue hide pet","privacy unlock","how to hide pet","open settings","reminders dikhao"])
def test_no_accidental_action(text):
    assert sc.parse(text) is None


@pytest.mark.parametrize("page",range(12))
def test_pages(page):
    o=pet()
    assert automation.handle(o,"open "+sc.PAGES[page].split('|')[0])
    o.open_settings.assert_called_once_with(page=page)


def test_live_dictation(monkeypatch):
    from src import main,dictation_ui,screen_overlay
    o=pet()
    o._settings.api_key='dummy'
    o._live_uttr_buf='Pixel voice typing shuru karo'
    o._live_text_shown=True
    o.toggle_voice_typing=lambda hold:main.DesktopPetApp.toggle_voice_typing(o,hold)
    monkeypatch.setattr(dictation_ui,'focus',lambda:(50,51))
    monkeypatch.setattr(screen_overlay,'_active_window_title',lambda:'Test')
    main.DesktopPetApp._finish_pc_text(o)
    o._voice_typing.start_dictation.assert_called_once_with("Test",False)
    o._live.stop_session.assert_called_once()
    assert o._target==(50,51)


def test_local_voice(monkeypatch):
    from src import voice_fallback,local_stt,dictation_ui
    o=pet()
    fb=voice_fallback.FallbackVoiceManager(o._settings)
    monkeypatch.setattr(local_stt,"is_available",lambda:True)
    monkeypatch.setattr(local_stt,"transcribe_pcm16",lambda *_:"start voice typing")
    monkeypatch.setattr(dictation_ui,"focus",lambda:(50,51))
    fb.automation_requested.connect(lambda text: automation.handle(o,text))
    assert fb._try_offline_pc_command(b"mock")==("start voice typing","")
    o.toggle_voice_typing.assert_called_once_with(hold=False)


def test_focus_and_lock(monkeypatch):
    from src import dictation_ui
    o=pet()
    for focus in [None,(12,44)]:
        monkeypatch.setattr(dictation_ui,'focus',lambda:focus)
        automation.handle(o,'start voice typing')
    o.toggle_voice_typing.assert_not_called()
    automation.handle(o,'shortcut control shift p')
    o._emergency.assert_called_once()
    o._locked=True
    monkeypatch.setattr(dictation_ui,'focus',lambda:(10,20))
    automation.handle(o,'start voice typing')
    o.toggle_voice_typing.assert_not_called()


def test_custom():
    o=pet()
    o._settings.custom_shortcuts=[dict(name='Study Time',command='Chrome kholo',keys='Ctrl+Alt+K')]
    for text in ('Run shortcut Study Time','shortcut 1 chalao','shortcut ctrl alt k'):
        automation.handle(o,text)
    assert o._on_custom_shortcut.call_count==3
    o._pc_confirm.return_value=False
    automation.handle(o,'run shortcut study time')
    assert o._on_custom_shortcut.call_count==3
    o._settings.shortcut_toggle_pet='Ctrl+Alt+H'
    o._pet.isVisible.return_value=True
    automation.handle(o,'shortcut ctrl alt h')
    o.hide_pet.assert_called_once()


def test_appearance(monkeypatch):
    from src import skins
    o=pet()
    monkeypatch.setattr(skins,'options',lambda:['Robo','Panda'])
    save=Mock()
    monkeypatch.setattr(config,'save_settings',save)
    for t in ('skin panda','pet size 210','pet bada karo','pet size 999'):
        automation.handle(o,t)
    assert (o._settings.skin,o._settings.pet_size)==('Panda',220)
    assert save.call_count==3


def test_area(monkeypatch):
    from src import privacy_ui
    o=pet()
    o._settings.api_key='dummy'
    picker=Mock()
    picker.points=[(1,2),(100,150)]
    monkeypatch.setattr(privacy_ui,'Selector',lambda:picker)
    automation.handle(o,'select screen area')
    o._on_highlight_captured.assert_called_once_with(picker.points,force_review=True)
    o._settings.screen_mode='Privacy Mode'
    automation.handle(o,'select screen area')
    assert o._on_highlight_captured.call_count==1


def test_actual_shortcut_dialog(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from src import main,audio_quality
    monkeypatch.setattr(audio_quality,'devices',lambda:[(1,'Mock')])
    monkeypatch.setattr(main.SettingsDialog,'_detect_models',lambda *_:None)
    app=main.QApplication.instance() or main.QApplication([])
    d=main.SettingsDialog(AppSettings())
    d._custom_sc_keys.setShortcutValue('Ctrl+Alt+K')
    d._voice_alias.setText('Study time')
    add=next(btn for btn in d._stack.widget(10).findChildren(main.QPushButton) if btn.text()=='+ Add')
    add.click()
    assert d.build_updated_settings().custom_shortcuts[-1]['name']=='Study time'
    d.reject()
    d.deleteLater()
    app.processEvents()

def test_dictation_voice_stop_and_lock():
    from src import voice_typing,main
    o=pet()
    assert voice_typing.parse_dictation_action("voice typing band karo")=="stop"
    assert voice_typing.parse_dictation_action("privacy lock lagao")=="privacy_lock"
    main.DesktopPetApp._on_voice_typing_action(o,"privacy_lock")
    o._emergency.assert_called_once()


def test_shortcut_keys(monkeypatch):
    from src import dictation_ui
    o=pet()
    monkeypatch.setattr(dictation_ui,'focus',lambda:(51,52))
    automation.handle(o,'Control plus shift plus space')
    o.toggle_voice_typing.assert_called_once_with(hold=False)
    automation.handle(o,'Ctrl+Shift+V')
    o._local.assert_called_once_with('quiet','',voice=True)
    automation.handle(o,'focus mode 45 minutes')
    o._local.assert_called_with('focus','45',voice=True)
