"""Lightweight online/offline network connectivity monitor (zero API quota cost)."""

from __future__ import annotations

import logging
import socket
import threading
from typing import Callable, Optional

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:  # Allows running pure-Python tests without Qt installed
    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            self._callbacks = []

        def connect(self, cb):
            self._callbacks.append(cb)

        def emit(self, *args, **kwargs):
            for cb in list(self._callbacks):
                cb(*args, **kwargs)


logger = logging.getLogger(__name__)

DEFAULT_PROBE_HOST = "generativelanguage.googleapis.com"
DEFAULT_PROBE_PORT = 443


def check_online(
    host: str = DEFAULT_PROBE_HOST,
    port: int = DEFAULT_PROBE_PORT,
    timeout: float = 2.0,
) -> bool:
    """Return True if a lightweight TCP connection to Gemini's API host succeeds."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class NetworkMonitor(QObject):
    """Monitors internet/Gemini API reachability and emits online_restored on offline->online transitions."""

    connectivity_changed = Signal(bool)
    online_restored = Signal()

    def __init__(
        self,
        poll_interval_seconds: float = 30.0,
        probe_fn: Optional[Callable[[], bool]] = None,
        initial_online: Optional[bool] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._interval = max(1.0, float(poll_interval_seconds))
        self._probe = probe_fn or check_online
        self._lock = threading.Lock()
        self._online: bool = bool(initial_online) if initial_online is not None else False
        self._initialized: bool = initial_online is not None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_online(self) -> bool:
        with self._lock:
            return self._online

    def poll_once(self) -> bool:
        """Probe connectivity once, updating state and firing signals on transitions."""
        try:
            current = bool(self._probe())
        except Exception as exc:
            logger.debug("Network probe failed: %s", exc)
            current = False

        restored = False
        changed = False
        with self._lock:
            was_online = self._online
            was_init = self._initialized
            self._online = current
            self._initialized = True
            if not was_init:
                changed = True
                restored = current
            elif current != was_online:
                changed = True
                restored = (not was_online) and current

        if changed:
            self.connectivity_changed.emit(current)
        if restored:
            self.online_restored.emit()
        return current

    def start(self) -> None:
        """Start background polling daemon thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="NetworkMonitor", daemon=True)
        self._thread.start()

    def set_activity(self, mode: str) -> None:
        """Reduce connectivity wakeups in low-power modes."""
        interval = {"Gaming": 60.0, "Battery Saver": 120.0}.get(mode, 30.0)
        if interval != self._interval:
            self._interval = interval

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self.poll_once()
            self._stop_event.wait(self._interval)
