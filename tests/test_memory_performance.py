from dataclasses import replace
from unittest.mock import Mock

import pytest

from src import memory, compat
from src.config import AppSettings, save_settings, load_settings


def test_profile_roundtrip_and_disable(tmp_path):
    s = AppSettings(memory_enabled=True, memory_notes="Name = Aman\nमुझे हिंदी पसंद है")
    save_settings(s, tmp_path)
    loaded = load_settings(tmp_path)
    assert "Aman" in loaded.build_system_instruction()
    assert "मुझे हिंदी पसंद है" in compat.live_config(loaded)["system_instruction"]
    paused = replace(loaded, memory_enabled=False)
    assert "Aman" not in paused.build_system_instruction()
    assert paused.memory_notes == s.memory_notes
    save_settings(replace(loaded, memory_notes=""), tmp_path)
    assert not load_settings(tmp_path).memory_notes


def test_old_settings_compatible(tmp_path):
    (tmp_path / "settings.json").write_text('{"pet_name":"Buddy"}')
    loaded = load_settings(tmp_path)
    assert loaded.pet_name == "Buddy"
    assert not loaded.memory_enabled and not loaded.memory_notes


def test_labels_replace_and_deduplicate():
    notes = memory.edit("Name = Aman\nShort replies", "add", "name=Anu")
    assert notes == "name=Anu\nShort replies"
    assert memory.edit(notes, "add", "short replies").count("\n") == 1
    assert memory.edit(notes, "forget", "1") == "Short replies"
    with pytest.raises(ValueError):
        memory.edit(notes, "forget", "0")


@pytest.mark.parametrize("bad", ["OTP = 3456", "api_key = example", "x" * 161,
                                  "\n".join(str(i) for i in range(13))])
def test_memory_limits(bad):
    with pytest.raises(ValueError):
        memory.normalize(bad)
    assert memory.context(True, bad) == ""


def test_command_boundaries():
    assert memory.command("Yaad rakho: I study Python") == ("add", "I study Python")
    assert memory.command("/remember Name = Aman") == ("add", "Name = Aman")
    assert memory.command("/forget 2") == ("forget", "2")
    assert memory.command("/memory") == ("show", "")
    assert memory.command("Kya tum yaad rakhoge?") is None
    assert memory.command("/memory_usage") is None














