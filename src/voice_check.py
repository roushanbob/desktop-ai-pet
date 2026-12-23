"""Opt-in hardware check. Only a generated card and the microphone go to Live."""
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout
from PySide6.QtCore import QTimer

from src.compat import samples
from src.gemini_live import GeminiLiveManager
from src.screen_overlay import CaptureBundle


class VoiceCheck(QDialog):
    def __init__(self, settings, parent):
        super().__init__(parent)
        self.setWindowTitle("Live voice check")
        self.setMinimumWidth(430)
        self.live = GeminiLiveManager(settings, self)
        layout = QVBoxLayout(self)
        notice = QLabel(
            "Start sends your microphone and a generated blue image to Gemini for up to "
            "60 seconds. It uses API quota. Your desktop stays private."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        card = QLabel()
        card.setFixedHeight(52)
        card.setStyleSheet("background: blue; border-radius: 8px")
        layout.addWidget(card)
        layout.addWidget(QLabel(
            "1. Ask ‘Image ka colour kya hai? Hindi mein batao.’\n"
            "2. Listen for blue or neela. Ask it to count slowly to ten.\n"
            "3. Interrupt with ‘Ruko, ab English mein bolo.’"
        ))
        self.status = QLabel("Ready")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.evidence = QLabel("Waiting for speech")
        layout.addWidget(self.evidence)
        self.seen = set()
        self.start_btn = QPushButton("Start microphone test")
        self.start_btn.setObjectName("PrimaryBtn")
        self.start_btn.setAutoDefault(False)
        self.start_btn.clicked.connect(self.start)
        layout.addWidget(self.start_btn)
        close = QPushButton("Stop and close")
        close.setObjectName("SecondaryBtn")
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.live.status_message.connect(self.status.setText)
        self.live.error_occurred.connect(self.status.setText)
        self.live.user_transcript.connect(self.heard)
        self.live.state_changed.connect(self.state)
        self.live.interrupted.connect(self.barge_in)
        self.live.quota_exhausted.connect(self.unavailable)
        self.limit = QTimer(self)
        self.limit.setSingleShot(True)
        self.limit.timeout.connect(self.reject)

    def start(self):
        self.start_btn.setEnabled(False)
        self.status.setText("Detecting models…")
        image, _ = samples()
        self.limit.start(60000)
        self.live.start_session(CaptureBundle(image, image, (64, 64), "screen", 1),
                                "Wait for the user's spoken question.")

    def mark(self, label):
        self.seen.add(label)
        self.evidence.setText(" • ".join(sorted(self.seen)))

    def heard(self, text):
        if text.strip():
            self.mark("Speech recognized")

    def state(self, state):
        if state == "speaking":
            self.mark("Audio received")

    def barge_in(self):
        self.mark("Interruption detected")

    def unavailable(self, *_):
        self.status.setText("Live unavailable. See Test API for details.")

    def done(self, result):
        self.limit.stop()
        self.live.stop_session(wait=True)
        super().done(result)
