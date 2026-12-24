import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from src.pet_window import PetWindow
from src import ghost_mode as gm


def test_fullscreen_cycle(monkeypatch):
    app = QApplication.instance() or QApplication([])
    pet = PetWindow()
    monitor = gm.GhostModeMonitor()
    monitor.fullscreen_changed.connect(pet.set_ghost_mode)
    def poll(full):
        snap = gm.WindowSnapshot(1, "test", "player", full, "normal")
        monkeypatch.setattr(gm, "detect_foreground_window", lambda **kw: snap)
        monitor._poll()
        app.processEvents()
    pet.move(120, 140)
    pet.show()
    app.processEvents()
    pos = pet.pos()
    pet.show_bubble("Hi")
    poll(True)
    poll(True)
    pet.show_bubble("Still hidden")
    assert not pet.isVisible() and not pet._bubble.isVisible()
    poll(False)
    assert pet.isVisible() and pet.pos() == pos
    pet.hide()
    poll(True)
    poll(False)
    assert not pet.isVisible()
    poll(True)
    pet.show()
    assert not pet.isVisible()
    monitor.configure(False, False)
    assert pet.isVisible()
    monitor.configure(True, True)
    poll(True)
    pet.hide()
    poll(False)
    assert not pet.isVisible()
    pet.close()
