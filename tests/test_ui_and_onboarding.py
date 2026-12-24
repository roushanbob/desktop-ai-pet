"""Unit tests for v3.3.0 unified dark UI, English labels, First-Time Setup Wizard, and 10s Futuristic Launch."""

import os
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.chat_popup import ChatPopup, QUICK_ACTIONS
from src.config import AppSettings, get_resource_path
from src.launch_animation import FuturisticLaunchOverlay
from src.main import SettingsDialog
from src.onboarding_wizard import OnboardingWizard


def _app():
    return QApplication.instance() or QApplication([])


def test_settings_dialog_dark_theme_on_top_and_english():
    _app()
    dlg = SettingsDialog(AppSettings())
    try:
        qss = dlg.styleSheet()
        assert "#0E0F13" in qss and "#6366F1" in qss
        assert bool(dlg.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        assert "Ek jawab" not in dlg.one_turn.text()
        assert "Bolkar" not in dlg.barge.text()
        assert "karein" not in dlg.dnd_check.text().lower()
        assert "yaad" not in dlg.auto_memory.text().lower()
    finally:
        dlg.close()


def test_chat_popup_professional_english_ui():
    _app()
    chat = ChatPopup("Nova")
    try:
        labels = [lbl for lbl, _ in QUICK_ACTIONS]
        assert all("samjhao" not in lbl.lower() and "batao" not in lbl.lower() for lbl in labels)
        assert "/buddy" not in chat._input.placeholderText().lower()
        assert "shift + drag" not in chat._empty_hint.text().lower()
    finally:
        chat.close()


def test_onboarding_wizard_steps_and_settings():
    _app()
    wiz = OnboardingWizard(AppSettings(setup_completed=False))
    try:
        assert wiz._stack.count() == 4
        assert wiz._stack.currentIndex() == 0
        wiz.api_key_input.setText("AIzaSyTestKey1234567890ABCD")
        wiz._validate_key()
        assert "valid" in wiz._key_status.text().lower()

        wiz._go_next()
        assert wiz._stack.currentIndex() == 1
        wiz.name_input.setText("Nova")
        wiz.size_spin.setValue(164)

        wiz._go_next()
        assert wiz._stack.currentIndex() == 2
        wiz.one_turn_check.setChecked(True)

        wiz._go_next()
        assert wiz._stack.currentIndex() == 3
        wiz.quick_controls_check.setChecked(True)
        wiz.memory_check.setChecked(True)
        wiz.sound_cues_check.setChecked(True)

        updated = wiz.build_updated_settings()
        assert updated.setup_completed is True
        assert updated.pet_name == "Nova"
        assert updated.pet_size == 164
        assert updated.api_key == "AIzaSyTestKey1234567890ABCD"
        assert updated.voice_one_turn is True
        assert updated.quick_controls_enabled is True
        assert updated.auto_memory_enabled is True
    finally:
        wiz.close()


def test_futuristic_launch_10s_and_sound_asset():
    _app()
    assert FuturisticLaunchOverlay.DURATION_MS == 10000
    overlay = FuturisticLaunchOverlay(pet_name="Nova", skin="Robo", sound_enabled=False)
    done_called = []
    overlay.finished.connect(lambda: done_called.append(True))
    stages = [overlay.current_stage_text(t) for t in (0.1, 0.35, 0.6, 0.85)]
    assert all("OFFLINE VOICE ENGINE" not in s for s in stages)
    assert "NOVA READY" in stages[-1]
    overlay.skip()
    assert done_called == [True]

    wav_path = get_resource_path("assets/cue_boot_futuristic_10s.wav")
    assert wav_path.exists()
    with wave.open(str(wav_path), "rb") as wf:
        duration_sec = wf.getnframes() / float(wf.getframerate())
    assert 9.5 <= duration_sec <= 10.5


def test_shortcuts_tab_customization_conflict_and_reset():
    _app()
    dlg = SettingsDialog(AppSettings())
    try:
        assert not dlg._shortcut_conflict
        assert dlg.underline_trigger.currentText() == "Shift + Drag"

        # Set a duplicate shortcut -> must flag conflict and disable Save
        dlg.shortcut_highlight.setShortcutValue("Ctrl+Shift+V")
        assert dlg._shortcut_conflict is True
        assert "Conflict" in dlg.shortcut_status.text()
        assert not dlg._save_btn.isEnabled()

        # Reset to defaults -> must clear conflict and re-enable Save
        dlg._reset_shortcuts_defaults()
        assert dlg._shortcut_conflict is False
        assert dlg._save_btn.isEnabled()
        assert dlg.shortcut_highlight.value == "Ctrl+Shift+S"

        # Customize shortcuts and underline trigger -> must persist in build_updated_settings
        dlg.shortcut_highlight.setShortcutValue("Alt+S")
        dlg.shortcut_pet.setShortcutValue("Alt+H")
        dlg.underline_trigger.setCurrentText("Alt + Drag")
        updated = dlg.build_updated_settings()
        assert updated.shortcut_highlight == "Alt+S"
        assert updated.shortcut_toggle_pet == "Alt+H"
        assert updated.underline_drag_trigger == "Alt + Drag"
    finally:
        dlg.close()


def test_pet_multiline_bubble_and_action_animations():
    _app()
    from src.pet_window import PetWindow
    pet = PetWindow()
    try:
        pet.show()
        assert pet._bubble.wordWrap() is True
        assert 260 <= pet._bubble.maximumWidth() <= 320
        assert "font-size: 10px" in pet._bubble.styleSheet()
        long_msg = (
            "Reminder: Join the product standup meeting and review the Q4 launch checklist "
            "with the engineering team, then verify all release notes and installer assets before noon"
        )
        pet.show_bubble(long_msg)
        assert pet._bubble.isVisible()
        # Must NOT truncate aggressively — supports up to 220 chars multi-line
        assert len(pet._bubble.text()) > 150

        for fx in ("reminder", "control", "highlight", "memory", "locked", "error", "happy"):
            pet.play_action_fx(fx, duration_ms=0)
            assert pet._sprite_canvas.action_fx == fx
        pet._clear_action_fx()
        assert pet._sprite_canvas.action_fx == ""
    finally:
        pet.close()


def test_settings_quit_button_and_windows_autostart(monkeypatch):
    _app()
    import sys
    import types
    from src.config import AppSettings, set_windows_autostart
    from src.main import SettingsDialog

    dlg = SettingsDialog(AppSettings(auto_start_windows=True))
    try:
        assert dlg.autostart.isChecked() is True
        dlg.autostart.setChecked(False)
        updated = dlg.build_updated_settings()
        assert updated.auto_start_windows is False

        assert dlg.quit_app_requested is False
        dlg._quit_btn.click()
        assert dlg.quit_app_requested is True
    finally:
        dlg.close()

    # Verify set_windows_autostart writes & deletes HKCU Run key via mocked winreg
    store = {}

    class _FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake_winreg = types.SimpleNamespace(
        HKEY_CURRENT_USER=object(),
        KEY_SET_VALUE=2,
        REG_SZ=1,
        CreateKeyEx=lambda root, path, res, access: _FakeKey(),
        SetValueEx=lambda key, name, res, typ, val: store.__setitem__(name, val),
        DeleteValue=lambda key, name: store.pop(name) if name in store else (_ for _ in ()).throw(FileNotFoundError()),
    )
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg)

    assert set_windows_autostart(True) is True
    assert "DesktopPetAI" in store
    assert set_windows_autostart(False) is True
    assert "DesktopPetAI" not in store
    # Second delete when absent should still succeed cleanly
    assert set_windows_autostart(False) is True
