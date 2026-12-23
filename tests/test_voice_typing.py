"""Unit tests for Pro Voice Typing / Dictation helpers and settings."""

from __future__ import annotations

from pathlib import Path

from src.config import AppSettings, load_settings, save_settings
from src.voice_typing import (
    DICTATION_MODES,
    VoiceTypingManager,
    apply_dictation_commands,
    build_dictation_prompt,
    parse_dictation_action,
)


def test_apply_dictation_commands():
    assert apply_dictation_commands("hello world full stop") == "hello world."
    assert apply_dictation_commands("kaise ho question mark") == "kaise ho?"
    assert apply_dictation_commands("first line new line second line") == "first line\nsecond line"
    assert apply_dictation_commands("one comma two") == "one, two"
    assert apply_dictation_commands("note colon buy milk semicolon eggs") == "note: buy milk; eggs"
    assert apply_dictation_commands("tasks bullet point finish code") == "tasks\n- finish code"
    assert apply_dictation_commands("   ") == ""


def test_parse_dictation_action():
    assert parse_dictation_action("stop typing") == "stop"
    assert parse_dictation_action("Bas karo.") == "stop"
    assert parse_dictation_action("send karo") == "enter"
    assert parse_dictation_action("press enter") == "enter"
    assert parse_dictation_action("undo") == "undo"
    assert parse_dictation_action("wapas karo") == "undo"
    assert parse_dictation_action("delete last word") == "delete_word"
    assert parse_dictation_action("pichla word hatao") == "delete_word"
    assert parse_dictation_action("select all") == "select_all"
    assert parse_dictation_action("clear all") == "clear_all"
    assert parse_dictation_action("sab mita do") == "clear_all"
    assert parse_dictation_action("hello please send this report tomorrow morning") is None
    assert parse_dictation_action("") is None


def test_build_dictation_prompt_modes_and_app_context():
    assert "Devanagari" in build_dictation_prompt("Hindi (Devanagari)")
    assert "English" in build_dictation_prompt("English")
    assert "Hinglish" in build_dictation_prompt("Auto (Hinglish)")

    email_prompt = build_dictation_prompt("English", "Professional Email", "Inbox - Gmail - Chrome")
    assert "professional" in email_prompt.lower()
    assert "email client" in email_prompt.lower()

    chat_prompt = build_dictation_prompt("Auto (Hinglish)", "Clean (Smart)", "WhatsApp")
    assert "messaging chat" in chat_prompt.lower()

    code_prompt = build_dictation_prompt("English", "Raw Exact", "main.py - Visual Studio Code")
    assert "developer ide" in code_prompt.lower()
    assert "verbatim" in code_prompt.lower()


def test_settings_persist_pc_control_and_voice_typing(tmp_path: Path):
    s = AppSettings(
        pc_control_enabled=False,
        voice_typing_enabled=True,
        voice_typing_script="Hindi (Devanagari)",
        voice_typing_mode="Fast Offline (0 API)",
        voice_typing_continuous=False,
    )
    save_settings(s, custom_dir=tmp_path)
    loaded = load_settings(custom_dir=tmp_path)
    assert loaded.pc_control_enabled is False
    assert loaded.voice_typing_enabled is True
    assert loaded.voice_typing_script == "Hindi (Devanagari)"
    assert loaded.voice_typing_mode == "Fast Offline (0 API)"
    assert loaded.voice_typing_continuous is False
    assert "Fast Offline (0 API)" in DICTATION_MODES


def test_voice_typing_manager_initializes_without_qt():
    vt = VoiceTypingManager(AppSettings(api_key="test"))
    assert vt.is_active() is False
    vt.stop()
    assert vt.is_active() is False
