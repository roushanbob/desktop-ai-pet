"""Proactive online-aware reminder scheduler with offline suppression and late-apology delivery."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:  # Allows running pure-Python tests without Qt installed
    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            self._callbacks = []

        def connect(self, cb):
            self._callbacks.append(cb)

        def emit(self, *args, **kwargs):
            for cb in list(self._callbacks):
                cb(*args, **kwargs)


from src.brain_db import BrainDB, ReminderRow
from src.config import AppSettings
from src.network_monitor import NetworkMonitor
from src.proactive_speaker import ProactiveSpeaker

logger = logging.getLogger(__name__)

LATE_GRACE_SECONDS = 90.0
MAX_RETRIES = 5


def compute_next_recurrence(reminder: ReminderRow) -> Optional[datetime]:
    """Compute the next local datetime for daily, weekly, or weekdays recurring reminders."""
    rec = (reminder.recurrence or "none").lower()
    if rec == "none":
        return None
    try:
        dt = datetime.fromisoformat(reminder.due_at_local)
    except ValueError:
        return None

    if rec == "daily":
        return dt + timedelta(days=1)
    if rec == "weekly":
        return dt + timedelta(days=7)
    if rec == "weekdays":
        nxt = dt + timedelta(days=1)
        while nxt.weekday() >= 5:  # Skip Saturday (5) and Sunday (6)
            nxt += timedelta(days=1)
        return nxt
    return None


class ReminderEngine(QObject):
    """
    Polls BrainDB for due reminders:
    - ONLINE -> speaks immediately via ProactiveSpeaker (mic OFF).
    - OFFLINE -> stays silent and marks reminder as 'missed_offline'.
    - ONLINE RESTORED -> delivers missed_offline reminders with a polite language-matched apology.
    """

    reminder_triggered = Signal(int, str, bool)  # (reminder_id, spoken_text, is_late)
    reminders_updated = Signal()

    def __init__(
        self,
        db: BrainDB,
        network: NetworkMonitor,
        speaker: ProactiveSpeaker,
        settings: AppSettings,
        poll_interval_seconds: float = 5.0,
        reconnect_delay_seconds: float = 2.5,
        parent=None,
    ):
        super().__init__(parent)
        self.db = db
        self.network = network
        self.speaker = speaker
        self._settings = settings
        self._poll_interval = max(1.0, float(poll_interval_seconds))
        self._reconnect_delay = max(0.0, float(reconnect_delay_seconds))
        self._tick_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self.network.online_restored.connect(self._on_online_restored)

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self.speaker.update_settings(settings)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="ReminderEngine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception as exc:
                logger.warning("ReminderEngine tick error: %s", exc)
            self._stop_event.wait(self._poll_interval)

    def _on_online_restored(self) -> None:
        """Deliver missed_offline reminders shortly after internet stabilizes."""
        def _delayed_flush():
            if self._reconnect_delay > 0 and self._stop_event.wait(self._reconnect_delay):
                return
            try:
                self.tick()
            except Exception as exc:
                logger.warning("Reconnect reminder flush error: %s", exc)

        threading.Thread(target=_delayed_flush, name="ReminderReconnectFlush", daemon=True).start()

    def tick(self, now_utc: Optional[float] = None) -> int:
        """Evaluate due/missed reminders once. Returns number of reminders spoken."""
        if self._settings.dnd:
            return 0

        ts = time.time() if now_utc is None else float(now_utc)
        delivered_count = 0

        with self._tick_lock:
            if not self.network.is_online:
                # OFFLINE: stay completely silent; mark due pending reminders as missed_offline
                due_offline = self.db.get_due_reminders(now_utc=ts)
                if due_offline:
                    for rem in due_offline:
                        self.db.update_reminder_status(rem.id, "missed_offline")
                    self.reminders_updated.emit()
                return 0

            # ONLINE: deliver both missed_offline and due pending reminders
            candidates = self.db.get_missed_reminders(now_utc=ts)
            for rem in candidates:
                if rem.retry_count >= MAX_RETRIES:
                    self.db.update_reminder_status(rem.id, "cancelled")
                    continue
                if not self.network.is_online:
                    self.db.update_reminder_status(rem.id, "missed_offline")
                    break

                is_late = (rem.status == "missed_offline") or ((ts - rem.due_at_utc) > LATE_GRACE_SECONDS)
                self.db.update_reminder_status(rem.id, "speaking")
                ok, spoken_text = self.speaker.speak_reminder(rem, is_late=is_late)

                if ok:
                    final_status = "delivered_late" if is_late else "delivered"
                    self.db.update_reminder_status(rem.id, final_status, delivered_at=ts)
                    if spoken_text:
                        try:
                            self.db.add_conversation(
                                role="model",
                                text=spoken_text,
                                source="reminder",
                                language=rem.language,
                                created_at=ts,
                            )
                        except ValueError:
                            pass
                    self._schedule_next_if_recurring(rem)
                    self.reminder_triggered.emit(rem.id, spoken_text, is_late)
                    delivered_count += 1
                else:
                    fallback_status = "missed_offline" if not self.network.is_online else "pending"
                    self.db.update_reminder_status(rem.id, fallback_status, increment_retry=True)

            if candidates:
                self.reminders_updated.emit()

        return delivered_count

    def _schedule_next_if_recurring(self, reminder: ReminderRow) -> None:
        nxt_local = compute_next_recurrence(reminder)
        if nxt_local is None:
            return
        nxt_utc = nxt_local.astimezone(timezone.utc)
        self.db.create_reminder(
            title=reminder.title,
            message=reminder.message,
            due_at_utc=nxt_utc.timestamp(),
            due_at_local=nxt_local.isoformat(timespec="seconds"),
            timezone=reminder.timezone,
            recurrence=reminder.recurrence,
            language=reminder.language,
        )
