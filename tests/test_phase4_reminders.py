"""Phase 4 tests: NetworkMonitor, ProactiveSpeaker (online-only, mic-free), and ReminderEngine state machine."""

import time
from datetime import datetime, timedelta, timezone

from src.brain_db import BrainDB
from src.config import AppSettings
from src.network_monitor import NetworkMonitor
from src.proactive_speaker import (
    ProactiveSpeaker,
    build_reminder_live_prompt,
    build_spoken_fallback_text,
)
from src.reminder_engine import ReminderEngine

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


class FakeSpeaker:
    def __init__(self, succeed: bool = True):
        self.calls = []
        self.succeed = succeed

    def update_settings(self, settings):
        pass

    def speak_reminder(self, reminder, is_late: bool = False):
        text = build_spoken_fallback_text(reminder, is_late=is_late)
        self.calls.append((reminder.id, reminder.language, is_late, text))
        return (self.succeed, text if self.succeed else "")


class TestPhase4ProactiveReminders:
    def test_offline_silent_then_online_apology_in_user_language(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            online_state = [False]
            net = NetworkMonitor(poll_interval_seconds=60.0, probe_fn=lambda: online_state[0], initial_online=False)
            speaker = FakeSpeaker()
            settings = AppSettings(memory_enabled=True, dnd=False)
            engine = ReminderEngine(db, net, speaker, settings, reconnect_delay_seconds=0.0)

            triggered = []
            engine.reminder_triggered.connect(lambda rid, txt, late: triggered.append((rid, txt, late)))

            # Create 3 due reminders in Hinglish, Hindi, and English
            due_ts = 1000.0
            r_hi_en = db.create_reminder("Gym jaana hai", due_ts, "2026-12-25T08:00:00+05:30", "IST", language="hinglish")
            r_hi = db.create_reminder("दवाई लेनी है", due_ts + 1, "2026-12-25T08:00:00+05:30", "IST", language="hindi")
            r_en = db.create_reminder("Standup meeting", due_ts + 2, "2026-12-25T08:00:00+05:30", "IST", language="english")

            # Tick while OFFLINE -> MUST stay silent and mark missed_offline
            assert engine.tick(now_utc=1010.0) == 0
            assert speaker.calls == []
            statuses = {r.id: r.status for r in db.list_reminders()}
            assert statuses == {r_hi_en: "missed_offline", r_hi: "missed_offline", r_en: "missed_offline"}

            # Come back ONLINE -> poll_once triggers online_restored -> delivers all 3 with late apology
            online_state[0] = True
            net.poll_once()
            # Wait briefly for reconnect flush daemon thread
            deadline = time.monotonic() + 2.0
            while len(speaker.calls) < 3 and time.monotonic() < deadline:
                time.sleep(0.02)

            assert len(speaker.calls) == 3
            assert all(call[2] is True for call in speaker.calls)  # all is_late=True

            # Verify language-matched apology phrasing
            assert "available nahi tha" in speaker.calls[0][3]
            assert "उपलब्ध नहीं था" in speaker.calls[1][3]
            assert "wasn't available" in speaker.calls[2][3]

            final_statuses = {r.id: r.status for r in db.list_reminders()}
            assert final_statuses == {r_hi_en: "delivered_late", r_hi: "delivered_late", r_en: "delivered_late"}

            # Spoken reminders are logged in conversations
            convs = db.get_recent_conversations(limit=10)
            assert len(convs) == 3
            assert all(c.source == "reminder" for c in convs)
        finally:
            db.close()

    def test_online_on_time_and_daily_recurrence(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            net = NetworkMonitor(poll_interval_seconds=60.0, probe_fn=lambda: True, initial_online=True)
            speaker = FakeSpeaker()
            settings = AppSettings(dnd=False)
            engine = ReminderEngine(db, net, speaker, settings)

            dt = datetime(2026, 12, 25, 8, 0, 0, tzinfo=IST)
            due_ts = dt.astimezone(timezone.utc).timestamp()
            rid = db.create_reminder(
                "Morning walk",
                due_at_utc=due_ts,
                due_at_local=dt.isoformat(timespec="seconds"),
                timezone="IST (UTC+05:30)",
                recurrence="daily",
                language="hinglish",
            )

            assert engine.tick(now_utc=due_ts + 5.0) == 1
            assert len(speaker.calls) == 1
            assert speaker.calls[0][2] is False  # on-time (within 90s grace)

            all_rems = db.list_reminders()
            assert len(all_rems) == 2
            assert all_rems[0].id == rid and all_rems[0].status == "delivered"
            assert all_rems[1].status == "pending"
            assert all_rems[1].due_at_local == "2026-12-26T08:00:00+05:30"
        finally:
            db.close()

    def test_proactive_speaker_offline_block_and_active_live_injection(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            rem_id = db.create_reminder("Call Mom", 1000.0, "2026-12-25T18:00:00+05:30", "IST", language="hinglish")
            rem = db.list_reminders()[0]
            assert rem.id == rem_id

            # Offline guard: returns False immediately without speaking
            settings = AppSettings(api_key="dummy")
            offline_speaker = ProactiveSpeaker(settings, is_online_fn=lambda: False)
            ok, txt = offline_speaker.speak_reminder(rem, is_late=False)
            assert ok is False and txt == ""

            # Active Live session collision guard: injects text directly instead of opening second WebSocket
            injected = []

            class FakeActiveLive:
                def is_active(self):
                    return True

                def inject_proactive_text(self, text):
                    injected.append(text)
                    return True

            online_speaker = ProactiveSpeaker(
                settings,
                is_online_fn=lambda: True,
                live_manager=FakeActiveLive(),
                user_name_fn=lambda: "Roushan",
            )
            ok2, txt2 = online_speaker.speak_reminder(rem, is_late=True)
            assert ok2 is True
            assert len(injected) == 1
            assert "Roushan" in injected[0]
            assert "MISSED REMINDER" in injected[0]
            assert "Call Mom" in txt2

            # Prompt builder check
            en_prompt = build_reminder_live_prompt(rem, is_late=False, user_name="Roushan")
            assert "PROACTIVE REMINDER" in en_prompt
        finally:
            db.close()

    def test_dnd_suppresses_reminder_delivery(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            net = NetworkMonitor(poll_interval_seconds=60.0, probe_fn=lambda: True, initial_online=True)
            speaker = FakeSpeaker()
            settings = AppSettings(dnd=True)
            engine = ReminderEngine(db, net, speaker, settings)
            db.create_reminder("Quiet test", 1000.0, "2026-12-25T08:00:00+05:30", "IST")
            assert engine.tick(now_utc=1005.0) == 0
            assert speaker.calls == []
        finally:
            db.close()
