from datetime import datetime
from unittest.mock import Mock

import pytest
from src import daily, companion, pc_control
from src.config import AppSettings

NOW = datetime(2026, 12, 31, 18, 30)


@pytest.mark.parametrize("text,expected", [
    ("कल सुबह आठ बजे पानी याद दिलाना।", "2027-01-01 08:00 पानी"),
    ("10 min baad pani pine ko bolna", "2026-12-31 18:40 pani pine"),
    ("remind me in 2 hours to Call Mom", "2026-12-31 20:30 Call Mom"),
    ("roz shaam 7 baje Walk yaad dilana", "2026-12-31 19:00 [daily] Walk"),
    ("har din subah 9 baje medicine yaad dilana", "2027-01-01 09:00 [daily] medicine"),
])
def test_dates(text, expected):
    assert daily.parse(text, NOW) == ("remind", expected)


def test_recurrence():
    s = AppSettings(reminders="2026-11-01 15:00 [daily] Walk")
    assert companion.due(s, NOW) == "Walk"
    assert s.reminders == "2027-01-01 15:00 [daily] Walk"
    assert not companion.due(s, NOW)


@pytest.mark.parametrize("text", ["Chrome mat kholo", "Chrome kaise kholte hain", "timer cancel mat karo"])
def test_no_action(text):
    assert not daily.parse(text)
    assert not pc_control.parse_pc_commands(text)


@pytest.mark.parametrize("text", ["Crom khol do", "bhai chrome chala de", "Chrome open kr"])
def test_chrome(text):
    assert pc_control.parse_pc_commands(text)[0].target == "chrome"


def test_timer():
    assert daily.parse("paanch minute ka timer lagao") == ("starttimer","300")
    assert pc_control._start_quick_timer("300")[0]
    try:
        assert "paused" in pc_control.control_timer("pause")
        assert "paused" in pc_control.control_timer("status")
        assert "running" in pc_control.control_timer("resume")
    finally:
        assert "cancelled" in pc_control.control_timer("cancel")


def test_wrong_time():
    for t in ["aaj 14:00 tea yaad dilana", "kal 25:80 call yaad dilana", "0 min baad walk yaad dilana"]:
        assert daily.parse(t, NOW)[0] == "hint"
    assert daily.parse("kal 8 baje chai yaad dilana", NOW)[0] == "period"


def test_offline_voice(monkeypatch):
    pytest.importorskip("PySide6")
    from src import local_stt, voice_fallback
    fb = voice_fallback.FallbackVoiceManager(AppSettings(pc_control_enabled=False))
    signal = Mock()
    fb.daily_requested.connect(signal)
    monkeypatch.setattr(local_stt, "is_available", lambda: True)
    monkeypatch.setattr(local_stt, "transcribe_pcm16", lambda *_: "Note kar le milk lana")
    assert fb._try_offline_pc_command(b"test")[1] == ""
    signal.assert_called_once_with("Note kar le milk lana", ("note","milk lana"))
