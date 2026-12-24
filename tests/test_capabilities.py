from dataclasses import dataclass
from src.config import AppSettings, get_resource_path
from src.capabilities import local_answer, inventory


def test_local_help():
    s = AppSettings(api_key="SECRET_TOKEN", reminders="PRIVATE_TEXT")
    root = get_resource_path("assets/features")
    for query in ("/features", "Tum kya kya kar sakte ho?", "What can you do?"):
        reply = local_answer(query, s, root)
        for part in ("Reminders", "Voice typing", "ghost mode", "wake word"):
            assert part in reply and part in s.build_system_instruction()
        assert "SECRET_TOKEN" not in reply and "PRIVATE_TEXT" not in reply
    assert local_answer("open chrome", s, root) is None
    assert "3.1.1" in local_answer("/version", s, root)


def test_discovery(tmp_path, monkeypatch):
    @dataclass
    class Updated(AppSettings):
        future_tool_enabled: bool = True
        private_text: str = "HIDDEN_TEXT"
    s = Updated()
    monkeypatch.setattr("src.config.get_resource_path", lambda name: tmp_path)
    assert "future tool" in s.build_system_instruction().split("OFF (settings)")[0]
    (tmp_path / "extra.json").write_text('{"New tool":"Example feature"}')
    s.future_tool_enabled = False
    s.privacy_locked = True
    prompt = s.build_system_instruction()
    assert "Example feature" in prompt and "HIDDEN_TEXT" not in prompt
    assert "future tool" in prompt.split("OFF (settings)")[1]
    assert "PC commands blocked" in prompt
    (tmp_path / "bad.json").write_text("{")
    assert "Example feature" in inventory(s, tmp_path)
    assert "Incomplete feature list" in inventory(s, tmp_path)
