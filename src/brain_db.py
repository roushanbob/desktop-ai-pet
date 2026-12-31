"""Local SQLite brain storage (WAL + FTS5) for conversations, user profile, memories, and reminders."""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from src.config import get_settings_path
from src.memory import SECRET, normalize as normalize_legacy_notes

logger = logging.getLogger(__name__)

DB_FILENAME = "brain.db"
DAMAGED_FILENAME = "brain.damaged.db"
VALID_REMINDER_STATUSES = (
    "pending",
    "speaking",
    "delivered",
    "missed_offline",
    "delivered_late",
    "cancelled",
)
VALID_RECURRENCES = ("none", "daily", "weekly", "weekdays")


@dataclass(frozen=True)
class ConversationRow:
    id: int
    role: str
    text: str
    source: str
    language: str
    created_at: float


@dataclass(frozen=True)
class MemoryRow:
    id: int
    category: str
    content: str
    importance: int
    created_at: float
    updated_at: float
    last_accessed_at: float
    access_count: int


@dataclass(frozen=True)
class ReminderRow:
    id: int
    title: str
    message: str
    due_at_utc: float
    due_at_local: str
    timezone: str
    recurrence: str
    language: str
    status: str
    created_at: float
    delivered_at: Optional[float]
    retry_count: int


def get_brain_db_path(custom_dir: Optional[Path] = None) -> Path:
    """Return the persistent SQLite brain.db path alongside settings.json."""
    return get_settings_path(custom_dir).parent / DB_FILENAME


class BrainDB:
    """Thread-safe local SQLite storage with WAL mode and FTS5 memory search."""

    def __init__(self, db_path: Optional[Path] = None, custom_dir: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path is not None else get_brain_db_path(custom_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._fts_enabled = False
        self.recovered = False  # True when a damaged file was set aside
        self._open()

    def _open(self) -> None:
        try:
            self._connect()
        except sqlite3.DatabaseError as exc:
            # Subclasses mean locked, read-only or misuse. Only the base class
            # means the file itself is unreadable.
            if type(exc) is not sqlite3.DatabaseError:
                raise
            self._conn.close()  # Windows cannot rename an open file.
            logger.error("Local database is damaged, starting a new one: %s", exc)
            os.replace(self.db_path, self.db_path.with_name(DAMAGED_FILENAME))
            for suffix in ("-wal", "-shm"):
                Path(str(self.db_path) + suffix).unlink(missing_ok=True)
            self.recovered = True
            self._connect()

    def _connect(self) -> None:
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.execute("PRAGMA busy_timeout=5000;")
            cur.execute("PRAGMA cache_size=-8192;")
            cur.execute("PRAGMA temp_store=MEMORY;")
            cur.execute("PRAGMA mmap_size=16777216;")
            cur.execute("PRAGMA secure_delete=ON;")
            existed = cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='memories'"
            ).fetchone()

            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'text',
                    language TEXT NOT NULL DEFAULT 'hinglish',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_created
                    ON conversations(created_at DESC);

                CREATE TABLE IF NOT EXISTS user_profile (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    source TEXT NOT NULL DEFAULT 'auto',
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL DEFAULT 'general',
                    content TEXT NOT NULL,
                    importance INTEGER NOT NULL DEFAULT 3,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    last_accessed_at REAL NOT NULL,
                    access_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_memories_category_importance
                    ON memories(category, importance DESC, updated_at DESC);

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    due_at_utc REAL NOT NULL,
                    due_at_local TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    recurrence TEXT NOT NULL DEFAULT 'none',
                    language TEXT NOT NULL DEFAULT 'hinglish',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at REAL NOT NULL,
                    delivered_at REAL,
                    retry_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_reminders_status_due
                    ON reminders(status, due_at_utc ASC);
                """
            )

            try:
                cur.executescript(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                        content,
                        category,
                        content='memories',
                        content_rowid='id'
                    );

                    CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
                        INSERT INTO memories_fts(rowid, content, category)
                        VALUES (new.id, new.content, new.category);
                    END;

                    CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
                        INSERT INTO memories_fts(memories_fts, rowid, content, category)
                        VALUES ('delete', old.id, old.content, old.category);
                    END;

                    CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
                        INSERT INTO memories_fts(memories_fts, rowid, content, category)
                        VALUES ('delete', old.id, old.content, old.category);
                        INSERT INTO memories_fts(rowid, content, category)
                        VALUES (new.id, new.content, new.category);
                    END;
                    """
                )
                self._fts_enabled = True
            except sqlite3.OperationalError:
                self._fts_enabled = False

            cur.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            if existed:
                # Every earlier version already imported the old notes at startup.
                cur.execute("INSERT OR IGNORE INTO meta VALUES ('legacy_notes', 'imported')")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @property
    def fts_enabled(self) -> bool:
        return self._fts_enabled

    # ------------------------------------------------------------------
    # Conversations
    # ------------------------------------------------------------------

    def add_conversation(
        self,
        role: str,
        text: str,
        source: str = "text",
        language: str = "hinglish",
        created_at: Optional[float] = None,
    ) -> int:
        clean = " ".join((text or "").split())
        if not clean:
            raise ValueError("Conversation text cannot be empty.")
        ts = time.time() if created_at is None else float(created_at)
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO conversations (role, text, source, language, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (role, clean[:4000], source, language, ts),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_recent_conversations(self, limit: int = 12) -> List[ConversationRow]:
        limit = max(1, min(200, int(limit)))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, role, text, source, language, created_at
                FROM conversations
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        rows.reverse()
        return [ConversationRow(**dict(r)) for r in rows]

    def clear_conversations(self) -> int:
        """Erase the saved chat, including the copy in the write-ahead log."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM conversations")
            self._conn.commit()
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            return cur.rowcount

    def prune_conversations(self, keep_last: int = 500) -> int:
        keep_last = max(10, int(keep_last))
        with self._lock:
            cur = self._conn.execute(
                """
                DELETE FROM conversations
                WHERE id NOT IN (
                    SELECT id FROM conversations
                    ORDER BY created_at DESC, id DESC
                    LIMIT ?
                )
                """,
                (keep_last,),
            )
            self._conn.commit()
            return cur.rowcount

    # ------------------------------------------------------------------
    # User Profile
    # ------------------------------------------------------------------

    def set_profile_fact(
        self,
        key: str,
        value: str,
        confidence: float = 1.0,
        source: str = "auto",
        updated_at: Optional[float] = None,
    ) -> None:
        clean_key = " ".join((key or "").strip().lower().split())[:64]
        clean_val = " ".join((value or "").split())[:240]
        if not clean_key or not clean_val:
            raise ValueError("Profile key and value cannot be empty.")
        if SECRET.search(clean_key) or SECRET.search(clean_val):
            raise ValueError("Refusing to store sensitive credentials in profile.")
        ts = time.time() if updated_at is None else float(updated_at)
        conf = max(0.0, min(1.0, float(confidence)))
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO user_profile (key, value, confidence, source, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    confidence = excluded.confidence,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                (clean_key, clean_val, conf, source, ts),
            )
            self._conn.commit()

    def get_profile_fact(self, key: str) -> Optional[str]:
        clean_key = " ".join((key or "").strip().lower().split())
        if not clean_key:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM user_profile WHERE key = ?",
                (clean_key,),
            ).fetchone()
        return str(row["value"]) if row else None

    def get_profile(self) -> Dict[str, str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value FROM user_profile ORDER BY updated_at DESC"
            ).fetchall()
        return {str(r["key"]): str(r["value"]) for r in rows}

    def delete_profile_fact(self, key: str) -> bool:
        clean_key = " ".join((key or "").strip().lower().split())
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM user_profile WHERE key = ?",
                (clean_key,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Long-Term Memories (with FTS5)
    # ------------------------------------------------------------------

    def add_memory(
        self,
        content: str,
        category: str = "general",
        importance: int = 3,
        now: Optional[float] = None,
    ) -> int:
        clean = " ".join((content or "").split())[:300]
        if not clean:
            raise ValueError("Memory content cannot be empty.")
        if SECRET.search(clean):
            raise ValueError("Refusing to store credentials or secrets in memory.")
        cat = " ".join((category or "general").strip().lower().split())[:40] or "general"
        imp = max(1, min(5, int(importance)))
        ts = time.time() if now is None else float(now)

        with self._lock:
            existing = self._conn.execute(
                "SELECT id, importance FROM memories WHERE lower(content) = lower(?) LIMIT 1",
                (clean,),
            ).fetchone()
            if existing:
                mem_id = int(existing["id"])
                new_imp = max(int(existing["importance"]), imp)
                self._conn.execute(
                    """
                    UPDATE memories
                    SET category = ?, importance = ?, updated_at = ?, last_accessed_at = ?
                    WHERE id = ?
                    """,
                    (cat, new_imp, ts, ts, mem_id),
                )
                self._conn.commit()
                return mem_id

            cur = self._conn.execute(
                """
                INSERT INTO memories (category, content, importance, created_at, updated_at, last_accessed_at, access_count)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (cat, clean, imp, ts, ts, ts),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def search_memories(self, query: str, limit: int = 5) -> List[MemoryRow]:
        limit = max(1, min(50, int(limit)))
        tokens = [t for t in re.findall(r"[A-Za-z0-9\u0900-\u097F]+", query or "") if len(t) >= 2]
        if not tokens:
            return self.list_memories(limit=limit)

        with self._lock:
            rows = []
            if self._fts_enabled:
                fts_expr = " OR ".join(f'"{t}"*' for t in tokens[:8])
                try:
                    rows = self._conn.execute(
                        """
                        SELECT m.id, m.category, m.content, m.importance,
                               m.created_at, m.updated_at, m.last_accessed_at, m.access_count
                        FROM memories_fts f
                        JOIN memories m ON m.id = f.rowid
                        WHERE memories_fts MATCH ?
                        ORDER BY bm25(memories_fts), m.importance DESC, m.updated_at DESC
                        LIMIT ?
                        """,
                        (fts_expr, limit),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []

            if not rows:
                like_clauses = " OR ".join("lower(content) LIKE ?" for _ in tokens[:6])
                params = [f"%{t.lower()}%" for t in tokens[:6]] + [limit]
                rows = self._conn.execute(
                    f"""
                    SELECT id, category, content, importance,
                           created_at, updated_at, last_accessed_at, access_count
                    FROM memories
                    WHERE {like_clauses}
                    ORDER BY importance DESC, updated_at DESC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()

            now = time.time()
            for r in rows:
                self._conn.execute(
                    "UPDATE memories SET last_accessed_at = ?, access_count = access_count + 1 WHERE id = ?",
                    (now, r["id"]),
                )
            if rows:
                self._conn.commit()

        return [MemoryRow(**dict(r)) for r in rows]

    def list_memories(self, limit: int = 50, category: Optional[str] = None) -> List[MemoryRow]:
        limit = max(1, min(500, int(limit)))
        with self._lock:
            if category:
                rows = self._conn.execute(
                    """
                    SELECT id, category, content, importance,
                           created_at, updated_at, last_accessed_at, access_count
                    FROM memories
                    WHERE category = ?
                    ORDER BY importance DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (category.strip().lower(), limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, category, content, importance,
                           created_at, updated_at, last_accessed_at, access_count
                    FROM memories
                    ORDER BY importance DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [MemoryRow(**dict(r)) for r in rows]

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (int(memory_id),))
            self._conn.commit()
            return cur.rowcount > 0

    def import_legacy_notes_once(self, raw_notes: str) -> int:
        """Import old notes a single time, so edited or deleted facts stay that way."""
        with self._lock:
            if self._conn.execute("SELECT 1 FROM meta WHERE key = 'legacy_notes'").fetchone():
                return 0
            imported = self.migrate_legacy_memory_notes(raw_notes)
            self._conn.execute("INSERT OR IGNORE INTO meta VALUES ('legacy_notes', 'imported')")
            self._conn.commit()
            return imported

    def migrate_legacy_memory_notes(self, raw_notes: str) -> int:
        """Import legacy settings.memory_notes into user_profile & memories."""
        if not raw_notes or not raw_notes.strip():
            return 0
        try:
            normalized = normalize_legacy_notes(raw_notes)
        except ValueError:
            # Fall back to line-by-line safe import if legacy string exceeds 12 notes
            lines = [
                " ".join(line.split())
                for line in raw_notes.splitlines()
                if line.strip() and not SECRET.search(line)
            ]
        else:
            lines = [line for line in normalized.splitlines() if line.strip()]

        imported = 0
        for line in lines:
            label, sep, val = line.partition("=")
            if sep and label.strip() and val.strip():
                try:
                    self.set_profile_fact(label.strip(), val.strip(), confidence=1.0, source="legacy_migration")
                    imported += 1
                except ValueError:
                    continue
            else:
                try:
                    self.add_memory(line, category="legacy_note", importance=4)
                    imported += 1
                except ValueError:
                    continue
        return imported

    # ------------------------------------------------------------------
    # Reminders
    # ------------------------------------------------------------------

    def create_reminder(
        self,
        title: str,
        due_at_utc: float,
        due_at_local: str,
        timezone: str,
        message: str = "",
        recurrence: str = "none",
        language: str = "hinglish",
        created_at: Optional[float] = None,
    ) -> int:
        clean_title = " ".join((title or "").split())[:160]
        if not clean_title:
            raise ValueError("Reminder title cannot be empty.")
        clean_msg = " ".join((message or clean_title).split())[:300]
        rec = recurrence if recurrence in VALID_RECURRENCES else "none"
        ts = time.time() if created_at is None else float(created_at)
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO reminders (
                    title, message, due_at_utc, due_at_local, timezone,
                    recurrence, language, status, created_at, delivered_at, retry_count
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL, 0)
                """,
                (clean_title, clean_msg, float(due_at_utc), due_at_local, timezone, rec, language, ts),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_due_reminders(self, now_utc: Optional[float] = None) -> List[ReminderRow]:
        ts = time.time() if now_utc is None else float(now_utc)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM reminders
                WHERE status = 'pending' AND due_at_utc <= ?
                ORDER BY due_at_utc ASC, id ASC
                """,
                (ts,),
            ).fetchall()
        return [ReminderRow(**dict(r)) for r in rows]

    def get_missed_reminders(self, now_utc: Optional[float] = None) -> List[ReminderRow]:
        """Return reminders marked missed_offline (or overdue pending on startup)."""
        ts = time.time() if now_utc is None else float(now_utc)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM reminders
                WHERE status = 'missed_offline'
                   OR (status = 'pending' AND due_at_utc <= ?)
                ORDER BY due_at_utc ASC, id ASC
                """,
                (ts,),
            ).fetchall()
        return [ReminderRow(**dict(r)) for r in rows]

    def update_reminder_status(
        self,
        reminder_id: int,
        status: str,
        delivered_at: Optional[float] = None,
        increment_retry: bool = False,
    ) -> bool:
        if status not in VALID_REMINDER_STATUSES:
            raise ValueError(f"Invalid reminder status: {status}")
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE reminders
                SET status = ?,
                    delivered_at = COALESCE(?, delivered_at),
                    retry_count = retry_count + ?
                WHERE id = ?
                """,
                (status, delivered_at, 1 if increment_retry else 0, int(reminder_id)),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def recover_interrupted_reminders(self) -> int:
        """Requeue reminders left mid-speech when the app closed or crashed."""
        with self._lock:
            cur = self._conn.execute("UPDATE reminders SET status = 'pending' WHERE status = 'speaking'")
            self._conn.commit()
            return cur.rowcount

    def list_reminders(
        self,
        statuses: Optional[List[str]] = None,
        limit: int = 50,
    ) -> List[ReminderRow]:
        limit = max(1, min(200, int(limit)))
        with self._lock:
            if statuses:
                placeholders = ",".join("?" for _ in statuses)
                rows = self._conn.execute(
                    f"""
                    SELECT * FROM reminders
                    WHERE status IN ({placeholders})
                    ORDER BY due_at_utc ASC, id ASC
                    LIMIT ?
                    """,
                    (*statuses, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM reminders ORDER BY due_at_utc ASC, id ASC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [ReminderRow(**dict(r)) for r in rows]

    def cancel_reminder(self, reminder_id: int) -> bool:
        return self.update_reminder_status(reminder_id, "cancelled")
