"""Phase 1 foundation tests: BrainDB (SQLite + FTS5), ClockService, and LanguageEngine."""

from datetime import datetime, timedelta, timezone

import pytest

from src.brain_db import BrainDB
from src.clock_service import ClockService
from src.language_engine import (
    LANG_ENGLISH,
    LANG_HINDI,
    LANG_HINGLISH,
    LanguageTracker,
    detect_explicit_language_request,
    detect_language,
    edge_tts_voice,
)

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


class TestBrainDB:
    def test_conversations_profile_memories_and_fts(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            # Conversations
            db.add_conversation("user", "Mera naam Roushan hai", source="live", language="hinglish", created_at=100.0)
            db.add_conversation("model", "Namaste Roushan!", source="live", language="hinglish", created_at=101.0)
            recent = db.get_recent_conversations(limit=5)
            assert len(recent) == 2
            assert recent[0].role == "user"
            assert recent[1].text == "Namaste Roushan!"

            # User profile + secret guard
            db.set_profile_fact("Name", "Roushan", confidence=1.0, source="explicit")
            assert db.get_profile_fact("name") == "Roushan"
            assert db.get_profile()["name"] == "Roushan"
            with pytest.raises(ValueError):
                db.set_profile_fact("api_key", "AIzaSyDummySecretKey1234567890123")

            # Memories + deduplication + FTS5 search
            m1 = db.add_memory("User Python aur PySide6 desktop apps banata hai", category="skills", importance=4)
            m1_dup = db.add_memory("user python aur pyside6 desktop apps banata hai", category="skills", importance=5)
            assert m1 == m1_dup
            db.add_memory("User ko subah 7 baje gym jana pasand hai", category="routine", importance=3)

            hits = db.search_memories("PySide6 desktop", limit=3)
            assert len(hits) >= 1
            assert hits[0].id == m1
            assert hits[0].importance == 5

            with pytest.raises(ValueError):
                db.add_memory("Mera password hai secret123")

            assert db.delete_memory(m1) is True
        finally:
            db.close()

    def test_legacy_memory_migration_and_reminders(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            count = db.migrate_legacy_memory_notes("Name = Aman\nPrefers short Hinglish answers\n")
            assert count == 2
            assert db.get_profile_fact("name") == "Aman"
            assert any("short Hinglish" in m.content for m in db.list_memories())

            # Reminders lifecycle
            r1 = db.create_reminder(
                title="Gym jaana hai",
                due_at_utc=1000.0,
                due_at_local="2026-12-25T08:00:00+05:30",
                timezone="IST (UTC+05:30)",
                language="hinglish",
                created_at=900.0,
            )
            r2 = db.create_reminder(
                title="Future meeting",
                due_at_utc=2000.0,
                due_at_local="2026-12-25T10:00:00+05:30",
                timezone="IST (UTC+05:30)",
                language="english",
                created_at=900.0,
            )

            due = db.get_due_reminders(now_utc=1500.0)
            assert [r.id for r in due] == [r1]

            # Mark offline miss, then fetch missed upon reconnect
            db.update_reminder_status(r1, "missed_offline")
            missed = db.get_missed_reminders(now_utc=1600.0)
            assert [r.id for r in missed] == [r1]

            db.update_reminder_status(r1, "delivered_late", delivered_at=1605.0)
            assert db.get_missed_reminders(now_utc=1610.0) == []
            assert db.cancel_reminder(r2) is True
        finally:
            db.close()


class TestClockService:
    def test_relative_and_hinglish_clock_parsing(self):
        base = datetime(2026, 12, 24, 14, 0, 0, tzinfo=IST)  # 2:00 PM IST

        # Relative durations
        p1 = ClockService.parse_natural_time("10 minute baad", now=base)
        assert p1 is not None and p1.dt_local == datetime(2026, 12, 24, 14, 10, 0, tzinfo=IST)

        p2 = ClockService.parse_natural_time("aadha ghanta baad", now=base)
        assert p2 is not None and p2.dt_local == datetime(2026, 12, 24, 14, 30, 0, tzinfo=IST)

        p3 = ClockService.parse_natural_time("in 2 hours 15 minutes", now=base)
        assert p3 is not None and p3.dt_local == datetime(2026, 12, 24, 16, 15, 0, tzinfo=IST)

        # Hinglish clock phrases
        p4 = ClockService.parse_natural_time("kal subah 9 baje", now=base)
        assert p4 is not None and p4.dt_local == datetime(2026, 12, 25, 9, 0, 0, tzinfo=IST)

        p5 = ClockService.parse_natural_time("shaam ko saade 5 baje", now=base)
        assert p5 is not None and p5.dt_local == datetime(2026, 12, 24, 17, 30, 0, tzinfo=IST)

        p6 = ClockService.parse_natural_time("kal subah paune 7 baje", now=base)
        assert p6 is not None and p6.dt_local == datetime(2026, 12, 25, 6, 45, 0, tzinfo=IST)

        p7 = ClockService.parse_natural_time("tomorrow at 8:30 pm", now=base)
        assert p7 is not None and p7.dt_local == datetime(2026, 12, 25, 20, 30, 0, tzinfo=IST)

        # ISO-8601
        p8 = ClockService.parse_natural_time("2026-12-26T07:15:00+05:30", now=base)
        assert p8 is not None and p8.dt_local == datetime(2026, 12, 26, 7, 15, 0, tzinfo=IST)

    def test_prompt_context_and_speech_formatting(self):
        dt = datetime(2026, 12, 25, 8, 30, 0, tzinfo=IST)
        ctx = ClockService.format_prompt_context(dt)
        assert "Friday, 25 December 2026" in ctx
        assert "8:30 AM" in ctx
        assert "UTC+05:30" in ctx

        assert ClockService.format_time_for_speech(dt, "english") == "8:30 AM"
        assert ClockService.format_time_for_speech(dt, "hinglish") == "subah 8:30 baje"
        assert ClockService.format_time_for_speech(dt, "hindi") == "सुबह 8:30 बजे"


class TestLanguageEngine:
    def test_detection_accuracy(self):
        assert detect_language("मुझे कल सुबह 8 बजे याद दिलाना") == LANG_HINDI
        assert detect_language("Kal subah 9 baje mujhe gym ka yaad dila dena") == LANG_HINGLISH
        assert detect_language("Remind me to call mom tomorrow at 9 AM") == LANG_ENGLISH
        assert detect_language("Please explain how SQLite WAL mode works") == LANG_ENGLISH
        assert detect_language("bhai python me ye error kyu aa rha hai") == LANG_HINGLISH

    def test_explicit_switch_and_persistence(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            assert detect_explicit_language_request("Please speak in English from now on") == LANG_ENGLISH
            assert detect_explicit_language_request("Hindi me baat karo") == LANG_HINDI

            tracker = LanguageTracker(db)
            assert tracker.observe("Remind me to drink water") == LANG_ENGLISH
            assert tracker.observe("What time is it right now?") == LANG_ENGLISH
            assert tracker.preferred_language == LANG_ENGLISH
            assert db.get_profile_fact("preferred_language") == LANG_ENGLISH

            # Restart simulation: new tracker loads saved preference from BrainDB
            restarted = LanguageTracker(db)
            assert restarted.preferred_language == LANG_ENGLISH
            assert restarted.effective_language("Auto") == LANG_ENGLISH
            assert edge_tts_voice(LANG_ENGLISH) == "en-IN-NeerjaNeural"
            assert edge_tts_voice(LANG_HINGLISH) == "hi-IN-SwaraNeural"
            assert edge_tts_voice(LANG_HINDI) == "hi-IN-SwaraNeural"

            # Live mirroring overrides for a single Hindi turn without losing explicit switch ability
            assert restarted.observe("Hindi me baat karo") == LANG_HINDI
            assert restarted.preferred_language == LANG_HINDI
            assert db.get_profile_fact("preferred_language") == LANG_HINDI
        finally:
            db.close()
