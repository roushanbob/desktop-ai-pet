"""Premium floating glassmorphic chat popup with native rounded Qt message bubble widgets & quick actions."""

from __future__ import annotations

import html
from src.memory import command
from src.companion import local_command
import re
from datetime import datetime
from typing import Optional

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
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
    ("अ Hindi mein samjhao", "Screen par jo dikh raha hai usko simple Hindi / Hinglish mein samjhao."),
    ("→ Next Step batao", "Look at my screen and tell me the exact next step I should take."),
    ("⚡ Fix This Error", "Identify any error or problem visible on my screen and explain how to fix it step by step."),
]


def _md_to_html(text: str) -> str:
    """Convert lightweight Markdown (**bold**, `code`, newlines) to crisp rich-text HTML."""
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(
        r"`([^`]+)`",
        r"<span style='background-color:#232733; color:#A5B4FC; padding:1px 5px; border-radius:4px; "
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
                    background-color: #4F46E5;
                    border: 1px solid #6366F1;
                    border-radius: 13px;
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
            meta.setStyleSheet("color: rgba(224, 231, 255, 190); font-size: 9.5px; background: transparent;")
            lay.addWidget(meta)

        elif role == "assistant":
            self.setStyleSheet(
                """
                _MessageBubble {
                    background-color: #1B1E26;
                    border: 1px solid #2A2E39;
                    border-radius: 13px;
                    border-bottom-left-radius: 4px;
                }
                """
            )
            hdr = QLabel(f"{sender} · {ts}", self)
            hdr.setTextFormat(Qt.TextFormat.PlainText)
            hdr.setStyleSheet("color: #A5B4FC; font-size: 10.5px; font-weight: 600; background: transparent;")
            lay.addWidget(hdr)

            self._body = QLabel(_md_to_html(text), self)
            self._body.setWordWrap(True)
            self._body.setTextFormat(Qt.TextFormat.RichText)
            self._body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._body.setStyleSheet("color: #ECEEF2; font-size: 12.5px; line-height: 1.45; background: transparent;")
            lay.addWidget(self._body)

        else:
            self.setStyleSheet(
                """
                _MessageBubble {
                    background-color: #181A20;
                    border: 1px solid #292D38;
                    border-radius: 10px;
                }
                """
            )
            self._body = QLabel(text, self)
            self._body.setTextFormat(Qt.TextFormat.PlainText)
            self._body.setWordWrap(True)
            self._body.setStyleSheet("color: #A1A6B2; font-size: 11px; background: transparent;")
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

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)

        card = QFrame(self)
        card.setObjectName("ChatCard")

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 165))
        card.setGraphicsEffect(shadow)

        card.setStyleSheet(
            """
            #ChatCard {
                background-color: #111215;
                border: 1px solid #2A2E38;
                border-radius: 16px;
            }
            QFrame#HeaderBar {
                background-color: #16181D;
                border-top-left-radius: 15px;
                border-top-right-radius: 15px;
                border-bottom: 1px solid #252932;
            }
            QFrame#ComposerBox {
                background-color: #16181D;
                border: 1px solid #2B303B;
                border-radius: 12px;
            }
            QScrollArea#ChatScroll {
                background-color: #0E0F12;
                border: 1px solid #21252E;
                border-radius: 12px;
            }
            QWidget#ChatScrollContent {
                background-color: transparent;
            }
            QLabel {
                color: #F3F4F6;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
            }
            QLabel#PetTitle {
                font-size: 14px;
                font-weight: 600;
                color: #F9FAFB;
            }
            QPushButton#IconBtn {
                background-color: transparent;
                color: #8E95A5;
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 5px 8px;
                font-size: 12.5px;
                font-weight: 600;
            }
            QPushButton#IconBtn:hover {
                background-color: #232732;
                color: #F3F4F6;
            }
            QPushButton#VoiceBtn {
                background-color: #1F232C;
                color: #E5E7EB;
                border: 1px solid #2F3543;
                border-radius: 9px;
                padding: 5px 12px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton#VoiceBtn:hover {
                border-color: #6366F1;
                background-color: rgba(99, 102, 241, 28);
                color: #FFFFFF;
            }
            QPushButton#VoiceBtnActive {
                background-color: #10B981;
                color: #052E16;
                border: none;
                border-radius: 9px;
                padding: 5px 12px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton#QuickBtn {
                background-color: #181B22;
                color: #C7CBD6;
                border: 1px solid #262A34;
                border-radius: 9px;
                padding: 8px 10px;
                text-align: left;
                font-size: 11px;
                font-weight: 500;
            }
            QPushButton#QuickBtn:hover {
                background-color: #222631;
                border-color: #6366F1;
                color: #F9FAFB;
            }
            QPushButton#ScreenPill {
                background-color: #181B22;
                color: #9CA3AF;
                border: 1px solid #2A2E38;
                border-radius: 8px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 500;
            }
            QPushButton#ScreenPill:checked {
                background-color: rgba(99, 102, 241, 30);
                color: #C7D2FE;
                border-color: #6366F1;
            }
            QPushButton#SendBtn {
                background-color: #6366F1;
                color: #FFFFFF;
                border: none;
                border-radius: 9px;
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
        daily_row = QHBoxLayout()
        daily_row.setSpacing(5)
        for label, prompt in (("Today", "/today"), ("Notes", "/notes"), ("Timer", "/timer"),
                              ("Simplify", "Explain the last answer in simpler words."),
                              ("Example", "Give a different everyday example for the last answer.")):
            button = QPushButton(label, card)
            button.setObjectName("QuickBtn")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(prompt)
            button.clicked.connect(lambda checked=False, p=prompt: self._daily_action(p))
            daily_row.addWidget(button)
        body.addLayout(daily_row)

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
            "Ask in Hindi, Hinglish, or English — or Shift + drag to underline anything on screen.",
            self._msg_container,
        )
        self._empty_hint.setWordWrap(True)
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint.setStyleSheet("color: #6E7485; font-size: 11.5px; padding: 28px 16px;")
        self._msg_layout.insertWidget(0, self._empty_hint)

        self._scroll.setWidget(self._msg_container)
        body.addWidget(self._scroll, stretch=1)

        # Controls Row
        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(2, 0, 2, 0)
        self._screen_btn = QPushButton("Screen Vision", card)
        self._screen_btn.setObjectName("ScreenPill")
        self._screen_btn.setCheckable(True)
        self._screen_btn.setChecked(include_screen_default)
        self._screen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._screen_btn.toggled.connect(self._on_screen_toggled)
        self._on_screen_toggled(include_screen_default)
        ctrl_row.addWidget(self._screen_btn)
        ctrl_row.addStretch(1)

        tip = QLabel("Shift + Drag to Highlight", card)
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
        self._input.setPlaceholderText("Ask, add task, or type /buddy")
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
        if active:
            self._voice_btn.setText("🎙 Live")
            self._voice_btn.setObjectName("VoiceBtnActive")
            self.set_status("Listening", "#34D399")
        else:
            self._voice_btn.setText("🎙 Voice")
            self._voice_btn.setObjectName("VoiceBtn")
            self.set_status("Ready", "#A5B4FC")
        self._voice_btn.style().unpolish(self._voice_btn)
        self._voice_btn.style().polish(self._voice_btn)

    def set_busy(self, busy: bool) -> None:
        for button in self.findChildren(QPushButton, "QuickBtn"):
            button.setEnabled(not busy)
        self._send_btn.setEnabled(not busy)
        self._input.setEnabled(not busy)
        if busy:
            self.set_status("Thinking", "#FBBF24")
        else:
            self.set_status("Ready", "#A5B4FC")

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

    def _daily_action(self, prompt):
        self._screen_btn.setChecked(False)
        if not prompt.startswith("/"):
            self.append_user_message(prompt)
        self.send_text_requested.emit(prompt, False)

    def _trigger_quick_action(self, label: str, prompt: str) -> None:
        self._screen_btn.setChecked(False)
        self.append_user_message(label)
        self.send_text_requested.emit(prompt, True)

    def _on_send_clicked(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        if command(text) or local_command(text):
            self._screen_btn.setChecked(False)
            self.send_text_requested.emit(text, False)
            return
        self.append_user_message(text)
        include = self._include_screen
        self._screen_btn.setChecked(False)
        self.send_text_requested.emit(text, include)

    def _on_clear_clicked(self) -> None:
        self._active_stream_bubble = None
        while self._msg_layout.count() > 2:
            item = self._msg_layout.takeAt(1)
            if item.widget():
                item.widget().deleteLater()
        self._empty_hint.show()
        self.clear_history_requested.emit()
