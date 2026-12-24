"""Phase 3 tests: Gemini Function Calling tools, Live tool_call handling, and unlocked reminder prompts."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from src import compat
from src.brain_db import BrainDB
from src.config import AppSettings
from src.gemini_live import GeminiLiveManager
from src.memory_engine import MemoryEngine
from src.tools_registry import LIVE_TOOL_DECLARATIONS, ToolExecutor

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


class TestToolExecutor:
    def test_clock_and_reminder_tools_lifecycle(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            settings = AppSettings(memory_enabled=True, language="Auto")
            mem = MemoryEngine(db, settings)
            mem.record_turn("user", "Kal subah 9 baje mujhe gym yaad dila dena", trigger_extract=False)
            changed_hits = []
            executor = ToolExecutor(db, memory_engine=mem, on_reminder_changed=lambda: changed_hits.append(1))

            now = datetime(2026, 12, 24, 22, 0, 0, tzinfo=IST)

            # 1. get_current_time
            t_res = executor.execute("get_current_time", {}, now=now)
            assert t_res["ok"] is True
            assert "10:00 PM" in t_res["time_12h"]
            assert t_res["spoken_time"] == "raat 10 baje"

            # 2. set_reminder (Hinglish natural time)
            r_res = executor.execute(
                "set_reminder",
                {"title": "Gym jaana hai", "time_expression": "kal subah 9 baje", "recurrence": "daily"},
                now=now,
            )
            assert r_res["ok"] is True
            assert r_res["due_at_local"] == "2026-12-25T09:00:00+05:30"
            assert r_res["language"] == "hinglish"
            assert r_res["recurrence"] == "daily"
            assert len(changed_hits) == 1

            # 3. list_reminders
            l_res = executor.execute("list_reminders", {"include_missed": True})
            assert l_res["ok"] is True and l_res["count"] == 1
            assert l_res["reminders"][0]["title"] == "Gym jaana hai"

            # 4. cancel_reminder by title_query
            c_res = executor.execute("cancel_reminder", {"title_query": "gym"})
            assert c_res["ok"] is True and c_res["cancelled_id"] == r_res["reminder_id"]
            assert executor.execute("list_reminders", {})["count"] == 0
        finally:
            db.close()

    def test_save_user_fact_and_secret_guard(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            executor = ToolExecutor(db)
            ok = executor.execute(
                "save_user_fact",
                {"key": "profession", "value": "Python Developer", "memory_note": "Loves clean modular code", "category": "work"},
            )
            assert ok["ok"] is True
            assert db.get_profile_fact("profession") == "Python Developer"
            assert len(db.list_memories()) == 1

            # Secret rejection
            bad = executor.execute("save_user_fact", {"key": "password", "value": "supersecret"})
            assert bad["ok"] is False

            # Unknown tool graceful handling
            unk = executor.execute("nonexistent_tool", {})
            assert unk["ok"] is False
        finally:
            db.close()

    def test_live_config_and_live_tool_call_dispatch(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            settings = AppSettings(memory_enabled=True, language="Auto")
            executor = ToolExecutor(db)

            # Prompt no longer blocks reminders
            prompt = settings.build_system_instruction()
            assert "set_reminder" in prompt
            assert "reminders and timers are unavailable" not in prompt

            # live_config attaches function_declarations
            cfg = compat.live_config(settings, tools=executor.live_tools_payload())
            assert "tools" in cfg
            assert cfg["tools"][0]["function_declarations"] == LIVE_TOOL_DECLARATIONS

            # GeminiLiveManager._handle_tool_call sends tool response back to session
            live = GeminiLiveManager(settings, tool_executor=executor)
            sent = []

            class FakeSession:
                async def send_tool_response(self, function_responses):
                    sent.extend(function_responses)

            fake_tc = SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="call_1",
                        name="set_reminder",
                        args={"title": "Drink water", "time_expression": "10 minute baad", "language": "english"},
                    )
                ]
            )
            asyncio.run(live._handle_tool_call(FakeSession(), fake_tc))
            assert len(sent) == 1
            resp_obj = sent[0]
            resp_data = resp_obj["response"] if isinstance(resp_obj, dict) else resp_obj.response
            assert resp_data["ok"] is True
            assert resp_data["title"] == "Drink water"
            assert len(db.list_reminders(statuses=["pending"])) == 1
        finally:
            db.close()
