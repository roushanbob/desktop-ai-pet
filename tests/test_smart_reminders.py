from datetime import datetime,timedelta
from unittest.mock import Mock
import pytest
from src import daily,companion,smart_reminders as sm
from src.config import AppSettings,load_settings

NOW=datetime(2026,4,3,8,12)

@pytest.mark.parametrize("text,expected",[
 ("aaj 10 pm ko Dawa lena yaad dilana","2026-04-03 22:00 Dawa lena"),
 ("10 tarek ko 6 am me Meeting batana","2026-04-10 06:00 Meeting"),
 ("10 तारीख को सुबह छह बजे दवा लेना याद दिलाना","2026-04-10 06:00 दवा लेना"),
 ("har somwar ko subah 9 baje Call yaad dilana","2026-04-06 09:00 [weekly] Call"),
 ("har mahine ki 31 tarikh ko 8 am bill yad dilana","2026-05-31 08:00 [monthly] bill"),
 ("15 August 2030 ko shaam 6 baje Birthday yaad dilana","2030-08-15 18:00 [yearly] Birthday"),
 ("har saal 2 April 8 pm Party yaad dilana","2027-04-02 20:00 [yearly] Party"),
 ("remind me on August 15, 2030 at 6 pm to call Mom","2030-08-15 18:00 call Mom"),
 ("2027-11-15 22:45 project yaad dilana","2027-11-15 22:45 project"),
 ("1 tarikh ko 6am Tea yaad dilana","2026-05-01 06:00 Tea"),
 ("10/11/2031 ko 12 am Call yaad dilana","2031-11-10 00:00 Call"),
 ("kal 12 pm lunch yaad dilana","2026-04-04 12:00 lunch"),
 ("29 February 9 am Anniversary yaad dilana","2028-02-29 09:00 [yearly] Anniversary"),
 ("parso raat 10 baje Walk yaad dilana","2026-04-05 22:00 Walk"),
 ("10 minute baad dobara yaad dilana","10"),
])
def test_parse(text,expected):
    assert daily.parse(text,NOW)==("snooze" if expected=="10" else "remind",expected)


@pytest.mark.parametrize("text",["31 April 6 pm","30 February 2032 6 pm","10 tarikh 7:99 pm",
                                  "10 January 2020 6 pm","10 tarikh 13 pm","0 tareekh 7 pm"])
def test_invalid(text):
    assert daily.parse(text+" tea yaad dilana",NOW)[0]=="hint"


def test_answers():
    req=daily.parse("10 tareekh ko yaad dilana",NOW)
    assert req[0]=="ask_time"
    req=sm.answer(*req,"6 baje",NOW)
    assert req[0]=="ask_period"
    req=sm.answer(*req,"shaam",NOW)
    assert req[0]=="ask_message"
    assert sm.answer(*req,"message Call Dad",NOW)==("remind","2026-04-10 18:00 Call Dad")


@pytest.mark.parametrize("line,next_stamp",[
 ("2026-03-31 10:00 [monthly] Pay","2026-05-31 10:00"),
 ("2024-02-29 09:00 [yearly] Pay","2028-02-29 09:00"),
 ("2025-04-04 10:00 [weekly] Pay","2026-04-03 10:00"),
 ("2025-04-04 01:00 [daily] Pay","2026-04-04 01:00")])
def test_catchup(line,next_stamp):
    settings=AppSettings(reminders=line)
    assert sm.announce(line,NOW).startswith("Missed reminder")
    assert companion.due(settings,NOW)=="Pay"
    assert settings.reminders.startswith(next_stamp)
    assert not companion.due(settings,NOW)


def test_list_and_change():
    rows="2026-04-04 18:00 [weekly] Meeting"
    assert sm.agenda(rows,NOW+timedelta(days=8))==["18:00 Meeting"]
    a,b=daily.parse("meeting 6 ki jagah 8 baje kar do",NOW)
    updated,_=sm.edit(rows,a,b,NOW)
    assert updated=="2026-04-04 20:00 [weekly] Meeting"
    a,b=daily.parse("meeting wala reminder cancel kar do",NOW)
    assert sm.edit(updated,a,b,NOW)[0]==""
    many=rows+"\n"+updated
    assert sm.edit(many,a,b,NOW)[0]==many
    assert daily.parse("meeting wala reminder cancel mat karo",NOW) is None


def test_flow(tmp_path,monkeypatch):
    from src import main
    monkeypatch.setattr(main,"load_settings",lambda:load_settings(tmp_path))
    from src.config import save_settings
    monkeypatch.setattr(main,"save_settings",lambda s:save_settings(s,tmp_path))
    app=main.QApplication.instance() or main.QApplication([])
    pet=main.DesktopPetApp(app)
    pet._reminder_speaker=Mock()
    pet._alert=Mock()
    try:
        pet._on_chat_send("10 tareekh ko Meeting yaad dilana",False)
        pet._on_chat_send("6 am",False)
        assert load_settings(tmp_path).reminders.endswith("06:00 Meeting")
        pet._reminder_speaker.speak.assert_called()
        pet._on_chat_send("meeting wala reminder cancel kar do",False)
        assert not load_settings(tmp_path).reminders
        pet._settings.reminders="2020-01-01 01:00 [daily] Dawa"
        pet._settings.dnd=True
        pet._check_reminders()
        pet._alert.assert_not_called()
        pet._settings.dnd=False
        pet._check_reminders()
        pet._check_reminders()
        pet._alert.assert_called_once_with("Dawa")
        pet._reminder_speaker.speak.assert_called_with("Missed reminder. Dawa.")
        assert "[daily] Dawa" in load_settings(tmp_path).reminders
        pet._on_chat_send("15 minute baad dobara yaad dilana",False)
        assert len(load_settings(tmp_path).reminders.splitlines())==2
    finally:
        pet._coach_timer.stop()
        pet._reminder_timer.stop()
        pet._pet.close()
        app.processEvents()


def test_message_after_command():
    assert daily.parse("aaj raat 10 baje yaad dilana ki Dawa leni hai", NOW)==("remind","2026-04-03 22:00 Dawa leni hai")
    assert daily.parse("10 tareekh ko 6 am me yaad dilana ki Call karna hai", NOW)==("remind","2026-04-10 06:00 Call karna hai")
    assert daily.parse("chai yaad dilana", NOW)[0]=="ask_time"


def test_offline_voice_plain_text_and_stop(monkeypatch):
    import sys
    voice=Mock()
    speaker=sm.Speaker()
    speaker.voice=voice
    monkeypatch.setattr(sys,"platform","win32")
    assert speaker.speak("Reminder. <test>.")
    voice.Speak.assert_called_once_with("Reminder. <test>.",17)
    speaker.stop()
    voice.Speak.assert_called_with("",19)
