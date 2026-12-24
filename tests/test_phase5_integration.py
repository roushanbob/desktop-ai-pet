"""Phase 5 end-to-end integration tests: full restart persistence, cleanup, and main.py wiring verification."""

import ast
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src import cleanup
from src.brain_db import BrainDB
from src.config import AppSettings
from src.memory_engine import MemoryEngine
from src.network_monitor import NetworkMonitor
from src.proactive_speaker import build_spoken_fallback_text
from src.reminder_engine import ReminderEngine
from src.tools_registry import ToolExecutor

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


class RecordingSpeaker:
    def __init__(self):
        self.spoken = []

    def update_settings(self, settings):
        pass

    def speak_reminder(self, reminder, is_late: bool = False):
        txt = build_spoken_fallback_text(reminder, is_late=is_late)
        self.spoken.append((reminder.id, reminder.language, is_late, txt))
        return True, txt


def test_end_to_end_memory_language_and_offline_reminder_across_restart(tmp_path):
    # Session 1: User talks in Hinglish, introduces self, sets a reminder, then goes offline
    db1 = BrainDB(custom_dir=tmp_path)
    settings = AppSettings(memory_enabled=True, auto_memory_enabled=True, language="Auto")
    mem1 = MemoryEngine(db1, settings)
    tools1 = ToolExecutor(db1, memory_engine=mem1)

    mem1.record_turn("user", "Mera naam Roushan hai aur main Python developer hoon", trigger_extract=False)
    mem1.record_turn("user", "Kal subah 8 baje gym ka yaad dila dena", trigger_extract=False)

    now = datetime(2026, 12, 24, 22, 0, 0, tzinfo=IST)
    res = tools1.execute("set_reminder", {"title": "Gym jaana hai", "time_expression": "kal subah 8 baje"}, now=now)
    assert res["ok"] is True
    assert res["language"] == "hinglish"

    # Due time passes while OFFLINE -> must remain silent
    net1 = NetworkMonitor(poll_interval_seconds=60.0, probe_fn=lambda: False, initial_online=False)
    spk1 = RecordingSpeaker()
    eng1 = ReminderEngine(db1, net1, spk1, settings, reconnect_delay_seconds=0.0)
    due_utc = datetime(2026, 12, 25, 8, 5, 0, tzinfo=IST).astimezone(timezone.utc).timestamp()
    assert eng1.tick(now_utc=due_utc) == 0
    assert spk1.spoken == []
    db1.close()

    # Session 2 (App Restart): Comes back ONLINE -> remembers Roushan, remembers Hinglish, apologizes & reminds!
    db2 = BrainDB(custom_dir=tmp_path)
    try:
        mem2 = MemoryEngine(db2, settings)
        assert db2.get_profile_fact("name") == "Roushan"
        assert mem2.effective_language() == "hinglish"

        net2 = NetworkMonitor(poll_interval_seconds=60.0, probe_fn=lambda: True, initial_online=False)
        spk2 = RecordingSpeaker()
        eng2 = ReminderEngine(db2, net2, spk2, settings, reconnect_delay_seconds=0.0)
        net2.poll_once()

        deadline = time.monotonic() + 2.0
        while not spk2.spoken and time.monotonic() < deadline:
            time.sleep(0.02)

        assert len(spk2.spoken) == 1
        rid, lang, is_late, spoken_text = spk2.spoken[0]
        assert rid == res["reminder_id"]
        assert lang == "hinglish"
        assert is_late is True
        assert "available nahi tha" in spoken_text
        assert "Gym jaana hai" in spoken_text
    finally:
        db2.close()


def test_cleanup_removes_brain_db_files(tmp_path):
    app_dir = tmp_path / cleanup.APP
    app_dir.mkdir()
    for fname in ("settings.json", "brain.db", "brain.db-wal", "brain.db-shm"):
        (app_dir / fname).write_text("x", encoding="utf-8")
    cleanup.clean_profile(str(tmp_path))
    assert not app_dir.exists()


def test_main_py_syntax_and_phase5_wiring():
    main_src = Path("src/main.py").read_text(encoding="utf-8")
    ast.parse(main_src)
    for token in (
        "BrainDB",
        "MemoryEngine",
        "ToolExecutor",
        "NetworkMonitor",
        "ProactiveSpeaker",
        "ReminderEngine",
        "Memory & Profile",
        "Reminders",
        "--remove-local-data",
    ):
        assert token in main_src, f"Missing expected Phase 5 wiring token: {token}"


def test_audit_bugfix_regressions(tmp_path):
    from src.language_engine import detect_language, LANG_HINDI, LANG_HINGLISH, LANG_ENGLISH

    # Bug #1 regression: neutral short replies preserve current language instead of flipping to English
    assert detect_language("ok", default=LANG_HINGLISH) == LANG_HINGLISH
    assert detect_language("hmm thanks", default=LANG_HINDI) == LANG_HINDI
    assert detect_language("ok", default=LANG_ENGLISH) == LANG_ENGLISH

    # Bug #2 regression: Devanagari FTS5 search matches only the Hindi memory (not fallback to all)
    db = BrainDB(custom_dir=tmp_path)
    try:
        db.add_memory("User writes Python code", category="skills", importance=4)
        hindi_id = db.add_memory("मुझे सुबह चाय पसंद है", category="preference", importance=4)
        hits = db.search_memories("चाय", limit=5)
        assert [h.id for h in hits] == [hindi_id]
    finally:
        db.close()

    # Bug #3 regression: default AppSettings.language is Auto so adaptive mirroring works out of the box
    assert AppSettings().language == "Auto"
