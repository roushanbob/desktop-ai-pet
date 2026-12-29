"""Auto-Ghost Mode (Win32 fullscreen detector) & Context-Aware Activity Mood engine."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Iterable, Optional, Set

try:
    from PySide6.QtCore import QObject, QTimer, Signal
except ImportError:  # Allows running pure-Python tests without Qt installed
    QObject = object  # type: ignore
    QTimer = None  # type: ignore

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass


SHELL_IGNORED_CLASSES = frozenset(
    {
        "Progman",
        "WorkerW",
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
        "Windows.UI.Core.CoreWindow",
    }
)

CODING_STUDY_KEYWORDS = (
    "visual studio code",
    "vs code",
    "pycharm",
    "cursor",
    "intellij",
    "webstorm",
    "android studio",
    "sublime text",
    "notepad++",
    "neovim",
    "windows terminal",
    "powershell",
    "command prompt",
    "cmd.exe",
    "jupyter",
    "colab",
    "github",
    "stack overflow",
    "notion",
    "obsidian",
    "anki",
    "google docs",
    "coursera",
    "udemy",
    "leetcode",
    ".pdf",
    ".py",
    ".js",
    ".ts",
    ".cpp",
)

ERROR_DIALOG_KEYWORDS = (
    "application error",
    "fatal error",
    "runtime error",
    "syntaxerror",
    "traceback",
    "unhandled exception",
    "not responding",
    "blue screen",
    "crash report",
    "build failed",
    "compilation failed",
)


@dataclass(frozen=True)
class WindowSnapshot:
    """Snapshot of the active foreground window."""

    hwnd: int
    title: str
    class_name: str
    is_fullscreen: bool
    activity_mood: str  # "normal" | "coding" | "surprised"


def classify_activity_mood(title: str, class_name: str = "") -> str:
    """Infer context-aware pet mood from the active window title/class."""
    haystack = f"{title} {class_name}".lower()
    if any(kw in haystack for kw in ERROR_DIALOG_KEYWORDS):
        return "surprised"
    if any(kw in haystack for kw in CODING_STUDY_KEYWORDS):
        return "coding"
    return "normal"


def is_rect_fullscreen(
    win_rect: tuple[int, int, int, int],
    mon_rect: tuple[int, int, int, int],
    tolerance: int = 2,
) -> bool:
    """Return True if window bounds cover or exceed the monitor bounds."""
    wl, wt, wr, wb = win_rect
    ml, mt, mr, mb = mon_rect
    if wr <= wl or wb <= wt or mr <= ml or mb <= mt:
        return False
    return (
        wl <= ml + tolerance
        and wt <= mt + tolerance
        and wr >= mr - tolerance
        and wb >= mb - tolerance
    )


def detect_foreground_window(ignore_hwnds: Optional[Iterable[int]] = None) -> Optional[WindowSnapshot]:
    """Inspect the active Windows foreground window via ctypes Win32 API."""
    if sys.platform != "win32":
        return None

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None

    ignored: Set[int] = set(ignore_hwnds or ())
    if int(hwnd) in ignored:
        return None

    # Window title
    title_len = user32.GetWindowTextLengthW(hwnd)
    title_buf = ctypes.create_unicode_buffer(max(title_len + 1, 1))
    user32.GetWindowTextW(hwnd, title_buf, len(title_buf))
    title = title_buf.value.strip()

    # Window class
    class_buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, class_buf, len(class_buf))
    class_name = class_buf.value.strip()

    if class_name in SHELL_IGNORED_CLASSES:
        return WindowSnapshot(
            hwnd=int(hwnd),
            title=title,
            class_name=class_name,
            is_fullscreen=False,
            activity_mood="normal",
        )

    # Compare window rect against its monitor rect
    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    win_r = RECT()
    is_fs = False
    if user32.GetWindowRect(hwnd, ctypes.byref(win_r)):
        MONITOR_DEFAULTTONEAREST = 2
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(wintypes.HANDLE(hmon), ctypes.byref(mi)):
                mon_r = mi.rcMonitor
                is_fs = is_rect_fullscreen(
                    (win_r.left, win_r.top, win_r.right, win_r.bottom),
                    (mon_r.left, mon_r.top, mon_r.right, mon_r.bottom),
                )

    mood = classify_activity_mood(title, class_name)
    return WindowSnapshot(
        hwnd=int(hwnd),
        title=title,
        class_name=class_name,
        is_fullscreen=is_fs,
        activity_mood=mood,
    )


class GhostModeMonitor(QObject):
    """Polls active Windows foreground state for Auto-Ghost Mode & Context Moods."""

    fullscreen_changed = Signal(bool)
    activity_mood_changed = Signal(str)

    def __init__(self, ignore_hwnd_provider=None, interval_ms: int = 300, parent=None):
        super().__init__(parent)
        self._ignore_hwnd_provider = ignore_hwnd_provider
        self._last_fullscreen: bool = False
        self._last_mood: str = "normal"
        self._auto_ghost_enabled: bool = True
        self._context_moods_enabled: bool = True

        self._interval = interval_ms
        self._started = False
        self._timer = QTimer(self) if QTimer is not None else None
        if self._timer is not None:
            self._timer.setInterval(interval_ms)
            self._timer.timeout.connect(self._poll)

    def set_activity(self, mode, visible):
        if self._timer is None:
            return
        interval = {"Gaming": 500, "Battery Saver": 900}.get(mode, self._interval)
        if not visible:
            interval = max(interval, 800 if self._auto_ghost_enabled else 2000)
        if interval != self._timer.interval():
            self._timer.setInterval(interval)

    def configure(self, auto_ghost_enabled: bool, context_moods_enabled: bool) -> None:
        self._auto_ghost_enabled = auto_ghost_enabled
        self._context_moods_enabled = context_moods_enabled
        if self._started:
            self.start()
        if not auto_ghost_enabled and self._last_fullscreen:
            self._last_fullscreen = False
            self.fullscreen_changed.emit(False)
        if not context_moods_enabled and self._last_mood != "normal":
            self._last_mood = "normal"
            self.activity_mood_changed.emit("normal")

    def start(self) -> None:
        self._started = True
        if not (self._auto_ghost_enabled or self._context_moods_enabled):
            if self._timer:
                self._timer.stop()
            return
        if self._timer is not None and not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._started = False
        if self._timer is not None and self._timer.isActive():
            self._timer.stop()

    def _poll(self) -> None:
        if not (self._auto_ghost_enabled or self._context_moods_enabled):
            return
        ignore_hwnds = self._ignore_hwnd_provider() if self._ignore_hwnd_provider else ()
        snap = detect_foreground_window(ignore_hwnds=ignore_hwnds)
        if snap is None:
            return

        if self._auto_ghost_enabled and snap.is_fullscreen != self._last_fullscreen:
            self._last_fullscreen = snap.is_fullscreen
            self.fullscreen_changed.emit(snap.is_fullscreen)

        if self._context_moods_enabled and snap.activity_mood != self._last_mood:
            self._last_mood = snap.activity_mood
            self.activity_mood_changed.emit(snap.activity_mood)
