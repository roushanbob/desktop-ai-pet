"""Phase 2 tests: MemoryEngine auto-extraction, dynamic prompt context, slash commands, Live transcript flush, and Auto TTS voice."""

import json

from src.brain_db import BrainDB
from src.config import AppSettings
from src.gemini_live import GeminiLiveManager
from src.memory_engine import MemoryEngine, extract_deterministic_facts, parse_extraction_json
from src.voice_fallback import _pick_edge_voice


class TestDeterministicAndJsonExtraction:
    def test_deterministic_self_intro(self):
        facts = extract_deterministic_facts("Mera naam Roushan hai aur main Ranchi se hoon")
        assert facts["name"] == "Roushan"
        assert facts["location"] == "Ranchi"

        facts_en = extract_deterministic_facts("My name is Aman and I live in Patna.")
        assert facts_en["name"] == "Aman"
        assert facts_en["location"] == "Patna"

        # Secret guard prevents extraction
        assert extract_deterministic_facts("My name is Test password=12345") == {}

    def test_parse_fenced_json_and_secret_rejection(self, tmp_path):
        raw = """```json
        {
          "profile_updates": {"profession": "Software Developer", "api_key": "AIzaSyFakeSecret12345678901234"},
          "memories": [
            {"category": "project", "content": "Building a Windows AI desktop pet in Python", "importance": 5},
            {"category": "general", "content": "OTP is 998877", "importance": 5}
          ]
        }
        ```"""
        prof, mems = parse_extraction_json(raw)
        assert prof["profession"] == "Software Developer"
        assert len(mems) == 2

        db = BrainDB(custom_dir=tmp_path)
        try:
            settings = AppSettings(memory_enabled=True, language="Auto")
            engine = MemoryEngine(db, settings)
            engine.record_turn("user", "Main Python me Windows AI desktop pet bana raha hoon", trigger_extract=False)
            turns = db.get_recent_conversations(limit=4)
            saved = engine.extract_from_conversations(turns, settings=settings, flash_runner=lambda _p: raw)
            # api_key & OTP memory must be rejected by BrainDB secret guard
            assert saved == 2
            assert db.get_profile_fact("profession") == "Software Developer"
            assert db.get_profile_fact("api_key") is None
            stored = db.list_memories()
            assert len(stored) == 1
            assert "Windows AI desktop pet" in stored[0].content
        finally:
            db.close()


class TestPromptInjectionCommandsAndVoice:
    def test_dynamic_prompt_context_and_clock(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            settings = AppSettings(memory_enabled=True, language="Auto")
            engine = MemoryEngine(db, settings)
            engine.record_turn("user", "Mera naam Roushan hai", source="text", trigger_extract=False)
            db.add_memory("User prefers step-by-step Hinglish technical explanations", category="preference", importance=5)
            engine.record_turn("model", "Namaste Roushan!", source="text", trigger_extract=False)

            extra = engine.build_prompt_context(query="Hinglish technical", include_recent_history=True)
            sys_prompt = settings.build_system_instruction(extra_context=extra, detected_language=engine.effective_language())

            assert "Current local time:" in sys_prompt
            assert "Roushan" in sys_prompt
            assert "step-by-step Hinglish" in sys_prompt
            assert "mirror the exact language" in sys_prompt
        finally:
            db.close()

    def test_memory_slash_commands(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            settings = AppSettings(memory_enabled=True, language="Auto")
            engine = MemoryEngine(db, settings)

            res_add = engine.handle_command("/remember Name = Roushan")
            assert res_add is not None and "Roushan" in res_add
            res_note = engine.handle_command("yaad rakho: Mujhe chai pasand hai")
            assert res_note is not None
            res_show = engine.handle_command("/memory")
            assert "Roushan" in res_show and "chai" in res_show

            mem_id = db.list_memories()[0].id
            res_del = engine.handle_command(f"/forget {mem_id}")
            assert str(mem_id) in res_del
            assert db.list_memories() == []
        finally:
            db.close()

    def test_live_transcript_flush_and_auto_tts_voice(self, tmp_path):
        db = BrainDB(custom_dir=tmp_path)
        try:
            settings = AppSettings(memory_enabled=True, language="Auto")
            engine = MemoryEngine(db, settings)
            live = GeminiLiveManager(settings, memory_engine=engine)
            live._live_user_buf.extend(["Mera naam ", "Roushan hai"])
            live._live_model_buf.extend(["Hello ", "Roushan!"])
            live._flush_live_transcripts()

            recent = db.get_recent_conversations(limit=5)
            assert len(recent) == 2
            assert recent[0].source == "live"
            assert recent[0].text == "Mera naam Roushan hai"
            assert db.get_profile_fact("name") == "Roushan"

            # Auto TTS voice picks Hindi/Hinglish neural voice instead of English
            assert _pick_edge_voice("Auto", detected_language="hinglish") == "hi-IN-SwaraNeural"
            assert _pick_edge_voice("Auto", detected_language="hindi") == "hi-IN-SwaraNeural"
            assert _pick_edge_voice("Auto", detected_language="english") == "en-IN-NeerjaNeural"
        finally:
            db.close()
