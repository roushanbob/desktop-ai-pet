"""Screen policy, Windows scope verification and in-memory image editing."""
import io
import os
import re
import sys
import time
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFilter

MODES = ("Balanced", "Ask Every Time", "Active Window Only", "Selected Area Only",
         "Full Screen", "Privacy Mode")
DEFAULT_BLOCK = ("whatsapp\ntelegram\n1password\nbitwarden\nkeepass\ndashlane\nlastpass\n"
                 "proton pass\npassword manager\nbanking\nnetbanking\nbank of\n"
                 "sbi online\nonlinesbi\nhdfc\nicici\naxis bank\npaytm\nphonepe")
PRIVATE = ("incognito", "inprivate", "private browsing", "private window", "private tab")


class Denied(Exception):
    pass


def scope(mode, gesture=False):
    if mode not in MODES or mode == "Privacy Mode":
        raise Denied("Screen sharing is off in Privacy settings.")
    if mode == "Ask Every Time":
        return "ask"
    if mode == "Active Window Only":
        return "window"
    if gesture or mode == "Selected Area Only":
        return "area"
    return "screen" if mode == "Full Screen" else "window"


@dataclass(frozen=True)
class Window:
    handle: int
    app: str
    title: str
    rect: tuple
    opaque: bool = True


def intersection(a, b):
    x, y, r, d = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (x, y, r, d) if x < r and y < d else None


def bounds(points):
    xs, ys = zip(*points)
    rect = min(xs), min(ys), max(xs), max(ys)
    if rect[2] - rect[0] < 8 or rect[3] - rect[1] < 8:
        raise Denied("Drag a rectangle at least 8 pixels wide and high.")
    return rect


def check_windows(windows, rect, rules, target=None):
    blocked = PRIVATE + tuple(line.strip().casefold() for line in rules.splitlines() if line.strip())
    if target is not None and target not in windows:
        raise Denied("The target window changed. Try again.")
    above = target is not None
    for win in windows:
        if win == target:
            above = False
        if not intersection(win.rect, rect):
            continue
        if not win.app or any(term in (win.app + " " + win.title).casefold() for term in blocked):
            raise Denied("A blocked or unidentified app overlaps this area. Minimize it first.")
        if above:
            raise Denied("Another window covers the target. Bring your app to the front.")


def remainder(rect, cover):
    """Parts of rect left uncovered by another rectangle."""
    hit = intersection(rect, cover)
    if hit is None:
        return [rect]
    x, y, r, d = rect
    a, b, c, e = hit
    return [p for p in ((x, y, r, b), (x, e, r, d), (x, b, a, e), (c, b, r, e)) if p[0] < p[2] and p[1] < p[3]]


def blocked_visible(wins, rect, rules):
    """True if any part of a blocked or private window can be seen inside rect."""
    terms = PRIVATE + tuple(line.strip().casefold() for line in rules.splitlines() if line.strip())
    visible = [rect]
    for win in wins:  # front to back
        if (any(term in (win.app + " " + win.title).casefold() for term in terms)
                and any(intersection(win.rect, part) for part in visible)):
            return True
        if win.opaque:
            visible = [p for part in visible for p in remainder(part, win.rect)]
    return False


_PID_NAME_CACHE = {}  # pid -> (name, monotonic_ts)
_OCR_ENGINE = None


def windows():
    """Visible external windows, front to back. No titles leave this module."""
    import ctypes
    from ctypes import wintypes
    import psutil
    import win32gui as gui
    import win32process
    result = []
    now = time.monotonic()
    if len(_PID_NAME_CACHE) > 256:
        _PID_NAME_CACHE.clear()
    def visit(hwnd, _):
        if not gui.IsWindowVisible(hwnd) or gui.IsIconic(hwnd):
            return True
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid == os.getpid() or gui.GetClassName(hwnd) in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return True
        attr = ctypes.windll.dwmapi.DwmGetWindowAttribute
        cloaked = wintypes.DWORD()
        handle = wintypes.HWND(hwnd)
        if attr(handle, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 and cloaked.value:
            return True
        frame = wintypes.RECT()
        if attr(handle, 9, ctypes.byref(frame), ctypes.sizeof(frame)) == 0:
            rect = frame.left, frame.top, frame.right, frame.bottom
        else:
            rect = gui.GetWindowRect(hwnd)
        if rect[2] <= rect[0] or rect[3] <= rect[1]:
            return True
        cached = _PID_NAME_CACHE.get(pid)
        if cached is not None and (now - cached[1]) < 5.0:
            app = cached[0]
        else:
            try:
                app = psutil.Process(pid).name()
            except psutil.Error:
                app = ""
            _PID_NAME_CACHE[pid] = (app, now)
        result.append(Window(hwnd, app, gui.GetWindowText(hwnd), rect,
                             not gui.GetWindowLong(hwnd, -20) & 0x80020))  # layered or click-through
        return True
    gui.EnumWindows(visit, None)
    return result


def capture(kind, points, rules):
    if sys.platform != "win32":
        raise Denied("Verified capture requires Windows.")
    import mss
    import win32gui
    from src.screen_overlay import get_physical_cursor_pos
    with mss.mss() as screen:
        monitors = [(m['left'], m['top'], m['left'] + m['width'], m['top'] + m['height'])
                    for m in screen.monitors[1:]]
        wins = windows()
        target = None
        if kind == "window":
            hwnd = win32gui.GetForegroundWindow()
            target = next((w for w in wins if w.handle == hwnd), None)
            if target is None:
                raise Denied("Activate the intended app and try again. No window was verified.")
            rect = intersection(target.rect, (min(m[0] for m in monitors), min(m[1] for m in monitors),
                                               max(m[2] for m in monitors), max(m[3] for m in monitors)))
        elif kind == "area":
            rect = bounds(points)
            if not any(intersection(rect, m) == rect for m in monitors):
                raise Denied("Keep the selection on one display.")
        elif kind == "screen":
            x, y = get_physical_cursor_pos()
            rect = next((m for m in monitors if m[0] <= x < m[2] and m[1] <= y < m[3]), None)
        else:
            raise Denied("Invalid sharing scope.")
        if not rect:
            raise Denied("No visible capture area.")
        check_windows(wins, rect, rules, target)
        shot = screen.grab(rect)
        check_windows(windows(), rect, rules, target)
        if target and win32gui.GetForegroundWindow() != target.handle:
            raise Denied("Window focus changed. Try again.")
        return Image.frombytes("RGB", shot.size, shot.rgb)


SENSITIVE = re.compile(
    r"(?i)(?:pass\s*word|passwd|passcode|one.time|otp\b|verification code|cvv|pin\b|"
    r"api[ _-]?key|secret|bearer|token|aadha+a?r|aadhar|pan card|credit card|debit card|"
    r"•••|\*{3,}|[\w.+-]+\s*@\s*[\w.-]+|AIza[\w-]{12,}|sk-[\w-]{12,}|"
    r"\b[A-Z]{5}\s*\d{4}\s*[A-Z]\b|(?:\d[\s.()+-]*){4,}|[a-z0-9_-]{32,})"
)


def _sensitive_rows(height, entries):
    spans = []
    for points, text, *_ in entries:
        if SENSITIVE.search(text):
            _, ys = zip(*points)
            spans.append((max(0, int(min(ys))-5), min(height-1, int(max(ys))+5)))
    return spans


def _mask_rows(image, rows):
    draw = ImageDraw.Draw(image)
    for top, bottom in rows:
        draw.rectangle((0, top, image.width-1, bottom), fill="black")
    return len(rows)


def mask_lines(image, entries):
    return _mask_rows(image, _sensitive_rows(image.height, entries))


def _get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE
    try:
        from rapidocr import RapidOCR
        _OCR_ENGINE = ("v3", RapidOCR(params={
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }))
    except ImportError:
        from rapidocr_onnxruntime import RapidOCR
        _OCR_ENGINE = ("v2", RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1))
    return _OCR_ENGINE


def sensitive_rows(image):
    import numpy as np
    kind, engine = _get_ocr_engine()
    if kind == "v3":
        result = engine(np.asarray(image), use_cls=False)
        boxes = getattr(result, "boxes", None)
        txts = getattr(result, "txts", None)
        if boxes is None or txts is None or len(txts) == 0:
            raise ValueError("No readable text")
        lines = [(box, txt) for box, txt in zip(boxes, txts)]
    else:
        lines, _ = engine(np.asarray(image), use_cls=False)
        if not lines:
            raise ValueError("No readable text")
    return _sensitive_rows(image.height, lines)


def local_scan(image):
    from src.ocr_worker import scan_rows
    return _mask_rows(image, scan_rows(image))


def edit(image, rect, mode):
    if mode == "Crop":
        return image.crop(rect)
    if mode == "Blur":
        image.paste(image.crop(rect).filter(ImageFilter.GaussianBlur(16)), rect)
    elif mode == "Redact":
        image.paste("black", rect)
    return image


def approved(image, kind):
    from src.screen_overlay import CaptureBundle, _next_capture_id
    buf = io.BytesIO()
    image.convert("RGB").save(buf, "JPEG", quality=92, subsampling=0)
    return CaptureBundle(buf.getvalue(), b"", (0, 0), kind, _next_capture_id(), "", time.time())
