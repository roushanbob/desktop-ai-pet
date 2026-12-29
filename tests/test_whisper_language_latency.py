"""Any-language replies and reply latency. No network, mic or API key."""
import asyncio
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest

from scipy import signal

from src import compat, speech_text as st
from src.audio_quality import Cleaner, rms
from src.config import AppSettings
from src.gemini_live import GeminiLiveManager
from src.language_engine import LanguageTracker, detect_language, edge_tts_voice, speech_culture
from src.roman_hindi import romanize
from src.voice_dsp import Interruption

RATE = 16000


def room(seconds, seed=1):
    return np.random.default_rng(seed).standard_normal(int(seconds * RATE)) * 20




@pytest.mark.parametrize("text,lang,voice,culture", [
    ("আজ আবহাওয়া কেমন?", "other", "bn-IN", "bn"), ("இன்று வானிலை எப்படி?", "other", "ta-IN", "ta"),
    ("آج موسم کیسا ہے", "other", "ur-IN", "ur"), ("ਅੱਜ ਮੌਸਮ ਕਿਵੇਂ ਹੈ", "other", "en-US-AvaMulti", "pa"),
    ("今日の天気は?", "other", "ja-JP", "ja"), ("ไทย", "other", "en-US-AvaMulti", ""),
    ("He is a mere child", "english", "en-IN", "en"), ("Can you call Kal Penn", "english", "en-IN", "en"),
    ("kal meeting", "hinglish", "hi-IN", "hi"), ("मुझे पानी चाहिए", "hindi", "hi-IN", "hi"),
    ("123?", "hinglish", "hi-IN", "hi"),
])
def test_language_and_voice(text, lang, voice, culture):
    assert detect_language(text) == lang
    assert edge_tts_voice(lang, text).startswith(voice)
    assert speech_culture(lang, text) == culture


def test_other_language_follows_the_turn_but_keeps_the_preference():
    t = LanguageTracker()
    t.observe("What time is it?")
    assert t.observe("இன்று வானிலை எப்படி?") == t.effective_language() == "other"
    assert t.preferred_language == "english"
    assert "same language" in st.turn_rule("other")
    assert "language of the latest user message" in st.turn_rule("english", auto=True)
    assert "same language" not in st.turn_rule("english")


def test_roman_spelling_drops_silent_vowels():
    assert romanize("आपका स्वागत है") == "aapka swagat hai"
    assert romanize("बैटरी कम है, संभावना ज़्यादा") == "battery kam hai, sambhavna zyada"
    assert romanize("करना थोड़ा समझना") == "karna thoda samajhna"


def test_flash_thinking_is_off_and_other_models_keep_defaults():
    assert compat.fast_thinking("gemini-2.5-flash") == {"thinking_budget": 0}
    assert compat.fast_thinking("gemini-3-flash-preview") == {"thinking_level": "MINIMAL"}
    for model in ("gemini-2.5-pro", "gemini-2.0-flash", "gemini-3.1-flash-live-preview", ""):
        assert compat.fast_thinking(model) is None
    from google.genai import types
    cfg = types.LiveConnectConfig(**compat.live_config(
        AppSettings(), model="gemini-2.5-flash-native-audio-preview-12-2025"))
    assert cfg.thinking_config.thinking_budget == 0
    assert "thinking_config" not in compat.live_config(AppSettings())


def test_model_that_refuses_the_thinking_switch_is_retried(monkeypatch):
    monkeypatch.setattr(compat, "_no_thinking_control", set())
    monkeypatch.setattr(compat, "candidates", lambda *_: ["gemini-2.5-flash"])
    seen = []
    def request(model):
        seen.append(compat.fast_thinking(model))
        if seen[-1]:
            raise ValueError("400 INVALID_ARGUMENT thinking is not supported")
        return "ok"
    assert compat.run_text(AppSettings(), request) == "ok"
    assert seen == [{"thinking_budget": 0}, None]


def test_slow_tool_does_not_block_the_mic_loop():
    tools = Mock()
    tools.execute.side_effect = lambda *_: time.sleep(.3) or {"ok": True}
    live = GeminiLiveManager(AppSettings(), tool_executor=tools)
    session = MagicMock()
    async def sent(**_): pass
    session.send_tool_response = sent
    async def run():
        ticks = 0
        task = asyncio.create_task(live._handle_tool_call(
            session, NS(function_calls=[NS(name="control_wifi", id="1", args={})])))
        while not task.done():
            await asyncio.sleep(.02)
            ticks += 1
        await task
        return ticks
    assert asyncio.run(run()) >= 5


def test_background_memory_request_is_not_sent_after_every_turn(tmp_path):
    from src.brain_db import BrainDB
    from src.memory_engine import MemoryEngine
    engine = MemoryEngine(BrainDB(tmp_path / "b.db"), AppSettings(api_key="x"), extract_every_n_turns=3)
    engine.schedule_background_extraction = Mock()
    for text in ("What time is it?", "Tell me a joke", "One more please"):
        engine.record_turn("user", text, trigger_extract=False)
        engine.extract_when_due()
    assert engine.schedule_background_extraction.call_count == 1
