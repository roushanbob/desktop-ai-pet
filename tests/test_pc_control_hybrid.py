"""Unit tests for the 3-Layer Hybrid Smart PC Control Engine."""

from __future__ import annotations

import threading
from pathlib import Path

from src import pc_ai_planner, pc_control


def test_layer1_hotkeys_and_clipboard():
    assert pc_control.parse_pc_command("new tab") == pc_control.PCAction("hotkey", "new_tab", "Open new tab")
    assert pc_control.parse_pc_command("tab band karo").target == "close_tab"
    assert pc_control.parse_pc_command("show desktop").target == "show_desktop"
    assert pc_control.parse_pc_command("switch window").target == "switch_window"
    assert pc_control.parse_pc_command("copy karo").target == "copy"
    assert pc_control.parse_pc_command("clipboard saaf karo").kind == "clipboard"
    assert pc_control.parse_pc_command("clipboard mein kya hai").target == "read"


def test_layer1_timer_parse_and_callback():
    a1 = pc_control.parse_pc_command("5 minute ka timer laga do")
    assert a1 is not None and a1.kind == "timer" and a1.target == "300"

    a2 = pc_control.parse_pc_command("set timer for 30 seconds")
    assert a2 is not None and a2.kind == "timer" and a2.target == "30"

    done = threading.Event()
    received = []
    pc_control.register_timer_callback(lambda msg: (received.append(msg), done.set()))
    try:
        ok, msg = pc_control._start_quick_timer("1|chai")
        assert ok and "1 sec" in msg and "chai" in msg
        assert done.wait(timeout=2.5)
        assert received and "chai" in received[0]
    finally:
        pc_control.register_timer_callback(None)


def test_layer1_file_finder_and_close_app(tmp_path: Path):
    act = pc_control.parse_pc_command("downloads mein resume dhoondo")
    assert act is not None and act.kind == "find_file" and act.target == "resume"

    f = tmp_path / "Roushan_Resume_2026.pdf"
    f.write_text("dummy", encoding="utf-8")
    ok, msg = pc_control._find_and_open_file("resume", search_roots=[tmp_path])
    assert ok and "Roushan_Resume_2026.pdf" in msg

    close_act = pc_control.parse_pc_command("chrome band karo")
    assert close_act is not None and close_act.kind == "close_app" and close_act.needs_confirm is True


def test_layer1_fuzzy_installed_app_scanner():
    fake_apps = {
        "telegram desktop": ("Telegram Desktop", r"C:\StartMenu\Telegram Desktop.lnk"),
        "discord": ("Discord", r"C:\StartMenu\Discord.lnk"),
        "vlc media player": ("VLC Media Player", r"C:\StartMenu\VLC.lnk"),
    }
    res1 = pc_control._find_installed_app("telegram", apps_override=fake_apps)
    assert res1 is not None and res1[0] == "Telegram Desktop"
    res2 = pc_control._find_installed_app("discrd", apps_override=fake_apps)
    assert res2 is not None and res2[0] == "Discord"


def test_layer1_multi_command_splitter():
    actions = pc_control.parse_pc_commands("Chrome kholo aur volume kam karo")
    assert len(actions) == 2
    assert actions[0].kind == "open_app" and actions[0].target == "chrome"
    assert actions[1].kind == "volume" and actions[1].target == "down"

    # Mixed non-PC text should not falsely split
    assert pc_control.parse_pc_commands("Chrome kholo aur mujhe ek poem sunao") == []


def test_layer2_prefilter_and_json_whitelist_guard():
    assert pc_ai_planner.looks_like_possible_pc_intent("screen aankhon mein chubh rahi hai") is True
    assert pc_ai_planner.looks_like_possible_pc_intent("padhai ka mood banao") is True
    assert pc_ai_planner.looks_like_possible_pc_intent("what is photosynthesis") is False
    assert pc_ai_planner.looks_like_possible_pc_intent("explain binary search") is False

    # Valid multi-action JSON with safety enforcement
    raw = '''```json
    {
      "mode": "actions",
      "reply": "Padhai ka mood set kar diya!",
      "actions": [
        {"kind": "brightness", "target": "60", "label": "Set brightness 60%"},
        {"kind": "play_youtube", "target": "study lofi beats", "label": "Play study lofi"},
        {"kind": "run_shell", "target": "rm -rf /", "label": "Evil"},
        {"kind": "power", "target": "shutdown", "label": "Shutdown"}
      ]
    }
    ```'''
    plan = pc_ai_planner.parse_ai_plan_json(raw)
    assert plan.mode == "actions"
    assert len(plan.actions) == 3  # run_shell strictly dropped!
    assert plan.actions[0].kind == "brightness" and plan.actions[0].target == "60"
    assert plan.actions[1].kind == "play_youtube"
    assert plan.actions[2].kind == "power" and plan.actions[2].needs_confirm is True

    # Malicious URL scheme rejected
    assert pc_control.validate_ai_action({"kind": "open_url", "target": "javascript:alert(1)"}) is None


def test_layer3_learned_command_cache_roundtrip(tmp_path: Path):
    acts = [
        pc_control.PCAction("brightness", "down", "Lower brightness"),
        pc_control.PCAction("volume", "down", "Lower volume"),
    ]
    assert pc_control.save_learned_command("Aankhon mein chubh raha hai!", acts, custom_dir=tmp_path) is True
    loaded = pc_control.lookup_learned_command("aankhon mein chubh raha hai", custom_dir=tmp_path)
    assert len(loaded) == 2
    assert loaded[0].kind == "brightness" and loaded[1].kind == "volume"

    # Dynamic type_text should not be cached
    assert pc_control.save_learned_command("type hello", [pc_control.PCAction("type_text", "hello")], custom_dir=tmp_path) is False


def test_layer2_plan_pc_actions_end_to_end_with_compat(monkeypatch, tmp_path: Path):
    """Verify plan_pc_actions calls real compat.client_for + compat.run_text and teaches Layer 3 cache."""
    import sys, types as pytypes
    from src import compat
    from src.config import AppSettings

    class _FakeResp:
        text = '{"mode":"actions","reply":"Brightness kam kar di!","actions":[{"kind":"brightness","target":"down","label":"Lower brightness"}]}'

    class _FakeModels:
        def generate_content(self, model, contents, config):
            assert model == "gemini-3.5-flash-lite"
            assert contents == ["User request: screen aankhon mein chubh rahi hai"]
            return _FakeResp()

    class _FakeClient:
        models = _FakeModels()
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    fake_genai_types = pytypes.SimpleNamespace(GenerateContentConfig=lambda **kw: kw)
    fake_genai = pytypes.SimpleNamespace(types=fake_genai_types)
    fake_google = pytypes.SimpleNamespace(genai=fake_genai)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_genai_types)
    monkeypatch.setattr(compat, "client_for", lambda key, timeout=10000: _FakeClient())
    monkeypatch.setattr(compat, "candidates", lambda settings, kind: ["gemini-3.5-flash-lite"])

    res = pc_ai_planner.plan_pc_actions(
        "screen aankhon mein chubh rahi hai",
        AppSettings(api_key="test-key"),
        save_to_cache=True,
        custom_cache_dir=tmp_path,
    )
    assert res.mode == "actions"
    assert len(res.actions) == 1
    assert res.actions[0].kind == "brightness" and res.actions[0].target == "down"

    # A suggestion must not turn into a future automatic action.
    assert res.actions[0].needs_confirm
    cached = pc_control.lookup_learned_command("screen aankhon mein chubh rahi hai", custom_dir=tmp_path)
    assert not cached
