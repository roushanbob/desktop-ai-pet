"""Premium floating glassmorphic chat popup with native rounded Qt message bubble widgets & quick actions."""

from __future__ import annotations

import html
from src.memory import command
from src import speech_text
import re
from datetime import datetime
from typing import Optional

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.config import get_resource_path


QUICK_ACTIONS = [
    ("✦ Explain Screen", "Explain what is currently on my screen clearly and concisely."),
    ("✦ Summarize", "Summarize the key points visible on my screen in clear bullet points."),
    ("→ Next Step", "Look at my screen and tell me the exact next step I should take."),
    ("⚡ Fix Error", "Identify any error or problem visible on my screen and explain how to fix it step by step."),
]


_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")


def _md_to_html(text: str) -> str:
    """Convert lightweight Markdown (**bold**, `code`, newlines) to crisp rich-text HTML."""
    escaped = html.escape(text)
    escaped = _BOLD_RE.sub(r"<b>\1</b>", escaped)
    escaped = _CODE_RE.sub(
        r"<span style='background-color:#202534; color:#A5B4FC; padding:1px 5px; border-radius:4px; "
        r"font-family:Consolas, monospace;'>\1</span>",
        escaped,
    )
    return escaped.replace("\n", "<br>")


class _MessageBubble(QFrame):
    """True native Qt rounded chat bubble (no QTextEdit table hacks)."""

    def __init__(self, sender: str, text: str, role: str, parent=None):
        super().__init__(parent)
        self._role = role  # "user" | "assistant" | "system"
        self._raw_text = text

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(4)

        ts = datetime.now().strftime("%H:%M")

        if role == "user":
            self.setStyleSheet(
                """
                _MessageBubble {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #5B53F6, stop:1 #4338CA);
                    border: 1px solid #7C74FF;
                    border-radius: 14px;
                    border-bottom-right-radius: 4px;
                }
                """
            )
            self._body = QLabel(_md_to_html(text), self)
            self._body.setWordWrap(True)
            self._body.setTextFormat(Qt.TextFormat.RichText)
            self._body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._body.setStyleSheet("color: #FFFFFF; font-size: 12.5px; background: transparent;")
            lay.addWidget(self._body)

            meta = QLabel(f"You · {ts}", self)
            meta.setAlignment(Qt.AlignmentFlag.AlignRight)
            meta.setStyleSheet("color: rgba(224, 231, 255, 200); font-size: 9.5px; background: transparent;")
            lay.addWidget(meta)

        elif role == "assistant":
            self.setStyleSheet(
                """
                _MessageBubble {
                    background-color: #161A24;
                    border: 1px solid #262C3D;
                    border-radius: 14px;
                    border-bottom-left-radius: 4px;
                }
                """
            )
            hdr = QLabel(f"{sender} · {ts}", self)
            hdr.setTextFormat(Qt.TextFormat.PlainText)
            hdr.setStyleSheet("color: #818CF8; font-size: 10.5px; font-weight: 600; background: transparent;")
            lay.addWidget(hdr)

            self._body = QLabel(_md_to_html(text), self)
            self._body.setWordWrap(True)
            self._body.setTextFormat(Qt.TextFormat.RichText)
            self._body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._body.setStyleSheet("color: #F1F5F9; font-size: 12.5px; line-height: 1.45; background: transparent;")
            lay.addWidget(self._body)

        else:
            self.setStyleSheet(
                """
                _MessageBubble {
                    background-color: #131620;
                    border: 1px solid #232838;
                    border-radius: 10px;
                }
                """
            )
            self._body = QLabel(text, self)
            self._body.setTextFormat(Qt.TextFormat.PlainText)
            self._body.setWordWrap(True)
            self._body.setStyleSheet("color: #94A3B8; font-size: 11px; background: transparent;")
            lay.addWidget(self._body)

    def append_chunk(self, chunk: str) -> None:
        self._raw_text += chunk
        self._body.setText(_md_to_html(self._raw_text))


class ChatPopup(QWidget):
    """Sleek modern floating chat popup anchored beside the desktop pet."""

    send_text_requested = Signal(str, bool)  # (prompt, include_screen)
    voice_toggle_requested = Signal()
    settings_requested = Signal()
    clear_history_requested = Signal()
    highlight_requested = Signal()
    screen_vision_toggled = Signal(bool)

    def __init__(self, pet_name: str = "Chotu", include_screen_default: bool = False, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(436, 580)

        self._pet_name = pet_name
        self._include_screen = include_screen_default
        self._active_stream_bubble: Optional[_MessageBubble] = None
        self.voice_language = "Auto"
        self._voice_state = "idle"
        self._text_busy = False
        self._voice_user = self._voice_answer = None
        self._voice_input = self._voice_output = ""
        self._low_turn = self._low_bubble = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        card = QFrame(self)
        card.setObjectName("ChatCard")

        card.setStyleSheet(
            """
            #ChatCard {
                background-color: #0C0E14;
                border: 1px solid #282E40;
                border-radius: 16px;
            }
            QFrame#HeaderBar {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #121622, stop:1 #161A28);
                border-top-left-radius: 15px;
                border-top-right-radius: 15px;
                border-bottom: 1px solid #23293A;
            }
            QFrame#ComposerBox {
                background-color: #131722;
                border: 1px solid #283044;
                border-radius: 13px;
            }
            QScrollArea#ChatScroll {
                background-color: #0A0C11;
                border: 1px solid #1E2332;
                border-radius: 13px;
            }
            QWidget#ChatScrollContent {
                background-color: transparent;
            }
            QLabel {
                color: #F1F5F9;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
            }
            QLabel#PetTitle {
                font-size: 14px;
                font-weight: 700;
                color: #F8FAFC;
            }
            QPushButton#IconBtn {
                background-color: transparent;
                color: #94A3B8;
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 5px 8px;
                font-size: 12.5px;
                font-weight: 600;
            }
            QPushButton#IconBtn:hover {
                background-color: #1F2536;
                color: #F8FAFC;
            }
            QPushButton#VoiceBtn {
                background-color: #1A1F2E;
                color: #E2E8F0;
                border: 1px solid #2D354A;
                border-radius: 12px;
                padding: 5px 13px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton#VoiceBtn:hover {
                border-color: #6366F1;
                background-color: #232844;
                color: #FFFFFF;
            }
            QPushButton#VoiceBtnActive {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #10B981, stop:1 #059669);
                color: #022C22;
                border: none;
                border-radius: 12px;
                padding: 5px 13px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton#QuickBtn {
                background-color: #131722;
                color: #CBD5E1;
                border: 1px solid #23293A;
                border-radius: 10px;
                padding: 8px 10px;
                text-align: left;
                font-size: 11px;
                font-weight: 500;
            }
            QPushButton#QuickBtn:hover {
                background-color: #1C2233;
                border-color: #6366F1;
                color: #F8FAFC;
            }
            QPushButton#ScreenPill {
                background-color: #131722;
                color: #94A3B8;
                border: 1px solid #252C3F;
                border-radius: 10px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 500;
            }
            QPushButton#ScreenPill:checked {
                background-color: #1E2440;
                color: #C7D2FE;
                border-color: #6366F1;
            }
            QPushButton#SendBtn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366F1, stop:1 #4F46E5);
                color: #FFFFFF;
                border: none;
                border-radius: 10px;
                padding: 7px 16px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton#SendBtn:hover {
                background-color: #4F46E5;
            }
            QPushButton#SendBtn:disabled {
                background-color: #232732;
                color: #6B7280;
            }
            QLineEdit {
                background-color: transparent;
                color: #F9FAFB;
                border: none;
                padding: 6px 4px;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
                font-size: 12.5px;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
                margin: 4px 2px 4px 0;
            }
            QScrollBar::handle:vertical {
                background: #2E3340;
                border-radius: 3px;
                min-height: 24px;
            }
            QScrollBar::handle:vertical:hover {
                background: #434A5C;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            """
        )

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 12)
        card_layout.setSpacing(10)

        # Header Bar
        header_frame = QFrame(card)
        header_frame.setObjectName("HeaderBar")
        header = QHBoxLayout(header_frame)
        header.setContentsMargins(14, 11, 10, 11)
        header.setSpacing(10)

        avatar_lbl = QLabel(header_frame)
        avatar_lbl.setFixedSize(36, 36)
        avatar_path = get_resource_path("assets/pet_avatar.png")
        if avatar_path.exists():
            pix = QPixmap(str(avatar_path)).scaled(
                36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            avatar_lbl.setPixmap(pix)
        self.avatar = avatar_lbl
        header.addWidget(avatar_lbl)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(3)
        self._title_label = QLabel(f"{pet_name} AI", header_frame)
        self._title_label.setObjectName("PetTitle")
        self._status_pill = QLabel("● Ready", header_frame)
        title_col.addWidget(self._title_label)
        title_col.addWidget(self._status_pill, alignment=Qt.AlignmentFlag.AlignLeft)
        header.addLayout(title_col)
        header.addStretch(1)

        self._voice_btn = QPushButton("🎙 Voice", header_frame)
        self._voice_btn.setObjectName("VoiceBtn")
        self._voice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_btn.clicked.connect(self.voice_toggle_requested.emit)
        header.addWidget(self._voice_btn)

        clear_btn = QPushButton("🗑", header_frame)
        clear_btn.setObjectName("IconBtn")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setToolTip("Clear conversation")
        clear_btn.clicked.connect(self._on_clear_clicked)
        header.addWidget(clear_btn)

        settings_btn = QPushButton("⚙", header_frame)
        settings_btn.setObjectName("IconBtn")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setToolTip("Settings")
        settings_btn.clicked.connect(self.settings_requested.emit)
        header.addWidget(settings_btn)

        close_btn = QPushButton("✕", header_frame)
        close_btn.setObjectName("IconBtn")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("Hide chat")
        close_btn.clicked.connect(self.hide)
        header.addWidget(close_btn)

        card_layout.addWidget(header_frame)
        self._meter = QLabel()
        self._meter.setStyleSheet("color:#9BC9CD; font-size:11px; padding:2px 14px;")
        self._meter.setAccessibleName("Microphone signal and dropped packets")
        self._meter.hide()
        card_layout.addWidget(self._meter)

        # Body container
        body = QVBoxLayout()
        body.setContentsMargins(14, 0, 14, 0)
        body.setSpacing(10)

        # 2x2 Quick Actions
        qa_grid = QGridLayout()
        qa_grid.setSpacing(7)
        for idx, (label, prompt) in enumerate(QUICK_ACTIONS):
            btn = QPushButton(label, card)
            btn.setObjectName("QuickBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _checked=False, p=prompt, lbl=label: self._trigger_quick_action(lbl, p)
            )
            qa_grid.addWidget(btn, idx // 2, idx % 2)
        body.addLayout(qa_grid)
        # Native ScrollArea for true rounded chat bubbles
        self._scroll = QScrollArea(card)
        self._scroll.setObjectName("ChatScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._msg_container = QWidget()
        self._msg_container.setObjectName("ChatScrollContent")
        self._msg_layout = QVBoxLayout(self._msg_container)
        self._msg_layout.setContentsMargins(10, 10, 10, 10)
        self._msg_layout.setSpacing(9)
        self._msg_layout.addStretch(1)

        self._empty_hint = QLabel(
            "Ask anything, set a reminder, or control Wi-Fi, Volume & YouTube.\nClick Voice above or click the pet to talk hands-free.",
            self._msg_container,
        )
        self._empty_hint.setWordWrap(True)
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint.setStyleSheet("color: #7D8597; font-size: 11.5px; padding: 28px 16px; line-height: 1.5;")
        self._msg_layout.insertWidget(0, self._empty_hint)

        self._scroll.setWidget(self._msg_container)
        body.addWidget(self._scroll, stretch=1)

        # Controls Row
        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(2, 0, 2, 0)
        ctrl_row.setSpacing(6)
        self._screen_btn = QPushButton("Screen Vision", card)
        self._screen_btn.setObjectName("ScreenPill")
        self._screen_btn.setCheckable(True)
        self._screen_btn.setChecked(include_screen_default)
        self._screen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._screen_btn.toggled.connect(self._on_screen_toggled)
        self._on_screen_toggled(include_screen_default)
        ctrl_row.addWidget(self._screen_btn)

        self._highlight_btn = QPushButton("✦ Highlight", card)
        self._highlight_btn.setObjectName("ScreenPill")
        self._highlight_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._highlight_btn.setToolTip("Underline or highlight anything on screen directly (or use Shift + Drag)")
        self._highlight_btn.clicked.connect(self.highlight_requested.emit)
        ctrl_row.addWidget(self._highlight_btn)
        ctrl_row.addStretch(1)

        tip = QLabel("Shift + Drag to Underline", card)
        tip.setStyleSheet("color: #6E7485; font-size: 10.5px; font-weight: 500;")
        ctrl_row.addWidget(tip)
        body.addLayout(ctrl_row)

        # Composer Box
        composer = QFrame(card)
        composer.setObjectName("ComposerBox")
        comp_row = QHBoxLayout(composer)
        comp_row.setContentsMargins(10, 6, 7, 6)
        comp_row.setSpacing(6)

        self._input = QLineEdit(composer)
        self._input.setPlaceholderText("Ask anything, set a reminder, or type /features...")
        self._input.returnPressed.connect(self._on_send_clicked)
        comp_row.addWidget(self._input, stretch=1)

        self._send_btn = QPushButton("Send", composer)
        self._send_btn.setObjectName("SendBtn")
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.clicked.connect(self._on_send_clicked)
        comp_row.addWidget(self._send_btn)

        body.addWidget(composer)
        card_layout.addLayout(body, stretch=1)
        outer.addWidget(card)

        self.set_status("Ready", "#A5B4FC")

    def _on_screen_toggled(self, checked: bool) -> None:
        self._include_screen = checked
        self._screen_btn.setText("Screen Vision: ON" if checked else "Screen Vision: OFF")
        self.screen_vision_toggled.emit(checked)

    def set_screen_vision(self, enabled: bool) -> None:
        was_blocked = self._screen_btn.blockSignals(True)
        try:
            self._screen_btn.setChecked(bool(enabled))
            self._include_screen = bool(enabled)
            self._screen_btn.setText("Screen Vision: ON" if enabled else "Screen Vision: OFF")
        finally:
            self._screen_btn.blockSignals(was_blocked)

    def set_pet_name(self, name: str) -> None:
        self._pet_name = name
        self._title_label.setText(f"{name} AI")

    def set_status(self, label: str, color: str = "#818CF8") -> None:
        self._status_pill.setText(f"● {label}")
        self._status_pill.setStyleSheet(
            f"font-size: 10px; font-weight: 600; color: {color}; "
            f"background-color: #1D2028; "
            f"border: 1px solid #2D3240; border-radius: 8px; padding: 2px 8px;"
        )

    def set_voice_active(self, active: bool) -> None:
        self.set_voice_state("listening" if active else "idle")

    def set_voice_state(self, state: str) -> None:
        self._voice_state = state
        active = state != "idle"
        self._voice_btn.setText("🎙 Stop" if active else "🎙 Voice")
        self._voice_btn.setObjectName("VoiceBtnActive" if active else "VoiceBtn")
        if state not in ("speaking", "listening", "silent", "uploading"):
            self._meter.hide()
        self._refresh_status()
        self._voice_btn.style().unpolish(self._voice_btn)
        self._voice_btn.style().polish(self._voice_btn)

    def set_mic_level(self, raw, processed, drops):
        if self._voice_state not in ("listening", "speaking", "uploading", "silent"):
            return
        self._meter.setText(f"Input {raw} dBFS    Filtered {processed} dBFS    Drops {drops}")
        self._meter.show()

    def _refresh_status(self):
        state = self._voice_state
        labels = {
            "idle": "Thinking" if self._text_busy else "Ready",
            "thinking": "Connecting", "connecting": "Connecting",
            "starting": "Opening mic", "listening": "Listening",
            "silent": "No input", "recovering": "Reopening mic",
            "speaking": "Speaking", "uploading": "Sending image",
            "output": "Mic off", "stopping": "Stopping",
        }
        color = "#34D399" if state == "listening" else "#A5B4FC"
        if state in ("silent", "recovering", "starting", "connecting", "stopping"):
            color = "#FBBF24"
        self.set_status(labels.get(state, "Working"), color)

    def set_busy(self, busy: bool) -> None:
        self._text_busy = busy
        for button in self.findChildren(QPushButton, "QuickBtn"):
            button.setEnabled(not busy)
        self._send_btn.setEnabled(not busy)
        self._input.setEnabled(not busy)
        self._refresh_status()

    def anchor_next_to(self, pet_rect: QRect) -> None:
        screen = QGuiApplication.screenAt(pet_rect.center()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        gap = 8
        x = pet_rect.left() - self.width() - gap
        if x < avail.left() + 6:
            x = pet_rect.right() + gap
        if x + self.width() > avail.right() - 6:
            x = avail.right() - self.width() - 6

        y = pet_rect.bottom() - self.height()
        if y < avail.top() + 6:
            y = avail.top() + 6
        if y + self.height() > avail.bottom() - 6:
            y = avail.bottom() - self.height() - 6

        self.move(QPoint(x, y))

    def _add_bubble(self, sender: str, text: str, role: str) -> _MessageBubble:
        self._empty_hint.hide()
        bubble = _MessageBubble(sender, text, role, self._msg_container)
        bubble.setMaximumWidth(295 if role != "system" else 330)
        bubble.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if role == "user":
            row.addStretch(1)
            row.addWidget(bubble)
        elif role == "assistant":
            row.addWidget(bubble)
            row.addStretch(1)
        else:
            row.addStretch(1)
            row.addWidget(bubble)
            row.addStretch(1)

        wrapper = QWidget(self._msg_container)
        wrapper.setLayout(row)
        # Insert right above the bottom stretch
        self._msg_layout.insertWidget(self._msg_layout.count() - 1, wrapper)
        # Keep the empty hint, at most 100 rows and the trailing stretch.
        while self._msg_layout.count() > 102:
            self._msg_layout.takeAt(1).widget().deleteLater()
        self._scroll_bottom()
        return bubble

    @staticmethod
    def _voice_text(bubble, text):
        # Transcript characters (including *, _ and <) are literal speech.
        bubble._raw_text = text
        bubble._body.setTextFormat(Qt.TextFormat.PlainText)
        bubble._body.setText(text)

    def show_low_transcript(self, turn, text):
        if not text.strip():
            return
        if self._low_turn != turn:
            self._low_turn = turn
            self._low_bubble = self._add_bubble("You", "", "user")
        self._voice_text(self._low_bubble, text)
        self._scroll_bottom()

    def append_voice_chunk(self, chunk):
        self._voice_input = speech_text.merge(self._voice_input, chunk)
        if not self._voice_input.strip():
            return
        if self._voice_user is None:
            self._voice_user = self._add_bubble("You", "", "user")
            # Live transcription and audio are independent streams. The reply
            # can arrive before the first input transcription.
            if self._voice_answer is not None:
                index = self._msg_layout.indexOf(self._voice_answer.parentWidget())
                if index >= 0:
                    self._msg_layout.insertWidget(index, self._voice_user.parentWidget())
        self._voice_text(self._voice_user, speech_text.display(self._voice_input.strip()))
        if self._voice_answer is not None:
            self._show_voice_answer()
        self._scroll_bottom()

    def _show_voice_answer(self):
        language = speech_text.reply_language(self._voice_input, self.voice_language) if self._voice_input else None
        self._voice_text(self._voice_answer, speech_text.display(self._voice_output.strip(), language))

    def append_voice_answer(self, chunk):
        self._voice_output = speech_text.merge(self._voice_output, chunk)
        if self._voice_output.strip():
            if self._voice_answer is None:
                self._voice_answer = self._add_bubble(self._pet_name, "", "assistant")
            self._show_voice_answer()
            self._scroll_bottom()

    def finish_voice_turn(self):
        self._voice_user = self._voice_answer = None
        self._voice_input = self._voice_output = ""

    def append_user_message(self, text: str) -> None:
        self._active_stream_bubble = None
        self._add_bubble("You", text, "user")

    def append_system_note(self, text: str) -> None:
        self._active_stream_bubble = None
        self._add_bubble("System", text, "system")

    def begin_assistant_stream(self) -> None:
        self._active_stream_bubble = self._add_bubble(self._pet_name, "", "assistant")

    def append_assistant_chunk(self, chunk: str) -> None:
        if self._active_stream_bubble is None:
            self.begin_assistant_stream()
        assert self._active_stream_bubble is not None
        self._active_stream_bubble.append_chunk(chunk)
        self._scroll_bottom()

    def finish_assistant_stream(self) -> None:
        self._active_stream_bubble = None
        self._scroll_bottom()

    def _scroll_bottom(self) -> None:
        QTimer.singleShot(
            15,
            lambda: self._scroll.verticalScrollBar().setValue(
                self._scroll.verticalScrollBar().maximum()
            ),
        )


    def _trigger_quick_action(self, label: str, prompt: str) -> None:
        self.append_user_message(label)
        self.send_text_requested.emit(prompt, True)

    def _on_send_clicked(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        if command(text):
            self.send_text_requested.emit(text, False)
            return
        self.append_user_message(text)
        self.send_text_requested.emit(text, self._include_screen)

    def _on_clear_clicked(self) -> None:
        self.finish_voice_turn()
        self._low_turn = self._low_bubble = None
        self._active_stream_bubble = None
        while self._msg_layout.count() > 2:
            item = self._msg_layout.takeAt(1)
            if item.widget():
                item.widget().deleteLater()
        self._empty_hint.show()
        self.clear_history_requested.emit()
