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


@pytest.fixture
def ui(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    pytest.importorskip("PySide6.QtWidgets")
    from src import main
    app = main.QApplication.instance() or main.QApplication([])
    yield app, main
    app.processEvents()


def test_local_commands_never_capture_or_call_gemini(ui, tmp_path, monkeypatch):
    app, main = ui
    monkeypatch.setattr(main, "load_settings", AppSettings)
    monkeypatch.setattr(main, "save_settings", lambda s: save_settings(s, tmp_path))
    capture = Mock()
    monkeypatch.setattr(main, "request_image", capture)
    pet = main.DesktopPetApp(app)
    pet._text_client.stream_reply = Mock()
    for consent in ("No", "Yes"):
        monkeypatch.setattr(main.QMessageBox, "question", lambda *_: getattr(main.QMessageBox.StandardButton, consent))
        pet._chat._input.setText("Yaad rakho Name = Aman")
        pet._chat._on_send_clicked()
        assert load_settings(tmp_path).memory_enabled == (consent == "Yes")
    assert "Aman" in pet._live._settings.build_system_instruction()
    assert "Aman" in pet._fallback_voice._settings.build_system_instruction()
    pet._on_chat_send("/forget 1", True)
    assert "Aman" not in pet._text_client._settings.build_system_instruction()
    assert not load_settings(tmp_path).memory_notes
    capture.assert_not_called()
    pet._text_client.stream_reply.assert_not_called()


def test_memory_editor(ui):
    _, main = ui
    dialog = main.SettingsDialog(AppSettings())
    dialog._sidebar.setCurrentRow(4)
    dialog._use_memory.setChecked(True)
    dialog._notes.setPlainText("Name = Aman\nName = Anita")
    dialog.accept()
    assert dialog.build_updated_settings().memory_notes == "Name = Anita"


def test_sprite_bounds_pause_and_resize(ui):
    app, main = ui
    from PySide6.QtGui import QMovie
    pet = main.PetWindow()
    pet.show()
    app.processEvents()
    for state in ("speaking", "dragging", "thinking", "listening", "idle"):
        pet.set_core_state(state)
        assert len(pet._movies) <= 2
        movie = pet._sprite_canvas._movie
        assert movie.isValid()
        assert movie.state() == QMovie.MovieState.Running
    pet.hide()
    assert movie.state() == QMovie.MovieState.Paused
    pet.show()
    assert movie.state() == QMovie.MovieState.Running
    pet.set_pet_size(100)
    assert pet._sprite_canvas._movie.scaledSize().width() == min(320, round(100 * pet.devicePixelRatioF()))
    pet.close()


def test_chat_row_limit_and_clear(ui):
    _, main = ui
    popup = main.ChatPopup()
    for i in range(110):
        popup.append_user_message(str(i))
    assert popup._msg_layout.count() == 102
    popup._on_clear_clicked()
    assert popup._msg_layout.count() == 2


def test_monitor_stops_when_disabled(ui):
    _, main = ui
    monitor = main.GhostModeMonitor()
    monitor.start()
    monitor.configure(False, False)
    assert not monitor._timer.isActive()
    monitor.configure(False, True)
    assert monitor._timer.isActive()
    monitor.stop()


def test_real_process_sampler(ui, tmp_path, monkeypatch):
    import json
    from src import performance
    from PySide6.QtCore import QTimer
    app, main = ui
    action = main.QAction("Measure", app)
    monkeypatch.setattr(performance, "get_settings_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(main.QMessageBox, "information", Mock())
    performance.start_measurement(action, seconds=0)
    assert not action.isEnabled()
    action.findChild(QTimer).timeout.emit()
    assert action.isEnabled()
    result = json.loads((tmp_path / "last-benchmark.json").read_text())
    assert result["max_sampled_rss_mib"] > 0
    assert result["cpu_one_core_pct"] >= 0
