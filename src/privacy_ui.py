"""Explicit local screen review. Editing uses only the in-memory preview."""
import sys
import math
import threading
from PySide6.QtCore import Qt, QRect, Signal, QEventLoop, QTimer
from PySide6.QtGui import QImage, QPixmap, QCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton,
    QRubberBand, QVBoxLayout, QMessageBox, QInputDialog, QScrollArea, QWidget
)
from src import privacy
from src.screen_overlay import get_physical_cursor_pos


class Selector(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        display = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        self.setGeometry(display.geometry())
        self.setStyleSheet("background:#08162b;color:white")
        self.setWindowOpacity(.30)
        self.setCursor(Qt.CrossCursor)
        self.band = QRubberBand(QRubberBand.Rectangle, self)
        self.points = []
        title = QLabel("Drag to select an area    •    Esc to cancel", self)
        title.move(20, 20)
        title.adjustSize()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            self.reject()
            return
        self.start = event.position().toPoint()
        self.points = [get_physical_cursor_pos()]
        self.band.setGeometry(QRect(self.start, self.start))
        self.band.show()

    def mouseMoveEvent(self, event):
        if self.points:
            self.band.setGeometry(QRect(self.start, event.position().toPoint()).normalized())

    def mouseReleaseEvent(self, event):
        if self.points:
            self.points.append(get_physical_cursor_pos())
            self.accept()


class Canvas(QLabel):
    changed = Signal()

    def __init__(self, image):
        super().__init__()
        self.image = image
        self.rect_px = None
        self.band = QRubberBand(QRubberBand.Rectangle, self)
        self.setCursor(Qt.CrossCursor)
        self.zoom = False
        self.start = None

    def display(self, zoom=False):
        self.zoom = zoom
        img = self.image.convert("RGB")
        data = img.tobytes()
        frame = QImage(data, img.width, img.height, img.width*3, QImage.Format_RGB888)
        pix = QPixmap.fromImage(frame)
        if not zoom:
            pix = pix.scaled(min(780, img.width), min(390, img.height),
                             Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.setFixedSize(pix.size())
        self.setPixmap(pix)
        self.band.hide()
        self.rect_px = None
        self.changed.emit()

    def mousePressEvent(self, event):
        self.start = event.position().toPoint()
        self.rect_px = None
        self.changed.emit()
        self.band.setGeometry(QRect(self.start, self.start))
        self.band.show()

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.band.setGeometry(QRect(self.start, event.position().toPoint()).normalized().intersected(self.rect()))

    def mouseReleaseEvent(self, event):
        self.mouseMoveEvent(event)
        self.start = None
        r = self.band.geometry()
        sx, sy = self.image.width/self.width(), self.image.height/self.height()
        self.rect_px = (int(r.x()*sx), int(r.y()*sy), min(self.image.width, math.ceil((r.x()+r.width())*sx)),
                        min(self.image.height, math.ceil((r.y()+r.height())*sy))) if r.width()>2 and r.height()>2 else None
        self.changed.emit()


class Review(QDialog):
    scanned = Signal(object, str)

    def __init__(self, image, scope, voice=False):
        super().__init__()
        self.setWindowTitle("Review before sharing")
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.setStyleSheet("""
            QDialog, QScrollArea, QWidget#toolbar { background:#0b1423; color:#eff6ff }
            QLabel, QCheckBox { color:#e2e8f0; font-size:13px }
            QPushButton { background:#21324a; color:white; border-radius:6px; padding:9px 14px }
            QPushButton:hover { background:#334968 }
            QPushButton#send { background:#0369a1 }
            QPushButton:disabled, QPushButton#send:disabled { background:#172338; color:#70829b }
        """)
        self.resize(840, 590)
        self.kind = scope
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        label = {"window":"Active window", "area":"Selected area", "screen":"Full display"}[scope]
        header = QLabel(f"<b>{label}</b>    •    Drag over the preview, then crop, blur or redact.")
        layout.addWidget(header)
        self.status = QLabel("Scanning locally for sensitive text…")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#facc15")
        layout.addWidget(self.status)
        scroll = QScrollArea()
        scroll.setAlignment(Qt.AlignCenter)
        self.canvas = Canvas(image)
        scroll.setWidget(self.canvas)
        layout.addWidget(scroll, 1)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.editors = []
        for name in ("Crop", "Blur", "Redact"):
            button = QPushButton(name)
            button.clicked.connect(lambda _, op=name: self.apply(op))
            self.editors.append(button)
            tools.addWidget(button)
        self.zoom = QPushButton("Actual size")
        self.zoom.setCheckable(True)
        self.zoom.toggled.connect(self.canvas.display)
        self.zoom.toggled.connect(lambda on: self.zoom.setText("Fit image" if on else "Actual size"))
        self.zoom.setEnabled(False)
        tools.addWidget(self.zoom)
        tools.addStretch()
        tools.addWidget(QLabel("Use Redact for secrets. Blur can be reversible."))
        self.confirm = QCheckBox("I checked this image for private details.")
        layout.addWidget(self.confirm)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        buttons.addWidget(QLabel("Only the edited image goes to Gemini." + (" Voice will use the mic." if voice else "")))
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.send = QPushButton("Send + voice" if voice else "Send to Gemini")
        self.send.setObjectName("send")
        self.send.clicked.connect(self.accept)
        buttons.addWidget(self.send)
        for btn in self.findChildren(QPushButton):
            btn.setAutoDefault(False)
        self.confirm.setEnabled(False)
        self.confirm.toggled.connect(self.send.setEnabled)
        self.send.setEnabled(False)
        self.canvas.changed.connect(self.changed)
        self.changed()
        self.scanned.connect(self.ready)

    def scan(self, enabled):
        if not enabled:
            self.ready(self.canvas.image, "Auto-redaction is off. Check every detail manually.")
            return
        source = self.canvas.image
        def worker():
            try:
                count = privacy.local_scan(source)
                msg = f"Masked {count} matching text regions locally. Detection can miss details."
            except Exception:
                msg = "OCR unavailable or no readable text. Check and redact manually before sharing."
            try:
                self.scanned.emit(source, msg)
            except RuntimeError:
                pass
        threading.Thread(target=worker, name="LocalRedaction", daemon=True).start()

    def ready(self, image, message):
        if self.canvas.image is None:
            return
        self.status.setText(message)
        self.canvas.image = image
        self.canvas.display()
        self.confirm.setEnabled(True)
        self.zoom.setEnabled(True)

    def changed(self):
        self.confirm.setChecked(False)
        self.confirm.setEnabled(self.canvas.rect_px is None and self.zoom.isEnabled())
        for b in self.editors:
            b.setEnabled(self.canvas.rect_px is not None)

    def apply(self, name):
        self.canvas.image = privacy.edit(self.canvas.image, self.canvas.rect_px, name)
        self.canvas.display(self.zoom.isChecked())


def request_image(owner, points=None, voice=False):
    settings = owner._settings
    kind = privacy.scope(settings.screen_mode, points is not None)
    if kind == "ask":
        options = ["Selected area", "Active window", "Full screen"]
        choice, ok = QInputDialog.getItem(None, "Screen permission", "Choose what to preview", options, 0, False)
        if not ok or owner._locked:
            return
        kind = ("area", "window", "screen")[options.index(choice)]
    if kind == "screen":
        ok = QMessageBox.question(None, "Full screen", "Capture the entire display under your pointer for review?",
                                  QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ok != QMessageBox.Yes or owner._locked:
            return
    if kind == "area" and not points:
        selector = Selector()
        if not selector.exec() or owner._locked:
            return
        points = selector.points
    if kind == "window":
        owner._pet.show_bubble("Focus target window • 3 seconds", 2800)
        loop = QEventLoop()
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
    if owner._locked:
        return
    owner._pet.hide()
    try:
        # Wait for the compositor to remove the picker and chat from the desktop.
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.dwmapi.DwmFlush()
        image = privacy.capture(kind, points, settings.blocked_apps)
    finally:
        owner._pet.show()
    if owner._locked:
        return
    review = Review(image, kind, voice)
    review.scan(settings.auto_redact)
    try:
        if review.exec() and review.confirm.isChecked() and not owner._locked:
            return privacy.approved(review.canvas.image, kind)
    finally:
        review.canvas.clear()
        review.canvas.image = None
        review.deleteLater()


def review_highlight(owner, bundle):
    """Review the existing crop, never re-capture or send the unedited second image."""
    import io
    from PIL import Image
    kind = "area" if bundle.crop_jpeg else "screen"
    with Image.open(io.BytesIO(bundle.crop_jpeg or bundle.full_jpeg)) as original:
        image = original.convert("RGB")
    review = Review(image, kind, voice=owner._settings.highlight_followup_mic)
    try:
        review.scan(owner._settings.auto_redact)
        if review.exec() and review.confirm.isChecked() and not owner._locked:
            return privacy.approved(review.canvas.image, kind)
    finally:
        review.canvas.clear()
        review.canvas.image = None
        review.deleteLater()
