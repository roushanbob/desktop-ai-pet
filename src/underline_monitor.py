"""Direct Shift+Drag (or customizable modifier) screen underline capture with zero permission popups."""

from __future__ import annotations

import ctypes
import logging
import math
import sys
from typing import List, Optional, Tuple

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from src.config import play_audio_cue
from src.privacy import DEFAULT_BLOCK, Denied
from src.screen_overlay import (
    DRAG_THRESHOLD_PX,
    NeonUnderlineOverlay,
    capture_direct_screen,
    get_physical_cursor_pos,
)

logger = logging.getLogger(__name__)

UNDERLINE_TRIGGER_OPTIONS = [
    "Shift + Drag",
    "Alt + Drag",
    "Ctrl + Shift + Drag",
    "Disabled",
]

_VK_LBUTTON = 0x01
_VK_SHIFT = 0x10
_VK_CONTROL = 0x11
_VK_MENU = 0x12  # Alt
_VK_ESCAPE = 0x1B


def _key_down(vk: int) -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def _trigger_modifiers_held(trigger: str) -> bool:
    mode = (trigger or "").strip()
    if mode == "Shift + Drag":
        return _key_down(_VK_SHIFT) and not _key_down(_VK_CONTROL) and not _key_down(_VK_MENU)
    if mode == "Alt + Drag":
        return _key_down(_VK_MENU) and not _key_down(_VK_CONTROL)
    if mode == "Ctrl + Shift + Drag":
        return _key_down(_VK_CONTROL) and _key_down(_VK_SHIFT)
    return False


class DirectUnderlineMonitor(QObject):
    """Lightweight dual-rate modifier + mouse-drag neon underline monitor (no global hooks)."""

    _IDLE_POLL_MS = 80    # ~12.5 Hz idle check (low CPU wakeups)
    _ACTIVE_POLL_MS = 8   # ~120 FPS smooth tracking while dragging

    bundle_ready = Signal(object)  # CaptureBundle
    refused = Signal(str)

    def __init__(self, trigger: str = "Shift + Drag", sound_enabled: bool = True, parent=None):
        super().__init__(parent)
        self._trigger = trigger
        self._sound_enabled = sound_enabled
        self._capture_epoch = 0
        self._locked = False
        self._blocked_apps = DEFAULT_BLOCK
        self._dragging = False
        self._points: List[Tuple[int, int]] = []
        self._overlay = NeonUnderlineOverlay()
        self._timer = QTimer(self)
        self._started = False
        self._idle_interval = self._IDLE_POLL_MS
        self._timer.setInterval(self._idle_interval)
        self._timer.timeout.connect(self._poll)

    def configure(self, trigger: str, sound_enabled: bool = True, locked: bool = False,
                  blocked_apps: str = DEFAULT_BLOCK) -> None:
        self._blocked_apps = blocked_apps
        self._trigger = trigger
        self._sound_enabled = sound_enabled
        self._locked = locked
        if self._locked or self._trigger == "Disabled":
            self.cancel_pending()
        self._sync_polling()

    def set_activity(self, mode, visible):
        self._idle_interval = {"Gaming": 110, "Battery Saver": 125}.get(mode, self._IDLE_POLL_MS)
        if not visible:
            self._idle_interval = max(110, self._idle_interval)
        if not self._dragging and self._timer.interval() != self._idle_interval:
            self._timer.setInterval(self._idle_interval)

    def _sync_polling(self):
        if not self._started or self._locked or self._trigger == "Disabled":
            self._timer.stop()
        elif sys.platform == "win32" and not self._timer.isActive():
            self._timer.start()

    def start(self) -> None:
        self._started = True
        self._sync_polling()

    def stop(self) -> None:
        self._started = False
        self._timer.stop()
        self.cancel_pending()

    def cancel_pending(self):
        self._capture_epoch += 1
        self._cancel_drag()

    def _cancel_drag(self) -> None:
        if self._dragging:
            self._dragging = False
            self._points.clear()
            self._overlay.hide()
            self._timer.setInterval(self._idle_interval)

    def _finalize_capture(self, pts: List[Tuple[int, int]]) -> None:
        if self._locked:
            return
        try:
            bundle = capture_direct_screen(pts, self._blocked_apps)
            play_audio_cue("cue_highlight.wav", self._sound_enabled)
            self.bundle_ready.emit(bundle)
        except Denied as exc:
            self.refused.emit(str(exc))
        except Exception:
            logger.exception("Direct underline screen capture failed")

    def _poll(self) -> None:
        if self._locked or self._trigger == "Disabled":
            return
        lbtn = _key_down(_VK_LBUTTON)
        mod_ok = _trigger_modifiers_held(self._trigger)

        if not self._dragging:
            if lbtn and mod_ok:
                px, py = get_physical_cursor_pos()
                self._dragging = True
                self._timer.setInterval(self._ACTIVE_POLL_MS)
                self._points = [(px, py)]
                self._overlay.start_stroke(px, py)
        else:
            if _key_down(_VK_ESCAPE):
                self._cancel_drag()
                return
            if lbtn:
                px, py = get_physical_cursor_pos()
                lx, ly = self._points[-1]
                if math.hypot(px - lx, py - ly) >= 2.0:
                    self._points.append((px, py))
                    self._overlay.add_point(px, py)
            else:
                pts = list(self._points)
                self._dragging = False
                self._timer.setInterval(self._idle_interval)
                self._points.clear()
                self._overlay.hide()
                if len(pts) >= 2:
                    dx = max(p[0] for p in pts) - min(p[0] for p in pts)
                    dy = max(p[1] for p in pts) - min(p[1] for p in pts)
                    if math.hypot(dx, dy) >= DRAG_THRESHOLD_PX:
                        # Wait one frame so the hidden overlay never bleeds into the screenshot
                        QTimer.singleShot(25, lambda p=pts, epoch=self._capture_epoch: self._finalize_capture(p) if epoch == self._capture_epoch else None)


class DirectDrawOverlay(QWidget):
    """On-demand full-screen neon underline canvas triggered by keyboard shortcut or Chat button."""

    bundle_ready = Signal(object)  # CaptureBundle
    refused = Signal(str)

    def __init__(self, sound_enabled: bool = True, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._sound_enabled = sound_enabled
        self._blocked_apps = DEFAULT_BLOCK
        self._capture_epoch = 0
        self._logical_pts: List[QPoint] = []
        self._physical_pts: List[Tuple[int, int]] = []
        self._drawing = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def cancel_pending(self):
        self._capture_epoch += 1
        self._drawing = False
        self.hide()

    def launch(self, sound_enabled: bool = True, blocked_apps: str = DEFAULT_BLOCK) -> None:
        self.cancel_pending()
        self._blocked_apps = blocked_apps
        self._sound_enabled = sound_enabled
        self._logical_pts.clear()
        self._physical_pts.clear()
        self._drawing = False
        screens = QGuiApplication.screens()
        if screens:
            geo = screens[0].geometry()
            for scr in screens[1:]:
                geo = geo.united(scr.geometry())
            self.setGeometry(geo)
        self.show()
        self.raise_()
        self.activateWindow()
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._drawing = False
            self._logical_pts.clear()
            self._physical_pts.clear()
            self.hide()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            self.hide()
            return
        self._drawing = True
        self._logical_pts = [event.position().toPoint()]
        self._physical_pts = [get_physical_cursor_pos()]
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._drawing:
            return
        pt = event.position().toPoint()
        if not self._logical_pts or (pt - self._logical_pts[-1]).manhattanLength() >= 2:
            self._logical_pts.append(pt)
            self._physical_pts.append(get_physical_cursor_pos())
            self.update()

    def _finalize_capture(self, pts: List[Tuple[int, int]]) -> None:
        try:
            bundle = capture_direct_screen(pts, self._blocked_apps)
            play_audio_cue("cue_highlight.wav", self._sound_enabled)
            self.bundle_ready.emit(bundle)
        except Denied as exc:
            self.refused.emit(str(exc))
        except Exception:
            logger.exception("DirectDrawOverlay screen capture failed")

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if not self._drawing:
            return
        self._drawing = False
        pts = list(self._physical_pts)
        self._logical_pts.clear()
        self._physical_pts.clear()
        self.hide()
        if len(pts) >= 2:
            dx = max(p[0] for p in pts) - min(p[0] for p in pts)
            dy = max(p[1] for p in pts) - min(p[1] for p in pts)
            if math.hypot(dx, dy) >= DRAG_THRESHOLD_PX:
                # Wait one frame so the dark tint and pill never appear in the screenshot
                QTimer.singleShot(25, lambda p=pts, epoch=self._capture_epoch: self._finalize_capture(p) if epoch == self._capture_epoch else None)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Very subtle dark tint so user knows highlight mode is active
        p.fillRect(self.rect(), QColor(8, 12, 24, 38))

        # Top-center compact pill instruction
        pill_w, pill_h = 390, 34
        px = (self.width() - pill_w) // 2
        py = 22
        p.setBrush(QColor(14, 16, 24, 225))
        p.setPen(QPen(QColor(56, 189, 248, 220), 1.4))
        p.drawRoundedRect(px, py, pill_w, pill_h, 17, 17)
        p.setPen(QColor(224, 242, 254, 245))
        p.drawText(px, py, pill_w, pill_h, Qt.AlignmentFlag.AlignCenter, "Drag to underline or highlight anything  •  Esc to cancel")

        if len(self._logical_pts) >= 2:
            path = QPainterPath()
            path.moveTo(float(self._logical_pts[0].x()), float(self._logical_pts[0].y()))
            if len(self._logical_pts) == 2:
                path.lineTo(float(self._logical_pts[1].x()), float(self._logical_pts[1].y()))
            else:
                for i in range(1, len(self._logical_pts) - 1):
                    p1 = self._logical_pts[i]
                    p2 = self._logical_pts[i + 1]
                    path.quadTo(
                        float(p1.x()),
                        float(p1.y()),
                        (p1.x() + p2.x()) * 0.5,
                        (p1.y() + p2.y()) * 0.5,
                    )
                path.lineTo(float(self._logical_pts[-1].x()), float(self._logical_pts[-1].y()))
            for width, alpha in ((18, 45), (12, 95), (7, 175)):
                pen = QPen(QColor(0, 240, 255, alpha), width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                p.drawPath(path)
            core_pen = QPen(QColor(225, 255, 255, 255), 3)
            core_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            core_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(core_pen)
            p.drawPath(path)
        p.end()
