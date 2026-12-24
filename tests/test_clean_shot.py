import os
from types import SimpleNamespace
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication
from src import main, pc_control
from src.pet_window import PetWindow
from src.chat_popup import ChatPopup


@pytest.mark.parametrize("chat", [False, True])
@pytest.mark.parametrize("mode", ["success", "error", "hidden", "fullscreen", "cancel", "no_bubble"])
@pytest.mark.parametrize("opened", [False, True])
def test_clean_shot(monkeypatch, chat, mode, opened):
    app = QApplication.instance() or QApplication([])
    pet = PetWindow()
    pet.show()
    popup = ChatPopup()
    popup.move(90, 80)
    if opened:
        popup.show()
    if mode != "no_bubble":
        pet.show_bubble("Hello", 8000)
    if mode == "hidden":
        pet.hide()
    if mode == "fullscreen":
        pet.set_ghost_mode(True)
    app.processEvents()
    def state():
        return pet.isVisible(), pet._bubble.isVisible(), pet.pos(), pet._bubble_timer.isActive(), popup.isVisible(), popup.pos()
    before = state()
    calls = []
    def capture(action):
        calls.append(state()[:2] + (popup.isVisible(),))
        if mode == "error":
            raise RuntimeError("capture failed")
        return True, "saved"
    monkeypatch.setattr(pc_control, "execute_pc_action", capture)
    owner = SimpleNamespace(_pet=pet, _chat=popup, _settings=SimpleNamespace(screen_mode="Balanced"),
        _pc_allowed=lambda: True, _pc_confirm=lambda label, source: source == chat and mode != "cancel")
    def run():
        return main.DesktopPetApp._run_pc_action(owner, pc_control.PCAction("screenshot","","Screenshot"), chat)
    try:
        if mode == "error":
            with pytest.raises(RuntimeError):
                run()
        else:
            assert run()[0] == (mode != "cancel")
        assert calls == ([] if mode == "cancel" else [(False,False,False)])
        assert state() == before
        if mode == "fullscreen":
            pet.set_ghost_mode(False)
            assert pet.isVisible()
    finally:
        popup.hide()
        popup.deleteLater()
        pet.close()
