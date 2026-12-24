"""Shared Gemini Function Calling tool declarations and local executor for reminders, clock, and memory."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from src.brain_db import BrainDB, VALID_RECURRENCES
from src.clock_service import ClockService
from src.language_engine import LANG_HINGLISH, SUPPORTED_LANGUAGES

logger = logging.getLogger(__name__)


LIVE_TOOL_DECLARATIONS: List[Dict[str, Any]] = [
    {
        "name": "get_current_time",
        "description": (
            "Get the user's exact current local date, time, weekday, and timezone. "
            "Call this whenever the user asks for the current time/date or before computing relative reminder times."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "set_reminder",
        "description": (
            "Schedule a local proactive voice reminder that will speak aloud automatically when online. "
            "Always call this tool before confirming that a reminder is set."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {
                    "type": "STRING",
                    "description": "Short reminder title, e.g. 'Gym jaana hai' or 'Call Mom'.",
                },
                "time_expression": {
                    "type": "STRING",
                    "description": (
                        "When to remind: ISO-8601 local timestamp (e.g. '2026-12-25T09:00:00+05:30') "
                        "OR natural Hindi/Hinglish/English time like 'kal subah 9 baje', '10 minute baad', 'tomorrow at 8:30 pm'."
                    ),
                },
                "message": {
                    "type": "STRING",
                    "description": "Optional detailed reminder message to speak to the user.",
                },
                "recurrence": {
                    "type": "STRING",
                    "description": "Optional repeat schedule: 'none', 'daily', 'weekly', or 'weekdays'.",
                },
                "language": {
                    "type": "STRING",
                    "description": "Optional language for speaking the reminder: 'hindi', 'hinglish', or 'english'.",
                },
            },
            "required": ["title", "time_expression"],
        },
    },
    {
        "name": "list_reminders",
        "description": "List the user's upcoming pending (and optionally missed offline) reminders.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "include_missed": {
                    "type": "BOOLEAN",
                    "description": "If true, also include reminders missed while offline.",
                },
            },
        },
    },
    {
        "name": "cancel_reminder",
        "description": "Cancel an existing reminder by its numeric reminder_id or matching title.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "reminder_id": {
                    "type": "INTEGER",
                    "description": "Numeric ID of the reminder to cancel.",
                },
                "title_query": {
                    "type": "STRING",
                    "description": "Keyword matching the reminder title if reminder_id is not known.",
                },
            },
        },
    },
    {
        "name": "save_user_fact",
        "description": (
            "Save a durable fact or preference about the user to local memory. "
            "Never save passwords, OTPs, API keys, or sensitive financial credentials."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "key": {
                    "type": "STRING",
                    "description": "Optional profile key such as 'name', 'profession', 'preferred_language', 'city', 'explanation_style'.",
                },
                "value": {
                    "type": "STRING",
                    "description": "Value for the profile key.",
                },
                "memory_note": {
                    "type": "STRING",
                    "description": "Standalone durable memory note when no key/value pair fits.",
                },
                "category": {
                    "type": "STRING",
                    "description": "Memory category: work, project, preference, routine, goal, person, general.",
                },
                "importance": {
                    "type": "INTEGER",
                    "description": "Importance from 1 (minor) to 5 (core fact).",
                },
            },
        },
    },
    {
        "name": "control_volume",
        "description": "Control Windows system speaker volume: set exact percentage (0-100), increase (up), decrease (down), mute, unmute, or get current volume.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "One of: 'set', 'up', 'down', 'mute', 'unmute', 'get'.",
                },
                "level": {
                    "type": "INTEGER",
                    "description": "Volume percentage 0-100 (for 'set') or step size (for 'up'/'down').",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "control_brightness",
        "description": "Control Windows screen brightness: set exact percentage (0-100), increase (up), decrease (down), or get current brightness.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "One of: 'set', 'up', 'down', 'get'.",
                },
                "level": {
                    "type": "INTEGER",
                    "description": "Brightness percentage 0-100 (for 'set') or step size (for 'up'/'down').",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "control_wifi",
        "description": "Turn Windows Wi-Fi ON, OFF, or check its status.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "state": {
                    "type": "STRING",
                    "description": "One of: 'on', 'off', 'status'.",
                },
            },
            "required": ["state"],
        },
    },
    {
        "name": "control_bluetooth",
        "description": "Turn Windows Bluetooth ON, OFF, or check its status.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "state": {
                    "type": "STRING",
                    "description": "One of: 'on', 'off', 'status'.",
                },
            },
            "required": ["state"],
        },
    },
    {
        "name": "play_youtube",
        "description": "Search YouTube for any song, video, or topic spoken by the user and play the top matching video directly in the browser.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Exact song, artist, video title, or topic to play on YouTube.",
                },
            },
            "required": ["query"],
        },
    },
]


class ToolExecutor:
    """Executes Gemini Live & Flash function calls safely against BrainDB, ClockService, and MemoryEngine."""

    def __init__(self, db: BrainDB, memory_engine=None, on_reminder_changed=None, settings=None, controls_module=None):
        self.db = db
        self.memory_engine = memory_engine
        self.on_reminder_changed = on_reminder_changed
        self._settings = settings
        self._controls = controls_module

    def update_settings(self, settings) -> None:
        self._settings = settings

    def _quick_controls_guard(self) -> Optional[Dict[str, Any]]:
        if self._settings is not None:
            if getattr(self._settings, "privacy_locked", False):
                return {"ok": False, "error": "Privacy lock is active. Unlock first to use quick controls."}
            if not getattr(self._settings, "quick_controls_enabled", True):
                return {"ok": False, "error": "Quick controls are disabled in Settings."}
        return None

    def _get_controls(self):
        if self._controls is not None:
            return self._controls
        from src import quick_controls
        return quick_controls

    def live_tools_payload(self) -> List[Dict[str, Any]]:
        """Return the tools list expected by Gemini Live API live_config."""
        return [{"function_declarations": LIVE_TOOL_DECLARATIONS}]

    def build_flash_tools(self) -> List[Any]:
        """Return google.genai.types.Tool list for Gemini Flash generate_content."""
        try:
            from google.genai import types

            return [types.Tool(function_declarations=LIVE_TOOL_DECLARATIONS)]
        except Exception:
            return self.live_tools_payload()

    def _active_language(self, explicit: Optional[str] = None) -> str:
        low = (explicit or "").strip().lower()
        if low in SUPPORTED_LANGUAGES:
            return low
        if self.memory_engine is not None:
            return self.memory_engine.effective_language()
        saved = self.db.get_profile_fact("preferred_language")
        if saved in SUPPORTED_LANGUAGES:
            return saved
        return LANG_HINGLISH

    def execute(
        self,
        name: str,
        args: Optional[Dict[str, Any]] = None,
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Dispatch a tool call by name and return a JSON-serializable dict."""
        params = args if isinstance(args, dict) else {}
        try:
            res: Dict[str, Any]
            if name == "get_current_time":
                res = self._tool_get_current_time(now=now)
            elif name == "set_reminder":
                res = self._tool_set_reminder(params, now=now)
            elif name == "list_reminders":
                res = self._tool_list_reminders(params)
            elif name == "cancel_reminder":
                res = self._tool_cancel_reminder(params)
            elif name == "save_user_fact":
                res = self._tool_save_user_fact(params)
            elif name in ("control_volume", "control_brightness", "control_wifi", "control_bluetooth", "play_youtube"):
                blocked = self._quick_controls_guard()
                if blocked is not None:
                    res = blocked
                else:
                    ctrl = self._get_controls()
                    if name == "control_volume":
                        res = ctrl.control_volume(action=str(params.get("action") or "get"), level=params.get("level"))
                    elif name == "control_brightness":
                        res = ctrl.control_brightness(action=str(params.get("action") or "get"), level=params.get("level"))
                    elif name == "control_wifi":
                        res = ctrl.control_wifi(state=str(params.get("state") or "status"))
                    elif name == "control_bluetooth":
                        res = ctrl.control_bluetooth(state=str(params.get("state") or "status"))
                    else:
                        res = ctrl.play_youtube(query=str(params.get("query") or ""))
            else:
                res = {"ok": False, "error": f"Unknown tool: {name}"}
            cb = getattr(self, "on_executed", None)
            if callable(cb):
                try:
                    cb(name, res)
                except Exception:
                    pass
            return res
        except Exception as exc:
            logger.warning("Tool '%s' failed: %s", name, exc)
            return {"ok": False, "error": str(exc)}

    def _tool_get_current_time(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        cur = now if now is not None else ClockService.now_local()
        lang = self._active_language()
        return {
            "ok": True,
            "iso_local": cur.isoformat(timespec="seconds"),
            "date": cur.strftime("%A, %d %B %Y"),
            "time_12h": cur.strftime("%I:%M %p").lstrip("0"),
            "time_24h": cur.strftime("%H:%M"),
            "timezone": ClockService.timezone_label(cur),
            "spoken_time": ClockService.format_time_for_speech(cur, lang),
            "language": lang,
        }

    def _tool_set_reminder(self, params: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
        title = str(params.get("title") or "").strip()
        time_expr = str(params.get("time_expression") or "").strip()
        if not title:
            return {"ok": False, "error": "Reminder title is required."}
        if not time_expr:
            return {"ok": False, "error": "Reminder time_expression is required."}

        parsed = ClockService.parse_natural_time(time_expr, now=now)
        if parsed is None:
            return {
                "ok": False,
                "error": f"Could not understand time '{time_expr}'. Ask the user for a clearer time.",
            }

        recurrence = str(params.get("recurrence") or "none").strip().lower()
        if recurrence not in VALID_RECURRENCES:
            recurrence = "none"

        lang = self._active_language(params.get("language"))
        message = str(params.get("message") or title).strip()
        reminder_id = self.db.create_reminder(
            title=title,
            message=message,
            due_at_utc=parsed.unix_utc,
            due_at_local=parsed.iso_local,
            timezone=parsed.timezone_label,
            recurrence=recurrence,
            language=lang,
        )
        if self.on_reminder_changed:
            try:
                self.on_reminder_changed()
            except Exception:
                pass
        return {
            "ok": True,
            "reminder_id": reminder_id,
            "title": title,
            "due_at_local": parsed.iso_local,
            "spoken_time": ClockService.format_time_for_speech(parsed.dt_local, lang),
            "timezone": parsed.timezone_label,
            "recurrence": recurrence,
            "language": lang,
        }

    def _tool_list_reminders(self, params: Dict[str, Any]) -> Dict[str, Any]:
        include_missed = bool(params.get("include_missed", True))
        statuses = ["pending", "missed_offline"] if include_missed else ["pending"]
        rows = self.db.list_reminders(statuses=statuses, limit=25)
        items = [
            {
                "id": r.id,
                "title": r.title,
                "due_at_local": r.due_at_local,
                "status": r.status,
                "recurrence": r.recurrence,
                "language": r.language,
            }
            for r in rows
        ]
        return {"ok": True, "count": len(items), "reminders": items}

    def _tool_cancel_reminder(self, params: Dict[str, Any]) -> Dict[str, Any]:
        rid = params.get("reminder_id")
        if rid is not None and str(rid).isdecimal():
            cancelled = self.db.cancel_reminder(int(rid))
            if cancelled:
                if self.on_reminder_changed:
                    try:
                        self.on_reminder_changed()
                    except Exception:
                        pass
                return {"ok": True, "cancelled_id": int(rid)}
            return {"ok": False, "error": f"Reminder #{rid} not found."}

        query = str(params.get("title_query") or "").strip().lower()
        if not query:
            return {"ok": False, "error": "Provide reminder_id or title_query to cancel."}

        active = self.db.list_reminders(statuses=["pending", "missed_offline"], limit=50)
        for r in active:
            if query in r.title.lower() or query in r.message.lower():
                self.db.cancel_reminder(r.id)
                if self.on_reminder_changed:
                    try:
                        self.on_reminder_changed()
                    except Exception:
                        pass
                return {"ok": True, "cancelled_id": r.id, "title": r.title}
        return {"ok": False, "error": f"No active reminder matching '{query}'."}

    def _tool_save_user_fact(self, params: Dict[str, Any]) -> Dict[str, Any]:
        key = str(params.get("key") or "").strip()
        value = str(params.get("value") or "").strip()
        note = str(params.get("memory_note") or "").strip()
        category = str(params.get("category") or "general").strip()
        importance = int(params.get("importance") or 4) if str(params.get("importance", "4")).isdigit() else 4

        saved_items: List[str] = []
        if key and value:
            self.db.set_profile_fact(key, value, confidence=1.0, source="tool_call")
            saved_items.append(f"{key}={value}")
        if note:
            mid = self.db.add_memory(note, category=category, importance=importance)
            saved_items.append(f"memory#{mid}")
        if not saved_items:
            return {"ok": False, "error": "Provide key+value or memory_note."}
        return {"ok": True, "saved": saved_items}
