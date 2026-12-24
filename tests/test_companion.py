from datetime import datetime, date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import time

from PIL import Image
import pytest

from src import companion as c, skins, compat
from src.config import AppSettings, save_settings, load_settings
from src.gemini_live import GeminiTextClient, _ChatTurn


def test_defaults_and_upgrade(tmp_path):
    (tmp_path/"settings.json").write_text('{"pet_name":"Pixel","memory_enabled":true}')
    s = load_settings(tmp_path)
    assert s.pet_name == "Pixel" and s.memory_enabled
    new = AppSettings()
    assert (s.skin,s.personality,s.friendship,s.screen_mode) == ("Robo","Best Friend",True,"Balanced")
    assert not (new.memory_enabled or new.tracking or new.suggestions or new.wake_word_enabled)
    assert new.language.startswith("Hinglish")


@pytest.mark.parametrize("name",c.SKINS)
def test_complete_animations(name):
    paths = set()
    for state in c.STATES:
        file = skins.path(name,state)
        paths.add(file)
        if name!="Robo":
            assert file.parent.name==name
        with Image.open(file) as im:
            assert im.n_frames>=2 and im.size==(320,320)
            im.seek(im.n_frames-1)
            im.load()
    assert len(paths)==8


def test_custom_import(tmp_path, monkeypatch):
    root = tmp_path/"library"
    incoming = tmp_path/"Blue"
    incoming.mkdir()
    monkeypatch.setattr(skins,"folder",lambda:root)
    (incoming/"idle.webp").write_bytes(skins.path("Draco","idle").read_bytes())
    (incoming/"ignored.txt").write_text("ignored")
    label=skins.install(incoming)
    assert label in skins.options()
    assert skins.path(label,"thinking")==root/"Blue"/"idle.webp"
    assert not (root/"Blue"/"ignored.txt").exists()
    with Image.open(skins.path(label,"idle")) as im:
        assert im.n_frames>1
    with pytest.raises(ValueError):
        skins.install(incoming)


def test_malformed_import(tmp_path):
    (tmp_path/"idle.webp").write_bytes(b"not a skin")
    with pytest.raises(OSError):
        skins.install(tmp_path,tmp_path/"out")
    assert not list((tmp_path/"out").iterdir())


@pytest.mark.parametrize("style", list(c.STYLES))
def test_voice_and_chat_personalities(style):
    s=AppSettings(personality=style,custom_style="Use examples from sports")
    prompt=s.build_system_instruction()
    assert c.STYLES[style] in prompt
    assert ("examples from sports" in prompt)==(style=="Custom")
    assert compat.live_config(s)["system_instruction"]==prompt


def test_xp_no_decay_and_cap(tmp_path):
    s=AppSettings()
    assert c.award(s,"chat",date(2026,1,1))==30
    assert c.award(s,"task",date(2026,1,1))==30
    assert c.award(s,"goal",date(2026,2,2))==70
    save_settings(s,tmp_path)
    s=load_settings(tmp_path)
    assert s.xp==130 and c.level(s)==2
    s.friendship=False
    assert not c.award(s,"voice") and s.xp==130
    s.friendship=True
    s.xp=9899
    c.award(s,"focus")
    assert c.level(s)==100 and c.tier(100)[1]=="Legendary Buddy"


def test_tracking_and_advice_are_independent():
    coach=c.Coach()
    s=AppSettings()
    now=datetime(2026,1,1,12)
    for i in range(100):
        assert coach.sample(s,"code",now+timedelta(seconds=i*30))==("",False)
    assert not s.study_hours
    s.tracking=True
    for i in range(25):
        assert not coach.sample(s,"study",now+timedelta(seconds=i*30))[0]
    assert s.study_hours=={"12":["2026-01-01"]}


def test_routine_is_learned_and_persisted(tmp_path):
    s=AppSettings(tracking=True,suggestions=True)
    now=datetime(2026,1,1,20)
    for day in range(3):
        coach=c.Coach()
        for step in range(22):
            coach.sample(s,"study",now+timedelta(days=day,seconds=30*step))
    save_settings(s,tmp_path)
    s=load_settings(tmp_path)
    coach=c.Coach()
    assert "study" in coach.sample(s,"other",now+timedelta(days=3))[0]
    assert not coach.sample(s,"other",now+timedelta(days=3,seconds=30))[0]


@pytest.mark.parametrize("kind,minutes,keyword",[("code",90,"coding"),("video",30,"focus"),("other",60,"paani")])
def test_habit_thresholds(kind,minutes,keyword):
    s=AppSettings(tracking=True,suggestions=True,frequency=10)
    coach=c.Coach()
    now=datetime(2026,1,1,11)
    for step in range(minutes*2+1):
        tip,_=coach.sample(s,kind,now+timedelta(seconds=step*30))
    assert keyword in tip.lower()


def test_filters_and_quiet_modes():
    s=AppSettings(tracking=True,suggestions=True,ignore_apps="work")
    snap=SimpleNamespace(title="personal.py",is_fullscreen=False,activity_mood="coding")
    assert c.category(s,snap,"code.exe")=="code"
    assert c.category(s,snap,"Work.exe") is None
    snap.is_fullscreen=True
    assert c.category(s,snap,"code.exe") is None
    snap.is_fullscreen=False
    snap.title="Incognito"
    assert c.category(s,snap,"chrome.exe") is None
    assert c.in_hours(1,20,4) and not c.in_hours(5,20,4)
    s.dnd=True
    coach=c.Coach()
    for i in range(6):
        assert not coach.sample(s,"code",datetime(2026,1,1,12,i))[0]
    coach.start_focus(1)
    s.dnd=False
    assert not coach.sample(s,"code",datetime(2026,1,1,12,6))[0]


def test_private_draft_and_reminders(tmp_path):
    s=AppSettings(reminders="2026-01-10 10:00 My private task")
    client=GeminiTextClient(s)
    client._history.append(_ChatTurn("user","Test my module. Extra.",time.time()))
    s.recap=client.recap_draft()
    assert "Test my module" in s.recap and "Extra" not in s.recap
    assert s.recap not in s.build_system_instruction()
    s.memory_enabled=True
    save_settings(s,tmp_path)
    s=load_settings(tmp_path)
    assert "Test my module" in s.build_system_instruction()
    assert "private task" not in s.build_system_instruction()
    now=datetime(2026,1,10,11)
    assert c.due(s,now)=="My private task"
    assert not c.due(s,now)


@pytest.fixture
def ui(tmp_path,monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from src import main
    monkeypatch.setattr(main,"load_settings",lambda:load_settings(tmp_path))
    monkeypatch.setattr(main,"save_settings",lambda s:save_settings(s,tmp_path))
    app=main.QApplication.instance() or main.QApplication([])
    pet=main.DesktopPetApp(app)
    yield main,pet
    pet._coach_timer.stop()
    pet._pet.close()
    app.processEvents()


def test_all_pages_and_switch(ui):
    main,pet=ui
    dialog=main.SettingsDialog(pet._settings)
    dialog.show()
    dialog._sidebar.setCurrentRow(6)
    dialog.prefs.buttons["Panda"].click()
    dialog.prefs.style.setCurrentText("Teacher")
    dialog.prefs.track.setChecked(True)
    dialog.prefs.tips.setChecked(True)
    dialog.accept()
    updated=dialog.build_updated_settings()
    pet._apply_profile(updated)
    assert pet._pet.skin=="Panda" and pet._coach_timer.isActive()
    assert Path(pet._pet._sprite_canvas._movie.fileName()) == skins.path("Panda", "idle")
    assert c.STYLES["Teacher"] in pet._fallback_voice._settings.build_system_instruction()


def test_local_plans_never_network(ui,monkeypatch,tmp_path):
    main,pet=ui
    req=Mock()
    monkeypatch.setattr(main,"request_image",req)
    pet._text_client.stream_reply=Mock()
    for text in ("/task review", "/goal Learn", "/tasks","/done 1","/done 1","/remind 2099-01-01 12:00 Lunch","/focus 10"):
        pet._on_chat_send(text,True)
    assert pet._settings.xp==100
    pet._coach.focus_until=time.monotonic()-1
    pet._alert=Mock()
    pet._coach_tick()
    assert load_settings(tmp_path).xp==125
    assert "Lunch" in load_settings(tmp_path).reminders
    req.assert_not_called()
    pet._text_client.stream_reply.assert_not_called()


def test_no_sampling_when_disabled_or_locked(ui,monkeypatch):
    main,pet=ui
    reader=Mock()
    monkeypatch.setattr(c,"current_category",reader)
    assert not pet._coach_timer.isActive()
    pet._coach_tick()
    pet._settings.tracking=True
    pet._emergency()
    pet._coach_tick()
    reader.assert_not_called()


def test_daily_local_commands(ui, tmp_path):
    main, pet = ui
    pet._text_client.stream_reply = Mock()
    pet._review = Mock()
    for text in ("Note kar le Buy milk", "add task Call Mom", "aaj kya karna hai",
                 "kal 8 baje yaad dilana", "shaam", "message Walk", "/today", "/notes"):
        pet._on_chat_send(text, True)
    s = load_settings(tmp_path)
    assert s.daily_notes == ["Buy milk"]
    assert "Buy milk" not in s.build_system_instruction()
    assert s.tasks[0].endswith("Call Mom")
    assert s.reminders.endswith("20:00 Walk")
    pet._collect_pc_text("mera pehla ")
    pet._collect_pc_text("task complete ho gaya")
    pet._finish_pc_text()
    pet._on_chat_send("/delnote 1", False)
    assert not load_settings(tmp_path).daily_notes
    assert not load_settings(tmp_path).tasks
    pet._review.assert_not_called()
    pet._text_client.stream_reply.assert_not_called()


def test_failed_daily_save(ui, monkeypatch):
    main, pet = ui
    monkeypatch.setattr(main, "save_settings", Mock(side_effect=OSError()))
    pet._chat.append_system_note = Mock()
    for text in ("note kar le milk", "add task Test", "10 min baad tea yaad dilana"):
        pet._on_chat_send(text, False)
        assert "could not" in pet._chat.append_system_note.call_args.args[0].lower()
    assert not pet._settings.tasks and not pet._settings.daily_notes and not pet._settings.reminders


def test_daily_buttons_without_screen(ui):
    main, pet = ui
    pet._review = Mock()
    pet._text_client.stream_reply = Mock()
    buttons = {btn.text():btn for btn in pet._chat.findChildren(main.QPushButton,"QuickBtn")}
    for text in ("Today", "Notes", "Timer", "Simplify", "Example"):
        pet._chat._screen_btn.setChecked(True)
        buttons[text].click()
        assert not pet._chat._screen_btn.isChecked()
    pet._review.assert_not_called()
    pet._text_client.stream_reply.assert_not_called()


def test_snooze_after_alert(ui, tmp_path):
    main, pet = ui
    pet._alert = Mock()
    pet._settings.reminders = "2020-01-01 09:00 Tea"
    pet._coach_tick()
    pet._alert.assert_called_once_with("Tea")
    pet._on_chat_send("snooze", False)
    stamp, msg = c.reminder(load_settings(tmp_path).reminders)
    assert msg == "Tea" and datetime.now() < stamp <= datetime.now()+timedelta(minutes=10)
