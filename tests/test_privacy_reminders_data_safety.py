"""Screen privacy, reminder delivery, time parsing and protection of the user's saved data."""
import json
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
import types as T
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src import privacy
from src.brain_db import BrainDB
from src.clock_service import ClockService
from src.config import AppSettings, load_settings, save_settings
from src.memory_engine import MemoryEngine
from src.reminder_engine import ReminderEngine
from src.tools_registry import ToolExecutor

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
SUNDAY_3PM = datetime(2026, 12, 27, 15, 0, tzinfo=IST)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    database = BrainDB(custom_dir=tmp_path)
    yield database
    database.close()


# --- Screen privacy -------------------------------------------------------

SCREEN = (0, 0, 1000, 800)


def win(app, rect, opaque=True, title=""):
    return privacy.Window(1, app, title, rect, opaque)


@pytest.mark.parametrize("windows, blocked", [
    ([win("notepad.exe", (0, 0, 500, 800)), win("WhatsApp.exe", (500, 0, 1000, 800))], True),
    ([win("notepad.exe", SCREEN), win("WhatsApp.exe", (100, 100, 400, 400))], False),
    ([win("notepad.exe", (0, 0, 390, 800)), win("WhatsApp.exe", (100, 100, 400, 400))], True),
    ([win("overlay.exe", SCREEN, opaque=False), win("WhatsApp.exe", (100, 100, 400, 400))], True),
    ([win("WhatsApp.exe", (1000, 0, 2000, 800))], False),
    ([win("a.exe", (0, 0, 500, 800)), win("b.exe", (500, 0, 1000, 800)), win("WhatsApp.exe", SCREEN)], False),
    ([win("chrome.exe", SCREEN, title="New tab - Incognito")], True),
])
def test_blocked_app_counts_only_while_visible(windows, blocked):
    assert privacy.blocked_visible(windows, SCREEN, "whatsapp") is blocked


@pytest.fixture
def screen(monkeypatch):
    import mss
    import src.screen_overlay as overlay

    class Shot:
        size = (320, 200)
        rgb = bytes(320 * 200 * 3)

    class Screens:
        monitors = [dict(left=0, top=0, width=320, height=200)] * 2

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def grab(self, _mon):
            return Shot()

    monkeypatch.setattr(mss, "mss", Screens)
    monkeypatch.setattr(overlay, "_active_window_title", lambda: "Notes")
    return overlay


def test_highlight_and_screen_vision_refuse_a_blocked_background_window(screen, monkeypatch):
    # Both halves of this test use controlled window lists.
    monkeypatch.setattr(privacy, "windows", lambda: [])
    points = [(10, 10), (200, 10)]
    assert screen.capture_direct_screen(points, "whatsapp").full_jpeg
    assert screen.capture_live_frame("whatsapp")

    monkeypatch.setattr(screen.sys, "platform", "win32")
    monkeypatch.setattr(privacy, "windows", lambda: [
        win("notes.exe", (0, 0, 100, 200)), win("WhatsApp.exe", (100, 0, 320, 200))])
    with pytest.raises(privacy.Denied):
        screen.capture_direct_screen(points, "whatsapp")
    assert screen.capture_live_frame("whatsapp") is None


def test_screen_is_not_shared_when_windows_cannot_be_listed(screen, monkeypatch):
    def broken():
        raise OSError("window closed")
    monkeypatch.setattr(screen.sys, "platform", "win32")
    monkeypatch.setattr(privacy, "windows", broken)
    assert screen.capture_live_frame("") is None


def test_highlight_uses_the_users_rules_and_explains_a_refusal(app, screen, monkeypatch):
    from src.underline_monitor import DirectDrawOverlay, DirectUnderlineMonitor
    monkeypatch.setattr(screen, "_active_window_title", lambda: "My Diary")
    monitor, canvas = DirectUnderlineMonitor(), DirectDrawOverlay()
    monitor.configure("Shift + Drag", False, False, blocked_apps="my diary")
    canvas._blocked_apps = "my diary"
    sent, refused = [], []
    for source in (monitor, canvas):
        source.bundle_ready.connect(sent.append)
        source.refused.connect(refused.append)
        source._finalize_capture([(10, 10), (200, 10)])
    assert not sent and len(refused) == 2
    canvas.deleteLater()


def test_privacy_settings_can_be_changed(app):
    from src.main import SettingsDialog
    dialog = SettingsDialog(AppSettings())
    dialog.blocked.setPlainText("whatsapp\nmy diary")
    dialog.review_share.setChecked(True)
    dialog.redact.setChecked(False)
    saved = dialog.build_updated_settings()
    assert saved.blocked_apps == "whatsapp\nmy diary"
    assert saved.review_before_sharing and not saved.auto_redact
    dialog.deleteLater()


# --- Reminders ------------------------------------------------------------

class Speaker:
    def __init__(self, result=True):
        self.calls, self.result = 0, result

    def speak_reminder(self, reminder, is_late=False):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result, "spoken" if self.result else ""


def engine(db, speaker):
    network = T.SimpleNamespace(is_online=True, online_restored=T.SimpleNamespace(connect=lambda *_: None))
    return ReminderEngine(db, network, speaker, AppSettings())


def add(db, when, recurrence="none"):
    return db.create_reminder("Medicine", when.timestamp(), when.isoformat(timespec="seconds"),
                              "IST", recurrence=recurrence)


def test_reminder_interrupted_by_a_crash_is_delivered_after_restart(db):
    rid = add(db, datetime.now(IST) - timedelta(minutes=5))
    db.update_reminder_status(rid, "speaking")
    speaker = Speaker()
    restarted = engine(db, speaker)
    restarted.start()
    try:
        deadline = time.monotonic() + 5
        while db.list_reminders()[0].status != "delivered_late" and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        restarted.stop()
    assert speaker.calls == 1
    assert db.list_reminders()[0].status == "delivered_late"


@pytest.mark.parametrize("failure", [False, RuntimeError("no audio device")])
def test_reminder_without_voice_is_shown_and_keeps_repeating(db, failure):
    add(db, datetime.now(IST) - timedelta(seconds=1), "daily")
    speaker, shown = Speaker(failure), []
    reminders = engine(db, speaker)
    reminders.reminder_triggered.connect(lambda *args: shown.append(args))
    for _ in range(8):
        reminders.tick()
    assert speaker.calls == 5
    assert len(shown) == 1 and "Medicine" in shown[0][1]
    assert [r.status for r in db.list_reminders()] == ["delivered", "pending"]


@pytest.mark.parametrize("recurrence", ["daily", "weekly", "weekdays"])
def test_missed_repeats_are_spoken_once(db, recurrence):
    add(db, datetime.now(IST) - timedelta(days=15), recurrence)
    speaker = Speaker()
    reminders = engine(db, speaker)
    for _ in range(20):
        reminders.tick()
    upcoming = db.list_reminders()[-1]
    assert speaker.calls == 1
    assert upcoming.status == "pending" and upcoming.due_at_utc > time.time()


# --- Time parsing ---------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("friday 5 pm", "2027-01-01 17:00"),
    ("next monday 9 am", "2026-12-28 09:00"),
    ("somvaar subah 9 baje", "2026-12-28 09:00"),
    ("शुक्रवार शाम 5 बजे", "2027-01-01 17:00"),
    ("sunday 9 am", "2027-01-03 09:00"),
    ("sunday 6 pm", "2026-12-27 18:00"),
    ("sunday raat 2 baje", "2026-12-28 02:00"),
    ("5 January 9 am", "2027-01-05 09:00"),
    ("January 5 at 9 am", "2027-01-05 09:00"),
    ("25 dec 2027 6 pm", "2027-12-25 18:00"),
    ("5 जनवरी सुबह 9 बजे", "2027-01-05 09:00"),
    ("5 tarikh subah 9 baje", "2027-01-05 09:00"),
    ("0.5 hours", "2026-12-27 15:30"),
    ("1 week", "2027-01-03 15:00"),
    ("2 hafte baad", "2027-01-10 15:00"),
    ("2 din baad subah 9 baje", "2026-12-29 09:00"),
    ("in 3 days at 5 pm", "2026-12-30 17:00"),
    ("raat 2 baje", "2026-12-28 02:00"),
    ("aaj raat 12 baje", "2026-12-28 00:00"),
    ("kal raat 12 baje", "2026-12-29 00:00"),
    ("raat 9 baje", "2026-12-27 21:00"),
    ("tonight 9", "2026-12-27 21:00"),
    ("aaj 5 baje", "2026-12-27 17:00"),
    ("aaj saat baje", "2026-12-27 19:00"),
    ("today 9 am", "2026-12-27 09:00"),
])
def test_spoken_times(text, expected):
    parsed = ClockService.parse_natural_time(text, now=SUNDAY_3PM)
    assert parsed is not None
    assert parsed.dt_local.strftime("%Y-%m-%d %H:%M") == expected


@pytest.mark.parametrize("text", [
    "31 february 9 am", "5 january", "friday", "next month 9 am", "1 month 2 days",
    "agle mahine 5 tarikh 9 baje", "5/1 9 am", "january 5pm",
])
def test_unclear_times_are_refused_instead_of_guessed(text):
    assert ClockService.parse_natural_time(text, now=SUNDAY_3PM) is None


def test_past_reminder_time_is_refused_but_a_repeating_one_rolls_forward(db):
    tools = ToolExecutor(db, settings=AppSettings())
    past = (datetime.now(IST) - timedelta(days=3)).isoformat(timespec="seconds")
    refused = tools.execute("set_reminder", {"title": "Gym", "time_expression": past})
    assert not refused["ok"] and "already passed" in refused["error"]
    assert db.list_reminders() == []
    assert tools.execute("set_reminder", {"title": "Gym", "time_expression": past, "recurrence": "daily"})["ok"]
    assert time.time() < db.list_reminders()[0].due_at_utc <= time.time() + 86400


def test_retry_after_a_dropped_reply_does_not_set_the_reminder_twice(db, monkeypatch):
    from google.genai import types
    from src import compat
    from src.gemini_live import GeminiTextClient
    calls = []

    class Models:
        def generate_content_stream(self, model, contents, config):
            calls.append(len(contents))
            if len(calls) == 2:
                raise RuntimeError("503 unavailable")
            if any(part.function_response for turn in contents for part in turn.parts):
                yield T.SimpleNamespace(function_calls=None, text="Done")
            else:
                yield T.SimpleNamespace(text=None, function_calls=[types.FunctionCall(
                    name="set_reminder", args={"title": "Gym", "time_expression": "10 minute baad"})])

    class Client:
        models = Models()

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    monkeypatch.setattr(compat, "client_for", lambda *a, **k: Client())
    monkeypatch.setattr(compat, "candidates", lambda *a: ["gemini-2.5-flash"])
    settings, finished, result = AppSettings(api_key="k"), threading.Event(), []

    def finish(text):
        result.append(text)
        finished.set()
    GeminiTextClient(settings, tool_executor=ToolExecutor(db, settings=settings)).stream_reply(
        "gym yaad dilana", None, lambda _chunk: None, finish, finish)
    assert finished.wait(10)
    assert result == ["Done"] and len(calls) == 3
    assert len(db.list_reminders()) == 1


# --- Memory and saved chat ------------------------------------------------

def test_clear_erases_the_saved_chat_but_keeps_facts(tmp_path):
    from src.gemini_live import GeminiTextClient
    settings = AppSettings(memory_enabled=True)
    db = BrainDB(custom_dir=tmp_path)
    memory = MemoryEngine(db, settings)
    db.set_profile_fact("name", "Aman")
    memory.record_turn("user", "zebra crossing story", source="text", trigger_extract=False)
    GeminiTextClient(settings, memory_engine=memory).clear_history()
    assert db.get_recent_conversations(limit=10) == []
    assert db.get_profile()["name"] == "Aman"
    db.close()
    assert not any(b"zebra" in path.read_bytes() for path in tmp_path.iterdir())


def test_secrets_are_not_written_to_the_saved_chat(db):
    memory = MemoryEngine(db, AppSettings(memory_enabled=True))
    memory.record_turn("user", "my password is hunter2", source="text", trigger_extract=False)
    memory.record_turn("user", "mausam kaisa hai", source="text", trigger_extract=False)
    assert [turn.text for turn in db.get_recent_conversations(limit=10)] == ["mausam kaisa hai"]


def test_memory_off_saves_nothing(db):
    off = AppSettings(memory_enabled=False, auto_memory_enabled=False)
    tools = ToolExecutor(db, memory_engine=MemoryEngine(db, off), settings=off)
    result = tools.execute("save_user_fact", {"key": "name", "value": "Aman", "fact": "Name is Aman"})
    assert not result["ok"] and "turned off" in result["error"]
    assert db.get_profile() == {}


def test_old_notes_are_imported_once_and_stay_deleted(tmp_path):
    db = BrainDB(custom_dir=tmp_path)
    settings = AppSettings(memory_notes="Name = Aman")
    MemoryEngine(db, settings)
    assert db.get_profile()["name"] == "Aman" and settings.memory_notes == ""
    db.set_profile_fact("name", "Rahul")
    MemoryEngine(db, AppSettings(memory_notes="Name = Aman"))
    assert db.get_profile()["name"] == "Rahul"
    db.close()


def test_database_from_an_older_version_does_not_import_notes_again(tmp_path):
    db = BrainDB(custom_dir=tmp_path)
    db._conn.execute("DROP TABLE meta")
    db._conn.commit()
    db.close()
    db = BrainDB(custom_dir=tmp_path)
    MemoryEngine(db, AppSettings(memory_notes="Name = Aman"))
    assert db.get_profile() == {}
    db.close()


# --- Damaged files --------------------------------------------------------

def test_damaged_settings_are_restored_from_the_backup(tmp_path):
    save_settings(AppSettings(api_key="KEY", pet_name="Nova"), tmp_path)
    (tmp_path / "settings.json").write_text('{"api_key": "KE')
    restored = load_settings(tmp_path)
    assert (restored.api_key, restored.pet_name) == ("KEY", "Nova")


def test_removed_key_does_not_stay_in_the_backup_or_come_back(tmp_path):
    save_settings(AppSettings(api_key="KEY"), tmp_path)
    save_settings(AppSettings(api_key=""), tmp_path)
    assert json.loads((tmp_path / "settings.bak").read_text())["api_key"] == ""
    save_settings(AppSettings(api_key="KEY"), tmp_path)
    (tmp_path / "settings.json").unlink()
    assert load_settings(tmp_path).api_key == ""


def test_damaged_database_is_set_aside_and_replaced(tmp_path):
    (tmp_path / "brain.db").write_bytes(b"not a database" * 500)
    db = BrainDB(custom_dir=tmp_path)
    assert db.recovered
    add(db, datetime.now(IST))
    assert len(db.list_reminders()) == 1
    db.close()
    assert (tmp_path / "brain.damaged.db").read_bytes().startswith(b"not a database")


def test_locked_database_is_never_replaced(tmp_path, monkeypatch):
    BrainDB(custom_dir=tmp_path).close()

    def locked(_self):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(BrainDB, "_init_schema", locked)
    with pytest.raises(sqlite3.OperationalError):
        BrainDB(custom_dir=tmp_path)
    assert (tmp_path / "brain.db").exists() and not (tmp_path / "brain.damaged.db").exists()


# --- One running pet ------------------------------------------------------

def test_second_launch_shows_the_first_pet_and_a_crash_leaves_no_lock(app, tmp_path):
    from src.single_instance import SingleInstance
    script = textwrap.dedent("""
        import sys
        from PySide6.QtCore import QCoreApplication
        from src.single_instance import SingleInstance
        app = QCoreApplication([])
        first = SingleInstance(sys.argv[1])
        assert first.acquire(0)
        assert first.listen(lambda: print("shown", flush=True))
        print("ready", flush=True)
        app.exec()
    """)
    process = subprocess.Popen([sys.executable, "-c", script, str(tmp_path)],
                               cwd=ROOT, stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == "ready"
        second = SingleInstance(tmp_path)
        assert not second.acquire(100)
        assert second.notify()
        assert process.stdout.readline().strip() == "shown"
    finally:
        process.kill()
        process.wait()
        process.stdout.close()
    after_crash = SingleInstance(tmp_path)
    assert after_crash.acquire(1000)
    after_crash.release()
