"""Windows global shortcuts using RegisterHotKey; no keyboard hook or polling."""
import ctypes
import sys
from ctypes import wintypes
from PySide6.QtCore import QAbstractNativeEventFilter, QTimer


def parse_shortcut(value):
    parts = value.upper().split("+")
    flags = {"ALT": 1, "CTRL": 2, "SHIFT": 4}
    if len(parts) < 2 or any(p not in flags for p in parts[:-1]):
        raise ValueError("Use Ctrl, Alt or Shift with a letter, number, Space or F1-F12.")
    key = parts[-1]
    if len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key)
    elif key == "SPACE":
        vk = 0x20
    elif key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        vk = 0x70 + int(key[1:]) - 1
    else:
        raise ValueError("Unsupported shortcut key.")
    modifiers = 0x4000  # MOD_NOREPEAT: holding a key must not toggle repeatedly.
    for part in parts[:-1]:
        modifiers |= flags[part]
    return modifiers, vk


class GlobalHotkeys(QAbstractNativeEventFilter):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.callbacks = {}
        self.api = ctypes.windll.user32 if sys.platform == "win32" else None
        app.installNativeEventFilter(self)

    def register(self, bindings):
        self.clear()
        errors = []
        for ident, (shortcut, callback) in enumerate(bindings, 0x5600):
            try:
                modifiers, key = parse_shortcut(shortcut)
                if self.api is None or not self.api.RegisterHotKey(None, ident, modifiers, key):
                    raise ValueError("Shortcut unavailable or already used by another app")
                self.callbacks[ident] = callback
            except ValueError as exc:
                errors.append(f"{shortcut}: {exc}. You can still click the pet to toggle voice.")
        return errors

    def nativeEventFilter(self, event_type, message):
        if self.api is not None and bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            callback = self.callbacks.get(int(msg.wParam)) if msg.message == 0x0312 else None
            if callback:
                QTimer.singleShot(0, callback)
                return True, 0
        return False, 0

    def clear(self):
        for ident in self.callbacks:
            self.api.UnregisterHotKey(None, ident)
        self.callbacks.clear()

    def close(self):
        self.clear()
        self.app.removeNativeEventFilter(self)
