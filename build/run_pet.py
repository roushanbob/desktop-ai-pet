"""Bundled Windows entry point. Never import from the working directory."""
import ctypes
import os
from pathlib import Path
import sys
import traceback

root = Path(__file__).resolve().parent
smoke = sys.argv[1:] == ["--smoke-test"]


def check():
    # Do not open an audio device, read settings or contact the cloud.
    import numpy as np
    import av, sounddevice, win32gui, win32crypt, pythoncom, soxr, edge_tts
    from google import genai
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    from src.voice_dsp import RenderReference, WebRtc, SpeechDetector

    app = QApplication.instance() or QApplication([])
    if QImage(str(root / "assets/pet_idle.webp")).isNull():
        raise RuntimeError("WebP decoder or pet image unavailable")
    ref = RenderReference()
    ref.feed(bytes(960))
    if len(WebRtc(ref).process(bytes(640))) != 640 or SpeechDetector()(np.zeros(512)) >= .5:
        raise RuntimeError("Voice self-test failed")
    av.filter.Filter("atempo")
    sounddevice.get_portaudio_version()
    # Exercise pipes and actual bundled OCR assets with a generated test image.
    from PIL import Image, ImageDraw, ImageFont
    from src import privacy, ocr_worker
    demo = Image.new("RGB", (900, 300), "white")
    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts" / "arial.ttf"), 36)
    ImageDraw.Draw(demo).text((45, 45), "Email: demo@example.org", font=font, fill="black")
    try:
        if privacy.local_scan(demo) < 1:
            raise RuntimeError("Bundled OCR check failed")
    finally:
        ocr_worker.close()
    app.quit()
    return 0


try:
    # _pth disables arbitrary site initialization and specifies the pywin32 paths.
    import pywin32_bootstrap
    if sys.argv[1:] == ["--ocr-worker"]:
        from src.ocr_worker import serve
        raise SystemExit(serve())
    from src.main import main
    if smoke:
        raise SystemExit(check())
    raise SystemExit(main())
except Exception:
    message = traceback.format_exc()
    if smoke:
        (root / "smoke-error.txt").write_text(message, encoding="utf-8")
    elif "--uninstall-cleanup" not in sys.argv and "--ocr-worker" not in sys.argv:
        ctypes.windll.user32.MessageBoxW(0, message[-1600:], "DesktopPetAI startup failed", 16)
    raise SystemExit(1)
