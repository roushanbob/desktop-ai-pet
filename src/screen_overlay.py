"""DPI-accurate on-demand screen vision (mss + Pillow), red cursor ring, 400x400 Smart 2x Crop, and Shift + Drag neon overlay."""

from __future__ import annotations

import io
import logging
import math
import sys
import threading
import time
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter

try:
    from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
    from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import QApplication, QWidget
except ImportError:  # Allows pure-Python tests without Qt installed
    QObject = object  # type: ignore
    QWidget = object  # type: ignore
    QApplication = None  # type: ignore
    QPoint = None  # type: ignore
    Qt = None  # type: ignore
    QTimer = None  # type: ignore
    QColor = QCursor = QGuiApplication = QPainter = QPainterPath = QPen = None  # type: ignore

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass


logger = logging.getLogger(__name__)

SMART_CROP_SIZE = 400
MAX_FULL_WIDTH = 1280
DRAG_THRESHOLD_PX = 14

_capture_counter_lock = threading.Lock()
_capture_counter = 0


def _next_capture_id() -> int:
    global _capture_counter
    with _capture_counter_lock:
        _capture_counter += 1
        return _capture_counter


@dataclass(frozen=True)
class CaptureBundle:
    """On-demand screen capture payload sent to Gemini Live or Flash."""

    full_jpeg: bytes
    crop_jpeg: bytes
    cursor_pos: Tuple[int, int]
    mode: str  # "cursor" | "underline" | "screen"
    capture_id: int = 0
    window_title: str = ""
    captured_at: float = 0.0


def _encode_jpeg(img: Image.Image, quality: int = 84) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _stamp_capture_badge(img: Image.Image, capture_id: int, window_title: str) -> Image.Image:
    """Stamp a tiny unobtrusive top-left badge so Gemini can always distinguish the newest capture."""
    if capture_id <= 0 and not window_title:
        return img
    clean_title = (window_title or "Desktop").strip()
    if len(clean_title) > 48:
        clean_title = clean_title[:45] + "..."
    label = f"LIVE CAPTURE #{capture_id} | {clean_title}" if capture_id > 0 else clean_title

    out = img.convert("RGBA")
    overlay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    box_w = min(out.width - 16, max(190, len(label) * 7 + 20))
    d.rounded_rectangle([8, 8, 8 + box_w, 32], radius=6, fill=(10, 15, 28, 205), outline=(56, 189, 248, 220), width=1)
    d.text((16, 14), label, fill=(240, 249, 255, 255))
    return Image.alpha_composite(out, overlay)


def _extract_smart_2x_crop(
    img: Image.Image,
    center_x: int,
    center_y: int,
    crop_size: int = SMART_CROP_SIZE,
    zoom_factor: float = 2.0,
) -> Image.Image:
    """Extract a zoomed 400x400 crop centered around (center_x, center_y) for crisp tiny-text reading."""
    w, h = img.size
    src_span = max(80, int(round(crop_size / max(zoom_factor, 1.0))))
    half = src_span // 2

    left = max(0, min(w - src_span, int(center_x) - half))
    top = max(0, min(h - src_span, int(center_y) - half))
    right = min(w, left + src_span)
    bottom = min(h, top + src_span)

    cropped = img.crop((left, top, right, bottom))
    return cropped.resize((crop_size, crop_size), Image.Resampling.LANCZOS)


def _resize_full_screen(img: Image.Image, max_width: int = MAX_FULL_WIDTH) -> Image.Image:
    w, h = img.size
    if w <= max_width:
        return img
    scale = max_width / float(w)
    new_h = max(1, int(round(h * scale)))
    return img.resize((max_width, new_h), Image.Resampling.LANCZOS)


def annotate_cursor_and_crop(
    img: Image.Image,
    rel_x: int,
    rel_y: int,
    max_width: int = MAX_FULL_WIDTH,
    crop_size: int = SMART_CROP_SIZE,
    capture_id: int = 0,
    window_title: str = "",
) -> Tuple[bytes, bytes]:
    """Draw a bright red cursor ring on the full image and return (full_jpeg, 400x400_crop_jpeg)."""
    base = img.convert("RGBA")
    # Build clean 2x crop BEFORE drawing thick ring so text stays unobstructed
    crop_raw = _extract_smart_2x_crop(base, rel_x, rel_y, crop_size=crop_size, zoom_factor=2.0)
    cd = ImageDraw.Draw(crop_raw)
    c_mid = crop_size // 2
    cd.ellipse([c_mid - 14, c_mid - 14, c_mid + 14, c_mid + 14], outline=(255, 48, 48, 225), width=3)

    # Draw bright red ring + crosshair on full screenshot
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    r = 28
    od.ellipse([rel_x - r - 4, rel_y - r - 4, rel_x + r + 4, rel_y + r + 4], outline=(255, 60, 60, 120), width=6)
    od.ellipse([rel_x - r, rel_y - r, rel_x + r, rel_y + r], outline=(255, 28, 28, 255), width=5)
    od.line([(rel_x - 10, rel_y), (rel_x + 10, rel_y)], fill=(255, 28, 28, 255), width=3)
    od.line([(rel_x, rel_y - 10), (rel_x, rel_y + 10)], fill=(255, 28, 28, 255), width=3)

    annotated = Image.alpha_composite(base, overlay)
    resized_full = _resize_full_screen(annotated, max_width=max_width)
    resized_full = _stamp_capture_badge(resized_full, capture_id, window_title)
    return _encode_jpeg(resized_full, quality=84), _encode_jpeg(crop_raw, quality=88)


def annotate_underline_and_crop(
    img: Image.Image,
    rel_points: Sequence[Tuple[int, int]],
    max_width: int = MAX_FULL_WIDTH,
    crop_size: int = SMART_CROP_SIZE,
    capture_id: int = 0,
    window_title: str = "",
) -> Tuple[bytes, bytes]:
    """Render glowing neon underline/loop onto screenshot and return (full_jpeg, 400x400_crop_jpeg)."""
    base = img.convert("RGBA")
    if not rel_points:
        w, h = base.size
        return annotate_cursor_and_crop(
            base, w // 2, h // 2, max_width=max_width, crop_size=crop_size,
            capture_id=capture_id, window_title=window_title,
        )

    pts = [(int(x), int(y)) for x, y in rel_points]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    center_x = (min_x + max_x) // 2
    center_y = (min_y + max_y) // 2

    # Neon glow layer
    glow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    if len(pts) >= 2:
        gd.line(pts, fill=(0, 245, 255, 215), width=14, joint="curve")
    else:
        x0, y0 = pts[0]
        gd.ellipse([x0 - 12, y0 - 12, x0 + 12, y0 + 12], fill=(0, 245, 255, 215))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=6))

    # Crisp neon core stroke
    core = Image.new("RGBA", base.size, (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    if len(pts) >= 2:
        cd.line(pts, fill=(210, 255, 255, 255), width=5, joint="curve")

    annotated = Image.alpha_composite(Image.alpha_composite(base, glow), core)

    # Smart 2x crop around the underlined bounding box
    box_w = max_x - min_x
    box_h = max_y - min_y
    if box_w > 180 or box_h > 180:
        pad = 64
        span = max(box_w + pad * 2, box_h + pad * 2, 220)
        w, h = annotated.size
        left = max(0, min(w - span, center_x - span // 2))
        top = max(0, min(h - span, center_y - span // 2))
        right = min(w, left + span)
        bottom = min(h, top + span)
        crop_img = annotated.crop((left, top, right, bottom)).resize(
            (crop_size, crop_size), Image.Resampling.LANCZOS
        )
    else:
        crop_img = _extract_smart_2x_crop(annotated, center_x, center_y, crop_size=crop_size, zoom_factor=2.0)

    resized_full = _resize_full_screen(annotated, max_width=max_width)
    resized_full = _stamp_capture_badge(resized_full, capture_id, window_title)
    return _encode_jpeg(resized_full, quality=85), _encode_jpeg(crop_img, quality=88)


def get_physical_cursor_pos() -> Tuple[int, int]:
    """Return exact physical screen pixels (matches mss on 125%/150%/200% Windows DPI scaling)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            pt = wintypes.POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                return int(pt.x), int(pt.y)
        except Exception:
            pass
    try:
        if QCursor is not None:
            pos = QCursor.pos()
            return int(pos.x()), int(pos.y())
    except Exception:
        pass
    return 0, 0




def _active_window_title() -> str:
    if sys.platform != "win32":
        return ""
    try:
        import win32gui
        hwnd = win32gui.GetForegroundWindow()
        return (win32gui.GetWindowText(hwnd) or "").strip() if hwnd else ""
    except Exception:
        return ""


def capture_direct_screen(points: Optional[List[Tuple[int, int]]] = None) -> CaptureBundle:
    """Capture active monitor directly (no review popup) with cursor ring or Shift+Drag neon underline + 2x crop."""
    import mss

    with mss.mss() as sct:
        monitors = sct.monitors[1:] or [sct.monitors[0]]
        if points and len(points) >= 2:
            mid = points[len(points) // 2]
            ref_x, ref_y = int(mid[0]), int(mid[1])
        else:
            ref_x, ref_y = get_physical_cursor_pos()

        mon = monitors[0]
        for m in monitors:
            if m["left"] <= ref_x < m["left"] + m["width"] and m["top"] <= ref_y < m["top"] + m["height"]:
                mon = m
                break

        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.rgb)

    cid = _next_capture_id()
    title = _active_window_title()

    if points and len(points) >= 2:
        local_pts = [
            (max(0, min(img.width - 1, int(px) - mon["left"])),
             max(0, min(img.height - 1, int(py) - mon["top"])))
            for px, py in points
        ]
        full_jpeg, crop_jpeg = annotate_underline_and_crop(img, local_pts, capture_id=cid, window_title=title)
        mid_pt = local_pts[len(local_pts) // 2]
        return CaptureBundle(
            full_jpeg=full_jpeg,
            crop_jpeg=crop_jpeg,
            cursor_pos=mid_pt,
            mode="underline",
            capture_id=cid,
            window_title=title,
            captured_at=time.time(),
        )

    local_x = max(0, min(img.width - 1, ref_x - mon["left"]))
    local_y = max(0, min(img.height - 1, ref_y - mon["top"]))
    full_jpeg, crop_jpeg = annotate_cursor_and_crop(img, local_x, local_y, capture_id=cid, window_title=title)
    return CaptureBundle(
        full_jpeg=full_jpeg,
        crop_jpeg=crop_jpeg,
        cursor_pos=(local_x, local_y),
        mode="cursor",
        capture_id=cid,
        window_title=title,
        captured_at=time.time(),
    )


def parse_shortcut_combo(combo: str) -> Optional[Tuple[frozenset, str]]:
    """Parse a shortcut string like 'Ctrl+Shift+H' or 'Ctrl+Alt+Space' into (modifiers, key_name)."""
    raw = (combo or "").strip()
    if not raw:
        return None
    parts = [p.strip().lower() for p in raw.split("+") if p.strip()]
    if not parts:
        return None
    mods = set()
    main_key = ""
    mod_aliases = {
        "ctrl": "ctrl", "control": "ctrl",
        "shift": "shift",
        "alt": "alt",
    }
    for p in parts:
        if p in mod_aliases:
            mods.add(mod_aliases[p])
        else:
            main_key = p
    if not main_key or not mods:
        return None
    return frozenset(mods), main_key


def _pynput_key_name(key, keyboard_mod) -> str:
    """Normalize a pynput key event to lowercase key name ('a'..'z', '0'..'9', 'space', 'f1'..'f12')."""
    space_key = getattr(getattr(keyboard_mod, "Key", None), "space", None)
    if space_key is not None and key == space_key:
        return "space"
    vk = getattr(key, "vk", None)
    if isinstance(vk, int):
        if 65 <= vk <= 90:
            return chr(vk).lower()
        if 48 <= vk <= 57:
            return chr(vk)
        if vk == 32:
            return "space"
        if 112 <= vk <= 123:
            return f"f{vk - 111}"
    ch = getattr(key, "char", None)
    if isinstance(ch, str) and len(ch) == 1:
        code = ord(ch)
        if 1 <= code <= 26:  # Windows Ctrl+A..Z control characters
            return chr(code + 96)
        if ch.isalnum():
            return ch.lower()
    name = getattr(key, "name", "")
    return str(name).lower() if name else ""


class GlobalShiftDragHook(QObject):
    """Detects global customizable hotkeys + Shift+Drag anywhere on Windows via pynput."""

    emergency = Signal()
    voice_typing_triggered = Signal()
    typing_released = Signal()
    typing_cancel = Signal()
    typing_click = Signal(int,int)
    toggle_pet_triggered = Signal()
    toggle_voice_triggered = Signal()
    custom_shortcut_triggered = Signal(str)
    drag_started = Signal(int, int)
    drag_moved = Signal(int, int)
    drag_finished = Signal(object)  # list[tuple[int, int]] physical coords

    def __init__(self, parent=None):
        super().__init__(parent)
        self._shift_down = False
        self._tracking = False
        self._active_draw = False
        self._start_pos: Tuple[int, int] = (0, 0)
        self._points: List[Tuple[int, int]] = []
        self._lock = threading.Lock()
        self._kb_listener = None
        self._mouse_listener = None
        self.recording_shortcut = False
        self._builtin_bindings = {}
        self._custom_bindings = []
        self.configure_shortcuts({}, [])

    def configure_shortcuts(self, builtin_map: dict, custom_list: list) -> None:
        """Update active global shortcuts live (no restart needed)."""
        defaults = {
            "privacy_lock": "Ctrl+Shift+P",
            "voice_typing": "Ctrl+Shift+Space",
            "toggle_pet": "Ctrl+Shift+H",
            "toggle_voice": "Ctrl+Shift+V",
        }
        defaults.update({k: v for k, v in (builtin_map or {}).items() if v})
        parsed_builtin = {}
        for action_id, combo_str in defaults.items():
            parsed = parse_shortcut_combo(combo_str)
            if parsed is not None:
                parsed_builtin[action_id] = parsed
        parsed_custom = []
        for entry in (custom_list or []):
            if not isinstance(entry, dict):
                continue
            keys = str(entry.get("keys", "")).strip()
            cmd = str(entry.get("command", "")).strip()
            parsed = parse_shortcut_combo(keys)
            if parsed is not None and cmd:
                parsed_custom.append((parsed[0], parsed[1], cmd))
        with self._lock:
            self._builtin_bindings = parsed_builtin
            self._custom_bindings = parsed_custom

    def start(self) -> bool:
        try:
            from pynput import keyboard, mouse
        except ImportError:
            logger.warning("Global privacy and selection shortcuts unavailable.")
            return False

        modifiers = set()
        held_shortcuts = {}
        key_enum = getattr(keyboard, "Key", None)
        ctrl = {k for k in (getattr(key_enum, "ctrl", None), getattr(key_enum, "ctrl_l", None), getattr(key_enum, "ctrl_r", None)) if k is not None}
        shift = {k for k in (getattr(key_enum, "shift", None), getattr(key_enum, "shift_l", None), getattr(key_enum, "shift_r", None)) if k is not None}
        alt = {k for k in (getattr(key_enum, "alt", None), getattr(key_enum, "alt_l", None), getattr(key_enum, "alt_r", None), getattr(key_enum, "alt_gr", None)) if k is not None}

        last_fire: dict[str, float] = {}

        def _can_fire(tag: str) -> bool:
            now = time.monotonic()
            if now - last_fire.get(tag, 0.0) >= 0.45:
                last_fire[tag] = now
                return True
            return False

        typing_key = None

        def on_key_press(key):
            nonlocal typing_key
            if key == getattr(key_enum,"esc",None):
                self.typing_cancel.emit()
                return
            if typing_key is not None and _pynput_key_name(key, keyboard)==typing_key:
                return
            if key in ctrl | shift | alt:
                modifiers.add(key)
            if key in shift:
                with self._lock:
                    self._shift_down = True

            active_mods = set()
            if modifiers & ctrl:
                active_mods.add("ctrl")
            if modifiers & shift:
                active_mods.add("shift")
            if modifiers & alt:
                active_mods.add("alt")

            if active_mods and not self.recording_shortcut:
                kname = _pynput_key_name(key, keyboard)
                if kname:
                    with self._lock:
                        bmap = dict(self._builtin_bindings)
                        clist = list(self._custom_bindings)
                    active_fs = frozenset(active_mods)
                    if held_shortcuts.get(kname) == active_fs:
                        return
                    held_shortcuts[kname] = active_fs
                    if bmap.get("privacy_lock") == (active_fs, kname) and _can_fire("privacy_lock"):
                        self.emergency.emit()
                    elif bmap.get("voice_typing") == (active_fs, kname):
                        typing_key = kname
                        self.voice_typing_triggered.emit()
                    elif bmap.get("toggle_pet") == (active_fs, kname) and _can_fire("toggle_pet"):
                        self.toggle_pet_triggered.emit()
                    elif bmap.get("toggle_voice") == (active_fs, kname) and _can_fire("toggle_voice"):
                        self.toggle_voice_triggered.emit()
                    else:
                        for c_mods, c_key, c_cmd in clist:
                            if c_mods == active_fs and c_key == kname and _can_fire(f"custom:{c_cmd}"):
                                self.custom_shortcut_triggered.emit(c_cmd)
                                break

        def on_key_release(key):
            nonlocal typing_key
            if typing_key is not None and _pynput_key_name(key,keyboard)==typing_key:
                typing_key = None
                self.typing_released.emit()
            held_shortcuts.pop(_pynput_key_name(key, keyboard), None)
            modifiers.discard(key)
            if key in shift:
                with self._lock:
                    self._shift_down = bool(modifiers & shift)

        def on_click(x, y, button, pressed):
            if pressed:
                self.typing_click.emit(int(x),int(y))
            if button != mouse.Button.left:
                return
            ix, iy = int(x), int(y)
            with self._lock:
                if pressed and self._shift_down:
                    self._tracking = True
                    self._active_draw = False
                    self._start_pos = (ix, iy)
                    self._points = [(ix, iy)]
                elif not pressed and self._tracking:
                    self._tracking = False
                    if self._active_draw and len(self._points) >= 2:
                        pts_copy = list(self._points)
                        self._active_draw = False
                        self._points = []
                        self.drag_finished.emit(pts_copy)
                    else:
                        self._active_draw = False
                        self._points = []

        def on_move(x, y):
            ix, iy = int(x), int(y)
            with self._lock:
                if not self._tracking:
                    return
                if not self._active_draw:
                    dist = math.hypot(ix - self._start_pos[0], iy - self._start_pos[1])
                    if dist >= DRAG_THRESHOLD_PX:
                        self._active_draw = True
                        self.drag_started.emit(self._start_pos[0], self._start_pos[1])
                        self._points.append((ix, iy))
                        self.drag_moved.emit(ix, iy)
                else:
                    last_x, last_y = self._points[-1]
                    if math.hypot(ix - last_x, iy - last_y) >= 3:
                        self._points.append((ix, iy))
                        self.drag_moved.emit(ix, iy)

        self._kb_listener = keyboard.Listener(on_press=on_key_press, on_release=on_key_release)
        self._mouse_listener = mouse.Listener(on_click=on_click, on_move=on_move)
        self._kb_listener.daemon = True
        self._mouse_listener.daemon = True
        try:
            self._kb_listener.start()
            self._mouse_listener.start()
        except Exception:
            self.stop()
            logger.exception("Global shortcut startup failed")
            return False
        return True

    def stop(self) -> None:
        for listener in (self._kb_listener, self._mouse_listener):
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass
        self._kb_listener = None
        self._mouse_listener = None
        with self._lock:
            self._shift_down = self._tracking = False


class NeonUnderlineOverlay(QWidget):
    """DPI-accurate full-screen transparent Qt6 canvas drawing glowing neon ink with 1-second fade-out."""

    highlight_captured = Signal(object)  # physical points only

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._points: List[QPoint] = []
        self._opacity: float = 1.0
        self._virtual_offset = QPoint(0, 0)

        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(33)  # ~30 FPS smooth 1-second fade
        self._fade_timer.timeout.connect(self._step_fade)

    def _sync_geometry(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        geo = screens[0].geometry()
        for scr in screens[1:]:
            geo = geo.united(scr.geometry())
        self._virtual_offset = geo.topLeft()
        self.setGeometry(geo)

    def _current_logical_point(self, fallback_px: int, fallback_py: int) -> QPoint:
        """Sample Qt's native logical cursor pos so 125%/150%/200% Windows DPI scaling is 100% exact."""
        if QCursor is not None:
            lpos = QCursor.pos()
            return QPoint(lpos.x() - self._virtual_offset.x(), lpos.y() - self._virtual_offset.y())
        return QPoint(fallback_px - self._virtual_offset.x(), fallback_py - self._virtual_offset.y())

    def start_stroke(self, gx: int, gy: int) -> None:
        self._fade_timer.stop()
        self._sync_geometry()
        self._opacity = 1.0
        self._points = [self._current_logical_point(gx, gy)]
        self.show()
        self.raise_()
        self.update()

    def add_point(self, gx: int, gy: int) -> None:
        pt = self._current_logical_point(gx, gy)
        if not self._points or (pt - self._points[-1]).manhattanLength() >= 2:
            self._points.append(pt)
            self.update()

    def finish_stroke(self, physical_points: List[Tuple[int, int]]) -> None:
        self.hide()
        self._points.clear()
        self.highlight_captured.emit(physical_points)

    def _step_fade(self) -> None:
        self._opacity -= 0.035  # ~30 steps * 33ms ≈ 1.0 second
        if self._opacity <= 0.0:
            self._fade_timer.stop()
            self._points.clear()
            self.hide()
        else:
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if len(self._points) < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(max(0.0, min(1.0, self._opacity)))

        path = QPainterPath()
        path.moveTo(self._points[0])
        for pt in self._points[1:]:
            path.lineTo(pt)

        # Outer neon cyan glow
        for width, alpha in ((18, 45), (12, 95), (7, 175)):
            pen = QPen(QColor(0, 240, 255, alpha), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)

        # Bright white-cyan core
        core_pen = QPen(QColor(225, 255, 255, 255), 3)
        core_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        core_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(core_pen)
        painter.drawPath(path)
