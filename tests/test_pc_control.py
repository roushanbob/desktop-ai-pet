"""Unit tests for safe Basic PC Control (Hinglish + English parsing & safety checks)."""

from __future__ import annotations

import pytest

from src import pc_control


@pytest.mark.parametrize(
    "text,expected_kind,expected_target,confirm",
    [
        ("Chrome kholo", "open_app", "chrome", False),
        ("open vs code", "open_app", "code", False),
        ("calculator open karo", "open_app", "calc.exe", False),
        ("open youtube", "open_url", "https://www.youtube.com", False),
        ("YouTube pe lofi music chalao", "play_youtube", "lofi music", False),
        ("search python tutorial on youtube", "search_youtube", "python tutorial", False),
        ("Google pe weather today search karo", "search_web", "weather today", False),
        ("volume badhao", "volume", "up", False),
        ("volume kam karo", "volume", "down", False),
        ("mute", "volume", "mute", False),
        ("pause karo", "media", "play_pause", False),
        ("agla gaana", "media", "next", False),
        ("previous song", "media", "prev", False),
        ("screenshot lo", "screenshot", "", False),
        ("battery kitni hai", "status", "", False),
        ("minimize window", "window", "minimize", False),
        ("maximize window", "window", "maximize", False),
        ("close window", "window", "close", True),
        ("pc lock karo", "lock", "", True),
        ("/open notepad", "open_app", "notepad.exe", False),
        ("/vol up", "volume", "up", False),
        ("/status", "status", "", False),
        ("/lock", "lock", "", True),
    ],
)
def test_parse_pc_commands(text, expected_kind, expected_target, confirm):
    action = pc_control.parse_pc_command(text)
    assert action is not None, f"Failed to parse: {text}"
    assert action.kind == expected_kind
    assert action.target == expected_target
    assert action.needs_confirm is confirm


@pytest.mark.parametrize(
    "text",
    [
        "Hello bhai kaise ho",
        "Python mein list comprehension samjhao",
        "open rm -rf /",
        "delete all files in C drive",
        "format C drive now",
    ],
)
def test_non_commands_and_unsafe_requests_ignored(text):
    assert pc_control.parse_pc_command(text) is None


def test_execute_system_status_runs_cleanly():
    pytest.importorskip("psutil")
    action = pc_control.PCAction("status", "", "Check status")
    ok, msg = pc_control.execute_pc_action(action)
    assert ok is True
    assert "CPU" in msg and "RAM" in msg
