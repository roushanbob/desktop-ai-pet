"""Private OCR subprocess. Frames stay in memory, replies contain row indices only."""
import atexit
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading

_HEADER = struct.Struct("<II")
_IDLE_SECONDS = 25
_lock = threading.Lock()
_process = None
_expiry = None
_MAX_PIXELS = 64 * 1024 * 1024


def _command():
    if Path(sys.executable).name.lower() == "desktoppetai.exe":
        return [sys.executable, "--ocr-worker"]
    return [sys.executable, "-B", "-m", "src.ocr_worker"]


def _stop_locked():
    global _process, _expiry
    if _expiry:
        _expiry.cancel()
        _expiry = None
    child, _process = _process, None
    if child is None:
        return
    try:
        child.stdin.close()
    except OSError:
        pass
    try:
        child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
    finally:
        child.stdout.close()


def _expire():
    with _lock:
        if _expiry is threading.current_thread():
            _stop_locked()


def close():
    # Do not block Qt on an in-flight scan during shutdown. Closing the
    # parent's pipe on process exit also wakes the child from its read.
    if _lock.acquire(blocking=False):
        try:
            _stop_locked()
        finally:
            _lock.release()


def scan_rows(image):
    global _process, _expiry
    w, h = image.size
    if not w or not h or w*h > _MAX_PIXELS:
        raise ValueError("Image exceeds local scan size")
    with _lock:
        if _expiry:
            _expiry.cancel()
            _expiry = None
        if _process is None or _process.poll() is not None:
            _stop_locked()
            env = os.environ.copy()
            for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS",
                      "PYTHONHOME", "PYTHONPATH"):
                env.pop(k, None)
            _process = subprocess.Popen(
                _command(), cwd=Path(__file__).resolve().parents[1], env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        child = _process
        # A stuck native OCR engine must not block future previews forever.
        watchdog = threading.Timer(45, child.kill)
        watchdog.daemon = True
        watchdog.start()
        try:
            child.stdin.write(_HEADER.pack(w, h))
            rgb = image if image.mode == "RGB" else image.convert("RGB")
            # Stream strips to avoid another full-screen byte copy in the UI.
            for top in range(0, h, 256):
                child.stdin.write(rgb.crop((0, top, w, min(top + 256, h))).tobytes())
            child.stdin.flush()
            rows = json.loads(child.stdout.readline(1024 * 1024))
            if not isinstance(rows, list) or not all(
                type(a) is int and type(b) is int and 0 <= a <= b < h for a, b in rows
            ):
                raise ValueError("OCR unavailable")
        except Exception:
            _stop_locked()
            raise
        finally:
            watchdog.cancel()
        _expiry = threading.Timer(_IDLE_SECONDS, _expire)
        _expiry.daemon = True
        _expiry.start()
        return rows


def serve():
    from src.performance import limit_worker_threads
    limit_worker_threads()
    from PIL import Image
    from src.privacy import sensitive_rows
    incoming, outgoing = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr
    while True:
        header = incoming.read(_HEADER.size)
        if not header:
            return 0
        w, h = _HEADER.unpack(header)
        if not w or not h or w*h > _MAX_PIXELS:
            return 1
        try:
            with Image.new("RGB", (w, h)) as image:
                for top in range(0, h, 256):
                    height = min(256, h - top)
                    part = incoming.read(3*w*height)
                    if len(part) != 3*w*height:
                        return 1
                    image.paste(Image.frombytes("RGB", (w, height), part), (0, top))
                del part
                rows = sensitive_rows(image)
        except Exception:
            rows = None
        outgoing.write(json.dumps(rows).encode("ascii") + b"\n")
        outgoing.flush()


atexit.register(close)


if __name__ == "__main__":
    raise SystemExit(serve())
