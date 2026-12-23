"""Entry point, DPI awareness, system tray, premium Settings UI, and orchestrator for AI Desktop Companion Pet."""

from __future__ import annotations

from dataclasses import replace
import logging
import time
from datetime import datetime

import sys
import threading
from pathlib import Path
from typing import Optional

if not getattr(sys, "frozen", False):
    _repo_root = str(Path(__file__).resolve().parent.parent)
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)

from PySide6.QtCore import QObject, Qt, Signal, QTimer
from PySide6.QtGui import QAction, QIcon, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from src import __app_name__, __version__, compat, memory, privacy, companion, skins
from src.companion_ui import Preferences
from src.privacy_ui import request_image
from src.chat_popup import QUICK_ACTIONS, ChatPopup
from src.config import (
    DEFAULT_LIVE_MODELS,
    DEFAULT_TEXT_MODELS,
    DEFAULT_VOICES,
    LANGUAGE_OPTIONS,
    AppSettings,
    get_resource_path,
    load_settings,
    play_audio_cue,
    save_settings,
    set_windows_autostart,
)
from src.gemini_live import GeminiLiveManager, GeminiTextClient
from src.voice_fallback import FallbackVoiceManager
from src import pc_ai_planner, pc_control, pc_plus
from src import dictation_ui
from src.voice_typing import (
    DICTATION_MODES,
    DICTATION_SCRIPTS,
    VoiceTypingManager,
    execute_dictation_key_action,
    paste_text_at_cursor,
)
from src.ghost_mode import GhostModeMonitor
from src.pet_window import PetWindow
from src.screen_overlay import (
    CaptureBundle,
    GlobalShiftDragHook,
    NeonUnderlineOverlay,
    capture_direct_screen,
)
from src.wake_word import WakeWordListener, discover_available_wake_models

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _enable_windows_dpi_awareness() -> None:
    """Ensure Win32 cursor/window/mss APIs return exact physical pixels on 125%/150%/200% displays."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


class _TextStreamBridge(QObject):
    """Marshals background Gemini Flash streaming callbacks safely onto the Qt main thread."""

    chunk_ready = Signal(str)
    done_ready = Signal(str)
    error_ready = Signal(str)


class _PCPlanBridge(QObject):
    """Marshals background Layer 2 AI PC-action plans & timer alerts onto the Qt main thread."""

    chat_plan_ready = Signal(str, object)
    live_plan_ready = Signal(object)
    timer_alert = Signal(str)


class _ApiTestBridge(QObject):
    result_ready = Signal(int, object, str, bool)


SETTINGS_QSS = """
QDialog {
    background-color: #111215;
    color: #F3F4F6;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
}
QLabel { color: #E5E7EB; }
QListWidget#Sidebar {
    background-color: #16181D;
    border: none;
    border-right: 1px solid #252932;
    outline: none;
    padding: 8px 10px;
    font-size: 12.5px;
    font-weight: 500;
}
QListWidget#Sidebar::item {
    color: #9CA3AF;
    padding: 9px 12px;
    margin: 1px 0;
    border-radius: 8px;
    border: 1px solid transparent;
}
QListWidget#Sidebar::item:hover {
    background-color: #1F222A;
    color: #F3F4F6;
}
QListWidget#Sidebar::item:selected {
    background-color: rgba(99, 102, 241, 34);
    color: #C7D2FE;
    border: 1px solid rgba(99, 102, 241, 95);
    font-weight: 600;
}
QFrame#SectionCard {
    background-color: #181B22;
    border: 1px solid #262A34;
    border-radius: 12px;
}
QLabel#PageTitle {
    font-size: 16.5px;
    font-weight: 600;
    color: #F9FAFB;
    padding-bottom: 2px;
}
QLabel#FieldLabel {
    font-size: 12px;
    font-weight: 600;
    color: #D1D5DB;
}
QLabel#HintText {
    font-size: 11px;
    color: #8E95A5;
}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {
    background-color: #111215;
    color: #F3F4F6;
    border: 1px solid #2C313D;
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 12px;
}
QLineEdit, QComboBox, QSpinBox {
    min-height: 20px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {
    border-color: #6366F1;
}
QComboBox::drop-down {
    border: none;
    width: 26px;
}
QComboBox QAbstractItemView {
    background-color: #181B22;
    color: #F3F4F6;
    border: 1px solid #2E3340;
    selection-background-color: #4F46E5;
    selection-color: #FFFFFF;
}
QCheckBox {
    color: #E5E7EB;
    font-size: 12.5px;
    font-weight: 500;
    spacing: 9px;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid #3B4150;
    background-color: #111215;
}
QCheckBox::indicator:hover {
    border-color: #6366F1;
}
QCheckBox::indicator:checked {
    background-color: #6366F1;
    border-color: #818CF8;
}
QSlider::groove:horizontal {
    height: 5px;
    background: #262A34;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #6366F1;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #F9FAFB;
    border: 2px solid #6366F1;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}
QPushButton#SecondaryBtn {
    background-color: #21252F;
    color: #E5E7EB;
    border: 1px solid #303645;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#SecondaryBtn:hover {
    background-color: #2A2F3C;
    border-color: #6366F1;
    color: #FFFFFF;
}
QPushButton#PrimaryBtn {
    background-color: #6366F1;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 8px 20px;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #4F46E5;
}
QScrollArea {
    background: transparent;
    border: none;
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


class SettingsDialog(QDialog):
    """Premium dark-themed sidebar Settings dialog with live API key test."""

    mic_test = Signal(bool)
    quit_requested = Signal()

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{__app_name__} — Settings")
        self.setMinimumSize(780, 610)
        self.setStyleSheet(SETTINGS_QSS)
        self._settings = settings
        self._mic_allowed = True
        self._check_id = 0
        self._test_bridge = _ApiTestBridge(self)
        self._test_bridge.result_ready.connect(self._on_api_test_finished)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left Sidebar
        side_col = QWidget(self)
        side_col.setFixedWidth(202)
        side_col.setStyleSheet("background-color: #16181D; border-right: 1px solid #252932;")
        side_layout = QVBoxLayout(side_col)
        side_layout.setContentsMargins(0, 14, 0, 14)
        side_layout.setSpacing(8)

        # Brand badge at top of sidebar
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(14, 0, 12, 6)
        avatar_lbl = QLabel()
        avatar_lbl.setFixedSize(32, 32)
        avatar_path = get_resource_path("assets/pet_avatar.png")
        if avatar_path.exists():
            avatar_lbl.setPixmap(
                QPixmap(str(avatar_path)).scaled(
                    32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
        brand_row.addWidget(avatar_lbl)
        brand_txt = QLabel(f"<b>{__app_name__}</b><br><span style='color:#94A3B8;font-size:10px;'>v{__version__}</span>")
        brand_row.addWidget(brand_txt)
        brand_row.addStretch(1)
        side_layout.addLayout(brand_row)

        self._sidebar = QListWidget(side_col)
        self._sidebar.setObjectName("Sidebar")
        for item_text in ("General & API", "Voice & Models", "Wake Word", "Pet & Smart", "Memory", "Privacy", "Companion", "Habits", "Friendship", "PC & Typing", "Shortcuts", "Audio Quality"):
            self._sidebar.addItem(QListWidgetItem(item_text))
        self._sidebar.setCurrentRow(0)
        side_layout.addWidget(self._sidebar, stretch=1)
        body.addWidget(side_col)

        # Right Stacked Pages
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self._build_general_page(settings))
        self._stack.addWidget(self._build_models_page(settings))
        self._stack.addWidget(self._build_wake_page(settings))
        self._stack.addWidget(self._build_smart_page(settings))
        self._stack.addWidget(self._build_memory_page(settings))
        self._stack.addWidget(self._privacy_page(settings))
        self.prefs = Preferences(self._stack, settings)
        from PySide6.QtWidgets import QScrollArea
        typing_scroll = QScrollArea()
        typing_scroll.setWidgetResizable(True)
        typing_scroll.setWidget(self._build_pc_typing_page(settings))
        self._stack.addWidget(typing_scroll)
        self._stack.addWidget(self._build_shortcuts_page(settings))
        from src.audio_panel import AudioPanel
        self.audio_panel=AudioPanel(self,settings)
        self._stack.addWidget(self.audio_panel)
        self._sidebar.currentRowChanged.connect(self._stack.setCurrentIndex)
        self._sidebar.currentRowChanged.connect(self._preview_page)
        self.finished.connect(lambda *_: self.prefs.movie.stop())
        body.addWidget(self._stack, stretch=1)
        self._api_key.textChanged.connect(self._invalidate_check)
        self._api_key.editingFinished.connect(self._detect_models)
        self.finished.connect(self._invalidate_check)
        self._detect_models()

        outer.addLayout(body, stretch=1)

        # Footer Bar
        footer = QFrame(self)
        footer.setStyleSheet("background-color: #16181D; border-top: 1px solid #252932;")
        foot_row = QHBoxLayout(footer)
        foot_row.setContentsMargins(18, 12, 18, 12)
        quit_btn = QPushButton("Quit Permanently", footer)
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #F87171; border: 1px solid #7F1D1D; "
            "border-radius: 8px; padding: 6px 12px; font-weight: 600; }"
            "QPushButton:hover { background: #7F1D1D; color: #FFFFFF; }"
        )
        quit_btn.clicked.connect(self._confirm_permanent_quit)
        foot_row.addWidget(quit_btn)
        foot_row.addStretch(1)

        cancel_btn = QPushButton("Cancel", footer)
        cancel_btn.setObjectName("SecondaryBtn")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        foot_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save Changes", footer)
        save_btn.setObjectName("PrimaryBtn")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self.accept)
        foot_row.addWidget(save_btn)

        outer.addWidget(footer)

    def _preview_page(self, index):
        if index == 6:
            self.prefs.movie.start()
        else:
            self.prefs.movie.stop()

    def _make_card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("SectionCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        return card, lay

    def _label(self, text: str, obj_name: str = "FieldLabel") -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName(obj_name)
        return lbl

    def _build_general_page(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(14)
        lay.addWidget(self._label("General & Gemini API", "PageTitle"))

        card1, c1 = self._make_card()
        c1.addWidget(self._label("Gemini API Key"))
        key_row = QHBoxLayout()
        self._api_key = QLineEdit(s.api_key)
        self._api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key.setPlaceholderText("AIza... (or set GEMINI_API_KEY environment variable)")
        show_btn = QPushButton("Show")
        show_btn.setObjectName("SecondaryBtn")
        show_btn.setCheckable(True)
        show_btn.setFixedWidth(64)
        show_btn.toggled.connect(
            lambda chk: (
                self._api_key.setEchoMode(QLineEdit.EchoMode.Normal if chk else QLineEdit.EchoMode.Password),
                show_btn.setText("Hide" if chk else "Show"),
            )
        )
        key_row.addWidget(self._api_key, stretch=1)
        key_row.addWidget(show_btn)
        c1.addLayout(key_row)

        test_row = QHBoxLayout()
        self._test_btn = QPushButton("Test API")
        self._test_btn.setObjectName("SecondaryBtn")
        self._test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._test_btn.clicked.connect(self._run_api_key_test)
        self._test_status = QLabel("Get a free key at aistudio.google.com/apikey")
        self._test_status.setWordWrap(True)
        self._test_status.setObjectName("HintText")
        test_row.addWidget(self._test_btn)
        self._mic_btn = QPushButton("Voice check")
        self._mic_btn.setObjectName("SecondaryBtn")
        self._mic_btn.clicked.connect(self._voice_check)
        test_row.addWidget(self._mic_btn)
        test_row.addWidget(self._test_status, stretch=1)
        c1.addLayout(test_row)
        hint = self._label("Test API uses quota and synthetic media. No mic or desktop is captured.", "HintText")
        hint.setWordWrap(True)
        c1.addWidget(hint)
        lay.addWidget(card1)

        card2, c2 = self._make_card()
        c2.addWidget(self._label("Pet Name"))
        self._pet_name = QLineEdit(s.pet_name)
        self._pet_name.setPlaceholderText("e.g. Chotu, Pixel")
        c2.addWidget(self._pet_name)

        c2.addWidget(self._label("Reply Language"))
        self._language = QComboBox()
        self._language.addItems(LANGUAGE_OPTIONS)
        idx = self._language.findText(s.language)
        if idx >= 0:
            self._language.setCurrentIndex(idx)
        c2.addWidget(self._language)
        lay.addWidget(card2)

        lay.addStretch(1)
        return page

    def _build_models_page(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(14)
        lay.addWidget(self._label("Voice & AI Models", "PageTitle"))

        card, c = self._make_card()
        c.addWidget(self._label("Gemini Live Model (Real-Time Voice + Screen Vision)"))
        self._live_model = QComboBox()
        self._live_model.setEditable(True)
        self._live_model.addItems(["Auto", *DEFAULT_LIVE_MODELS])
        self._live_model.setCurrentText(s.live_model)
        c.addWidget(self._live_model)

        c.addWidget(self._label("Voice Personality"))
        self._voice_name = QComboBox()
        self._voice_name.setEditable(True)
        self._voice_name.addItems(DEFAULT_VOICES)
        self._voice_name.setCurrentText(s.voice_name)
        c.addWidget(self._voice_name)

        c.addWidget(self._label("Text Chat Model (Right-Click Popup)"))
        self._text_model = QComboBox()
        self._text_model.setEditable(True)
        self._text_model.addItems(["Auto", *DEFAULT_TEXT_MODELS])
        self._text_model.setCurrentText(s.text_model)
        c.addWidget(self._text_model)

        row_mem = QHBoxLayout()
        col_m1 = QVBoxLayout()
        col_m1.addWidget(self._label("Session Memory"))
        self._memory_min = QSpinBox()
        self._memory_min.setRange(1, 30)
        self._memory_min.setSuffix(" min")
        self._memory_min.setValue(s.session_memory_minutes)
        col_m1.addWidget(self._memory_min)

        col_m2 = QVBoxLayout()
        col_m2.addWidget(self._label("Auto-Pause Silence (Quota Saver)"))
        self._idle_timeout = QSpinBox()
        self._idle_timeout.setRange(0, 300)
        self._idle_timeout.setSuffix(" sec (0=Off)")
        self._idle_timeout.setValue(s.live_idle_timeout_seconds)
        col_m2.addWidget(self._idle_timeout)

        row_mem.addLayout(col_m1)
        row_mem.addLayout(col_m2)
        c.addLayout(row_mem)

        self._prefer_fallback = QCheckBox("Always use Quota-Saver Voice (Gemini Flash + Free Edge TTS)")
        self._prefer_fallback.setChecked(s.prefer_fallback_voice)
        c.addWidget(self._prefer_fallback)

        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _build_wake_page(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(14)
        lay.addWidget(self._label("Offline Hands-Free Wake Word", "PageTitle"))

        card, c = self._make_card()
        self._wake_enabled = QCheckBox("Enable offline wake word detection (openWakeWord)")
        self._wake_enabled.setChecked(s.wake_word_enabled)
        c.addWidget(self._wake_enabled)
        c.addWidget(
            self._label(
                "Runs locally at <2% CPU with zero API cost. Drop custom .onnx files into assets/wakewords/.",
                "HintText",
            )
        )

        c.addWidget(self._label("Wake Word Model"))
        self._wake_model = QComboBox()
        self._wake_model.setEditable(True)
        self._wake_model.addItems(discover_available_wake_models())
        self._wake_model.setCurrentText(s.wake_word_model)
        c.addWidget(self._wake_model)

        c.addWidget(self._label("Detection Sensitivity Threshold"))
        trow = QHBoxLayout()
        self._wake_thresh = QSlider(Qt.Orientation.Horizontal)
        self._wake_thresh.setRange(25, 90)
        self._wake_thresh.setValue(int(round(s.wake_word_threshold * 100)))
        self._thresh_lbl = QLabel(f"{s.wake_word_threshold:.2f}")
        self._thresh_lbl.setFixedWidth(40)
        self._wake_thresh.valueChanged.connect(lambda v: self._thresh_lbl.setText(f"{v / 100:.2f}"))
        trow.addWidget(self._wake_thresh, stretch=1)
        trow.addWidget(self._thresh_lbl)
        c.addLayout(trow)

        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _build_smart_page(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(14)
        lay.addWidget(self._label("Pet Appearance & Smart Behavior", "PageTitle"))

        card1, c1 = self._make_card()
        c1.addWidget(self._label("Pet Avatar Size"))
        srow = QHBoxLayout()
        self._pet_size = QSlider(Qt.Orientation.Horizontal)
        self._pet_size.setRange(100, 220)
        self._pet_size.setValue(s.pet_size)
        self._size_lbl = QLabel(f"{s.pet_size} px")
        self._size_lbl.setFixedWidth(46)
        self._pet_size.valueChanged.connect(lambda v: self._size_lbl.setText(f"{v} px"))
        srow.addWidget(self._pet_size, stretch=1)
        srow.addWidget(self._size_lbl)
        c1.addLayout(srow)
        lay.addWidget(card1)

        card2, c2 = self._make_card()
        self._auto_ghost = QCheckBox("Auto-Ghost Mode (dock transparently during fullscreen games/videos)")
        self._auto_ghost.setChecked(s.auto_ghost_enabled)
        c2.addWidget(self._auto_ghost)

        self._context_moods = QCheckBox("Context-Aware Moods (coding glasses, surprised on errors, Zzz sleep)")
        self._context_moods.setChecked(s.context_moods_enabled)
        c2.addWidget(self._context_moods)

        self._sound_cues = QCheckBox("Play subtle wake & highlight sound cues")
        self._sound_cues.setChecked(s.sound_cues_enabled)
        c2.addWidget(self._sound_cues)

        self._auto_start_cb = QCheckBox("Start DesktopPetAI automatically with Windows")
        self._auto_start_cb.setChecked(s.auto_start_windows)
        c2.addWidget(self._auto_start_cb)
        lay.addWidget(card2)

        lay.addStretch(1)
        return page

    def _voice_check(self):
        if self.audio_panel.token is not None:
            return
        from src.voice_check import VoiceCheck
        settings = self.build_updated_settings()
        if not settings.effective_api_key():
            self._test_status.setText("Enter a key before testing Live voice.")
            return
        test = VoiceCheck(replace(settings, memory_enabled=False, memory_notes=""), self)
        test.start_btn.clicked.connect(lambda: self.mic_test.emit(True))
        test.exec()
        self.mic_test.emit(False)

    def _privacy_page(self, settings):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.addWidget(self._label("Screen privacy", "PageTitle"))
        self._scope = QComboBox()
        self._scope.addItems(privacy.MODES)
        self._scope.setCurrentText(settings.screen_mode)
        layout.addWidget(self._scope)
        detail = self._label("", "FieldLabel")
        detail.setWordWrap(True)
        tips = [
            "Voice stays audio-only. Shift + drag previews a rectangle. Screen actions preview the active window.",
            "Choose a window, a selected area or a full display each time you request an image.",
            "Screen requests and Shift + drag preview only the active window.",
            "Drag a rectangle for every image request.",
            "Confirm the whole display under the pointer. Shift + drag still uses only the selected area.",
            "No screenshots. You can still talk or type."
        ]
        self._scope.currentIndexChanged.connect(lambda i: detail.setText(tips[i]))
        detail.setText(tips[self._scope.currentIndex()])
        layout.addWidget(detail)
        self._review_before_sharing = QCheckBox("Show preview popup before sharing screen (off = instant direct vision)")
        self._review_before_sharing.setChecked(settings.review_before_sharing)
        layout.addWidget(self._review_before_sharing)
        self._redact = QCheckBox("Mask sensitive text locally before preview")
        self._redact.setChecked(settings.auto_redact)
        layout.addWidget(self._redact)
        hint = self._label("OCR can miss secrets. Always inspect the preview. Only an approved image is shared.", "HintText")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(self._label("Block apps or title keywords • one per line"))
        self._blocked = QPlainTextEdit()
        self._blocked.setStyleSheet("background:#0F172A;color:#E2E8F0;border:1px solid #334155;padding:6px")
        self._blocked.setPlainText(settings.blocked_apps)
        layout.addWidget(self._blocked, 1)
        reset = QPushButton("Restore default block list")
        reset.setObjectName("SecondaryBtn")
        reset.clicked.connect(lambda: self._blocked.setPlainText(privacy.DEFAULT_BLOCK))
        layout.addWidget(reset)
        footer = self._label("Private browser titles are also blocked when detectable. "
                             "Ctrl + Shift + P locks screen and microphone. Resume from the tray menu.", "HintText")
        footer.setWordWrap(True)
        layout.addWidget(footer)
        return page

    def _build_memory_page(self, settings):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 20, 22, 16)
        layout.addWidget(self._label("Personal memory", "PageTitle"))
        self._use_memory = QCheckBox("Use saved notes in chat and voice")
        self._use_memory.setChecked(settings.memory_enabled is True)
        layout.addWidget(self._use_memory)
        info = self._label(
            "Notes stay in a plain local settings file. When enabled, all notes go to Gemini "
            "with each chat request and new voice session. Turning this off keeps notes on this PC. "
            "Avoid private details.", "HintText")
        info.setWordWrap(True)
        layout.addWidget(info)
        self._notes = QPlainTextEdit()
        self._notes.setStyleSheet("background:#0F172A;color:#E2E8F0;border:1px solid #334155;"
                                  "border-radius:8px;padding:10px;font-size:13px")
        self._notes.setPlaceholderText("Name = Aman\nLearning = Python\nExplain with short Hinglish examples")
        self._notes.setPlainText(settings.memory_notes)
        layout.addWidget(self._notes)
        hint = self._label("One note per line, up to 12 notes of 160 characters. "
                           "In chat use /remember Name = Aman, /memory or /forget 1.", "HintText")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        clear = QPushButton("Clear all notes")
        clear.setObjectName("SecondaryBtn")
        layout.addWidget(self._label("Approved chat recap • /recap to draft, /continue to resume"))
        self._recap = QPlainTextEdit()
        self._recap.setStyleSheet(self._notes.styleSheet())
        self._recap.setFixedHeight(72)
        self._recap.setPlainText(settings.recap)
        self._recap.setPlaceholderText("Only save details you want sent with future Gemini requests.")
        layout.addWidget(self._recap)
        clear.clicked.connect(self._notes.clear)
        clear.clicked.connect(self._recap.clear)
        layout.addWidget(clear)
        layout.addWidget(self._label("Save Changes applies edits and deletions.", "HintText"))
        return page

    def accept(self):
        try:
            values = self.prefs.values()
            for line in values["reminders"].splitlines():
                if line.strip():
                    companion.reminder(line)
            if len(values["tasks"])>50 or len(values["reminders"].splitlines())>50:
                raise ValueError()
        except ValueError:
            self._sidebar.setCurrentRow(8)
            QMessageBox.warning(self, "Check plans", "Use YYYY-MM-DD HH:MM followed by reminder text. Keep up to 50 entries per list.")
            return
        try:
            if len(self._recap.toPlainText())>700 or memory.SECRET.search(self._recap.toPlainText()):
                raise ValueError("Use up to 700 non-sensitive characters in the recap.")
            self._notes.setPlainText(memory.normalize(self._notes.toPlainText()))
        except ValueError as exc:
            self._sidebar.setCurrentRow(4)
            QMessageBox.warning(self, "Check memory", str(exc))
            return
        super().accept()

    def _invalidate_check(self, *_):
        self._check_id += 1
        self._test_btn.setEnabled(True)
        self._mic_btn.setEnabled(self._mic_allowed)
        self._test_status.setText("Finish entering the key to detect models.")

    def _detect_models(self):
        self._start_check(False)

    def _run_api_key_test(self):
        self._start_check(True)

    def _start_check(self, full):
        settings = self.build_updated_settings()
        key = settings.effective_api_key()
        if not key:
            self._test_status.setText("Enter a Gemini API key or set GEMINI_API_KEY.")
            return
        self._check_id += 1
        check_id = self._check_id
        self._test_btn.setEnabled(not full)
        self._mic_btn.setEnabled(self._mic_allowed and not full)
        self._test_status.setText("Testing voice, text and vision…" if full else "Detecting models…")
        bridge = self._test_bridge

        def worker():
            try:
                if full:
                    catalog, report = compat.diagnose(settings)
                else:
                    catalog, report = compat.discover(key), ""
            except Exception as exc:
                catalog, report = None, compat.explain(exc)
            try:
                bridge.result_ready.emit(check_id, catalog, report, full)
            except RuntimeError:
                pass  # Settings dialog was closed.

        threading.Thread(target=worker, daemon=True).start()

    def _on_api_test_finished(self, check_id, catalog, report, full):
        if check_id != self._check_id:
            return
        self._test_btn.setEnabled(True)
        self._mic_btn.setEnabled(self._mic_allowed)
        if catalog is None:
            self._test_status.setText(report)
            return
        settings = self.build_updated_settings()
        for box, kind in ((self._live_model, "live"), (self._text_model, "text")):
            old = box.currentText()
            ranked = compat.ordered(settings, kind, catalog)
            box.clear()
            box.addItems(list(dict.fromkeys(["Auto", *ranked, *getattr(catalog, kind)])))
            box.setCurrentText(old if old in ranked or old in getattr(catalog, kind) else "Auto")
            box.setToolTip("Auto tries " + ", ".join(ranked))
        self._test_status.setText(
            f"Listed models • {len(catalog.live)} live, {len(catalog.text)} text. See Voice & Models."
        )
        if full:
            QMessageBox.information(self, "Gemini API checks", report)

    def _build_pc_typing_page(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 14, 16, 10)
        lay.setSpacing(10)
        lay.addWidget(self._label("Basic PC Control & Voice Typing", "PageTitle"))

        card, c = self._make_card()
        self._pc_control_cb = QCheckBox("Enable Basic PC Control (apps, YouTube/Google, volume, media, screenshot)")
        self._pc_control_cb.setChecked(s.pc_control_enabled)
        c.addWidget(self._pc_control_cb)
        c.addWidget(self._label("Voice & chat routines • one phrase = commands per line"))
        self._routines = QPlainTextEdit()
        self._routines.setFixedHeight(78)
        self._routines.setPlaceholderText("coding mode = VS Code kholo aur GitHub kholo aur volume 30%")
        self._routines.setPlainText(s.pc_routines)
        c.addWidget(self._routines)

        self._offline_voice_cb = QCheckBox("Offline-First Basic Voice Commands (faster-whisper tiny, zero API)")
        self._offline_voice_cb.setChecked(s.offline_voice_commands_enabled)
        c.addWidget(self._offline_voice_cb)

        self._barge_in_cb = QCheckBox("Allow Mid-Speech Interrupt / Barge-in (speak or click pet to interrupt)")
        self._barge_in_cb.setChecked(s.barge_in_enabled)
        c.addWidget(self._barge_in_cb)

        pc_hint = self._label(
            "Examples: 'Chrome kholo', 'volume badhao', 'YouTube pe lofi chalao', "
            "'pause karo', 'screenshot lo', 'battery kitni hai'. Close window & lock PC ask confirmation.",
            "HintText",
        )
        pc_hint.setWordWrap(True)
        c.addWidget(pc_hint)
        lay.addWidget(card)

        card2, c2 = self._make_card()
        self._voice_typing_cb = QCheckBox(f"Enable Voice Typing / Dictation ({s.shortcut_voice_typing})")
        self._voice_typing_cb.setChecked(s.voice_typing_enabled)
        c2.addWidget(self._voice_typing_cb)

        c2.addWidget(self._label("Dictation Script / Language"))
        self._vt_script = QComboBox()
        self._vt_script.addItems(DICTATION_SCRIPTS)
        idx = self._vt_script.findText(s.voice_typing_script)
        self._vt_script.setCurrentIndex(idx if idx >= 0 else 0)
        c2.addWidget(self._vt_script)

        c2.addWidget(self._label("Dictation Mode / Tone"))
        self._vt_mode = QComboBox()
        self._vt_mode.addItems(DICTATION_MODES)
        mode_idx = self._vt_mode.findText(s.voice_typing_mode)
        self._vt_mode.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        c2.addWidget(self._vt_mode)

        self._vt_continuous_cb = QCheckBox("Continuous Multi-Sentence Dictation (keeps typing until stopped)")
        self._vt_continuous_cb.setChecked(s.voice_typing_continuous)
        c2.addWidget(self._vt_continuous_cb)
        self._vt_hold = QCheckBox("Push-to-talk • hold shortcut, release to type")
        self._vt_hold.setChecked(s.voice_typing_hold)
        c2.addWidget(self._vt_hold)

        vt_hint = self._label(
            "Shortcut again or Finish keeps the last phrase. Esc cancels pending speech. "
            "Spoken commands: 'send karo', 'undo', 'delete last word', 'select all', 'clear all', 'stop typing'.",
            "HintText",
        )
        vt_hint.setWordWrap(True)
        c2.addWidget(vt_hint)
        lay.addWidget(card2)
        lay.addStretch(1)
        return page

    def _confirm_permanent_quit(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Quit Permanently")
        box.setText("Close DesktopPetAI completely?\n(Wake word and global shortcuts will stop until you start it again.)")
        box.setIcon(QMessageBox.Icon.Question)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.reject()
            self.quit_requested.emit()

    def _build_shortcuts_page(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 14, 16, 10)
        lay.setSpacing(10)
        lay.addWidget(self._label("Global & Custom Shortcuts", "PageTitle"))

        card1, c1 = self._make_card()
        c1.addWidget(self._label("Built-in Global Shortcuts (format: Ctrl+Shift+H, Ctrl+Alt+V, etc.)"))

        def _sc_row(title: str, value: str) -> QLineEdit:
            row = QHBoxLayout()
            lbl = QLabel(title)
            lbl.setFixedWidth(180)
            edit = QLineEdit(value)
            edit.setPlaceholderText("e.g. Ctrl+Shift+H")
            row.addWidget(lbl)
            row.addWidget(edit, stretch=1)
            c1.addLayout(row)
            return edit

        self._sc_toggle_pet = _sc_row("Show / Hide Pet", s.shortcut_toggle_pet)
        self._sc_toggle_voice = _sc_row("Toggle Live Voice", s.shortcut_toggle_voice)
        self._sc_voice_typing = _sc_row("Voice Typing / Dictation", s.shortcut_voice_typing)
        self._sc_privacy_lock = _sc_row("Privacy Lock / Unlock", s.shortcut_privacy_lock)

        hl_note = self._label("Screen Highlight Vision: Shift + Left-Click Drag (fixed mouse gesture)", "HintText")
        c1.addWidget(hl_note)
        lay.addWidget(card1)

        card2, c2 = self._make_card()
        c2.addWidget(self._label("Add Your Own Custom Shortcuts"))
        add_row = QHBoxLayout()
        self._custom_sc_keys = QLineEdit()
        self._custom_sc_keys.setPlaceholderText("Keys (e.g. Ctrl+Alt+Y)")
        self._custom_sc_keys.setFixedWidth(150)
        self._custom_sc_cmd = QLineEdit()
        self._custom_sc_cmd.setPlaceholderText("Command (e.g. open youtube, screenshot lo, dj song play kar do)")
        add_btn = QPushButton("+ Add")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_row.addWidget(self._custom_sc_keys)
        add_row.addWidget(self._custom_sc_cmd, stretch=1)
        add_row.addWidget(add_btn)
        c2.addLayout(add_row)

        self._custom_sc_list = QListWidget()
        self._custom_sc_list.setMaximumHeight(120)
        self._custom_shortcuts_data = [dict(x) for x in (s.custom_shortcuts or []) if isinstance(x, dict)]
        for item in self._custom_shortcuts_data:
            self._custom_sc_list.addItem(f"{item.get('keys', '')}  →  {item.get('command', '')}")
        c2.addWidget(self._custom_sc_list)

        rem_row = QHBoxLayout()
        rem_hint = self._label("Custom shortcuts run PC commands offline (0 API) or send prompts to AI.", "HintText")
        rem_btn = QPushButton("Remove Selected")
        rem_btn.setObjectName("SecondaryBtn")
        rem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rem_row.addWidget(rem_hint, stretch=1)
        rem_row.addWidget(rem_btn)
        c2.addLayout(rem_row)

        def _add_custom():
            k = self._custom_sc_keys.text().strip()
            cmd = self._custom_sc_cmd.text().strip()
            if not k or not cmd:
                return
            self._custom_shortcuts_data.append({"keys": k, "command": cmd})
            self._custom_sc_list.addItem(f"{k}  →  {cmd}")
            self._custom_sc_keys.clear()
            self._custom_sc_cmd.clear()

        def _remove_custom():
            row = self._custom_sc_list.currentRow()
            if 0 <= row < len(self._custom_shortcuts_data):
                self._custom_shortcuts_data.pop(row)
                self._custom_sc_list.takeItem(row)

        add_btn.clicked.connect(_add_custom)
        rem_btn.clicked.connect(_remove_custom)

        lay.addWidget(card2)
        lay.addStretch(1)
        return page

    def build_updated_settings(self) -> AppSettings:
        return replace(self._settings, **self.prefs.values(), **self.audio_panel.values(),
            recap=self._recap.toPlainText().strip(),
            api_key=self._api_key.text().strip(),
            memory_enabled=self._use_memory.isChecked(),
            memory_notes=self._notes.toPlainText(),
            pet_name=self._pet_name.text().strip() or "Chotu",
            live_model=self._live_model.currentText().strip() or "Auto",
            text_model=self._text_model.currentText().strip() or "Auto",
            voice_name=self._voice_name.currentText().strip() or "Kore",
            language=self._language.currentText(),
            pet_size=int(self._pet_size.value()),
            wake_word_enabled=self._wake_enabled.isChecked(),
            wake_word_model=self._wake_model.currentText().strip() or "hey_jarvis",
            wake_word_threshold=round(self._wake_thresh.value() / 100.0, 2),
            auto_ghost_enabled=self._auto_ghost.isChecked(),
            context_moods_enabled=self._context_moods.isChecked(),
            sound_cues_enabled=self._sound_cues.isChecked(),
            sleep_timeout_seconds=self._settings.sleep_timeout_seconds,
            session_memory_minutes=int(self._memory_min.value()),
            live_idle_timeout_seconds=int(self._idle_timeout.value()),
            prefer_fallback_voice=self._prefer_fallback.isChecked(),
            include_screen_default=False,
            screen_mode=self._scope.currentText(),
            review_before_sharing=self._review_before_sharing.isChecked(),
            auto_redact=self._redact.isChecked(),
            blocked_apps=self._blocked.toPlainText(),
            privacy_locked=self._settings.privacy_locked,
            pet_x=self._settings.pet_x,
            pet_y=self._settings.pet_y,
            pc_control_enabled=self._pc_control_cb.isChecked(),
            pc_routines=self._routines.toPlainText(),
            voice_typing_enabled=self._voice_typing_cb.isChecked(),
            voice_typing_script=self._vt_script.currentText(),
            voice_typing_mode=self._vt_mode.currentText(),
            voice_typing_continuous=self._vt_continuous_cb.isChecked(),
            voice_typing_hold=self._vt_hold.isChecked(),
            barge_in_enabled=self._barge_in_cb.isChecked(),
            offline_voice_commands_enabled=self._offline_voice_cb.isChecked(),
            shortcut_toggle_pet=self._sc_toggle_pet.text().strip() or "Ctrl+Shift+H",
            shortcut_toggle_voice=self._sc_toggle_voice.text().strip() or "Ctrl+Shift+V",
            shortcut_voice_typing=self._sc_voice_typing.text().strip() or "Ctrl+Shift+Space",
            shortcut_privacy_lock=self._sc_privacy_lock.text().strip() or "Ctrl+Shift+P",
            custom_shortcuts=list(self._custom_shortcuts_data),
            auto_start_windows=self._auto_start_cb.isChecked(),
            setup_completed=True,
        )


class DesktopPetApp(QObject):
    """Main orchestrator connecting PetWindow, ChatPopup, ScreenOverlay, GeminiLive, WakeWord & GhostMode."""

    def __init__(self, app: QApplication):
        super().__init__()
        self._settings_open = False
        self._app = app
        self._settings = load_settings()
        self._locked = self._settings.privacy_locked
        self._reviewing = False
        self._voice_image = self._text_image = self._diagnostic_mic = False
        self._sending = False

        # Core UI widgets
        self._pet = PetWindow(
            pet_size=self._settings.pet_size,
            sleep_timeout_sec=self._settings.sleep_timeout_seconds,
        )
        self._pet.place_default_position(self._settings.pet_x, self._settings.pet_y)

        self._chat = ChatPopup(
            pet_name=self._settings.pet_name,
            include_screen_default=self._settings.include_screen_default,
        )

        # Screen vision & global Shift+Drag neon underline overlay
        self._overlay = NeonUnderlineOverlay()
        self._shift_hook = GlobalShiftDragHook()

        # AI clients
        self._text_client = GeminiTextClient(self._settings)
        self._text_bridge = _TextStreamBridge()
        self._pc_bridge = _PCPlanBridge()
        pc_control.register_timer_callback(self._pc_bridge.timer_alert.emit)
        self._live = GeminiLiveManager(self._settings)
        self._fallback_voice = FallbackVoiceManager(self._settings)
        self._voice_typing = VoiceTypingManager(self._settings)
        self._mic_bar = dictation_ui.MicBar(self._voice_typing)
        self._typing_timer = QTimer(self)
        self._typing_timer.setInterval(55)
        self._typing_timer.timeout.connect(self._typing_tick)
        self._target = None
        self._typed = ""
        self._last_pc_cmd = ("", 0.0)
        self._live_uttr_buf = ""

        # Wake word & Auto-Ghost / Activity mood
        self._wake = WakeWordListener(
            model_name=self._settings.wake_word_model,
            threshold=self._settings.wake_word_threshold,
            settings_provider=lambda: self._settings,
        )
        self._ghost = GhostModeMonitor(ignore_hwnd_provider=self._own_hwnds)

        # System tray
        self._tray = self._create_tray()

        self._coach = companion.Coach()
        self._coach_timer = QTimer(self)
        self._coach_timer.setInterval(30000)
        self._coach_timer.setTimerType(Qt.PreciseTimer)
        self._coach_timer.timeout.connect(self._coach_tick)
        self._refresh_companion()
        self._wire_signals()
        self._update_privacy()

    def _own_hwnds(self):
        hwnds = []
        for widget in (self._pet, self._chat, self._overlay, self._mic_bar):
            try:
                hwnds.append(int(widget.winId()))
            except Exception:
                pass
        return hwnds

    def _create_tray(self) -> QSystemTrayIcon:
        icon_path = get_resource_path("assets/icon.ico")
        icon = QIcon(str(icon_path)) if icon_path.exists() else self._app.style().standardIcon(
            self._app.style().StandardPixmap.SP_ComputerIcon
        )
        tray = QSystemTrayIcon(icon, self._app)
        tray.setToolTip(f"{self._settings.pet_name} — AI Desktop Pet v{__version__}")

        menu = QMenu()
        act_voice = QAction("Toggle Live Voice (Click Pet)", menu)
        act_voice.triggered.connect(self.toggle_voice_session)
        menu.addAction(act_voice)

        act_vt = self._typing_tray = QAction("Voice Typing", menu)
        act_vt.triggered.connect(lambda: QTimer.singleShot(120,self.toggle_voice_typing))
        menu.addAction(act_vt)

        act_pet_vis = QAction("Show / Hide Pet", menu)
        act_pet_vis.triggered.connect(self.toggle_pet_visibility)
        menu.addAction(act_pet_vis)

        act_chat = QAction("Open / Hide Chat Popup", menu)
        act_chat.triggered.connect(self.toggle_chat_popup)
        menu.addAction(act_chat)

        qa_menu = menu.addMenu("Quick Actions")
        for label, prompt in QUICK_ACTIONS:
            act = QAction(label, qa_menu)
            act.triggered.connect(
                lambda _chk=False, lbl=label, p=prompt: self._run_tray_quick_action(lbl, p)
            )
            qa_menu.addAction(act)

        menu.addSeparator()

        self._panic_action = menu.addAction("Lock mic and screen   Ctrl+Shift+P")
        self._panic_action.triggered.connect(self._toggle_lock)

        menu.addAction("Companion & skins", lambda: self.open_settings(page=6))
        menu.addAction("Friendship & plans", lambda: self.open_settings(page=8))
        menu.addAction("Focus timer • 25 min", lambda: self._local("focus", "25"))
        menu.addAction("Toggle Do Not Disturb", lambda: self._local("dnd", ""))
        act_settings = QAction("Settings...", menu)
        act_settings.triggered.connect(self.open_settings)
        menu.addAction(act_settings)

        def measure():
            from src.performance import start_measurement
            start_measurement(performance)
            self._pet.show_bubble("Measuring CPU and RAM for 60s")

        performance = menu.addAction("Measure CPU and RAM (60s)")
        performance.triggered.connect(measure)

        act_reset_pos = QAction("Reset Pet Position", menu)
        act_reset_pos.triggered.connect(lambda: self._pet.place_default_position(-1, -1))
        menu.addAction(act_reset_pos)

        menu.addSeparator()

        act_quit = QAction("Quit Permanently", menu)
        act_quit.triggered.connect(self.shutdown)
        menu.addAction(act_quit)

        self._tray_menu = menu
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self.toggle_chat_popup()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )
        return tray

    def _wire_signals(self) -> None:
        # Pet interactions
        self._pet.left_clicked.connect(self.toggle_voice_session)
        self._pet.right_clicked.connect(self.toggle_chat_popup)
        self._pet.position_changed.connect(self._on_pet_moved)
        self._pet.hide_requested.connect(self.hide_pet)

        # Chat popup interactions
        self._chat.send_text_requested.connect(self._on_chat_send)
        self._chat.voice_toggle_requested.connect(self.toggle_voice_session)
        self._chat.settings_requested.connect(self.open_settings)
        self._chat.clear_history_requested.connect(self._text_client.clear_history)

        # Streaming text bridge
        self._text_bridge.chunk_ready.connect(self._on_text_chunk)
        self._text_bridge.done_ready.connect(self._on_text_done)
        self._text_bridge.error_ready.connect(self._on_text_error)

        # Shift + Drag global hook -> Neon overlay -> Gemini
        self._shift_hook.emergency.connect(self._emergency)
        self._shift_hook.drag_started.connect(self._begin_selection)
        self._shift_hook.drag_moved.connect(self._move_selection)
        self._shift_hook.drag_finished.connect(self._overlay.finish_stroke)
        self._overlay.highlight_captured.connect(self._on_highlight_captured)

        # Gemini Live voice callbacks
        self._live.state_changed.connect(self._on_live_state_changed)
        self._live.user_transcript.connect(self._collect_pc_text)
        self._live.reply_completed.connect(self._finish_pc_text)
        self._live.assistant_transcript.connect(self._chat.append_assistant_chunk)
        self._live.interrupted.connect(self._chat.finish_assistant_stream)
        self._live.turn_finished.connect(self._chat.finish_assistant_stream)
        self._live.turn_finished.connect(self._clear_pc_text)
        self._live.reply_completed.connect(self._voice_reward)
        self._live.status_message.connect(lambda msg: self._pet.show_bubble(msg, 2800))
        self._live.error_occurred.connect(self._on_live_error)
        self._live.quota_exhausted.connect(self._on_live_quota_exhausted)

        # Free Voice Fallback (Flash Audio+Vision + Edge-TTS / SAPI5)
        self._fallback_voice.state_changed.connect(self._on_live_state_changed)
        self._fallback_voice.assistant_reply.connect(self._on_fallback_reply)
        self._fallback_voice.local_command_handled.connect(
            lambda t, _msg: self._chat.append_user_message(f"{t} [Offline]")
        )
        self._fallback_voice.confirm_pc_action_requested.connect(self._on_fallback_confirm_pc_action)
        self._fallback_voice.status_message.connect(lambda msg: self._pet.show_bubble(msg, 3000))
        self._fallback_voice.error_occurred.connect(self._on_live_error)

        # Voice Typing / Dictation
        self._shift_hook.voice_typing_triggered.connect(self._typing_press)
        self._shift_hook.typing_released.connect(self._typing_release)
        self._shift_hook.typing_cancel.connect(self._voice_typing.stop)
        self._shift_hook.typing_click.connect(self._typing_click)
        self._shift_hook.toggle_pet_triggered.connect(self.toggle_pet_visibility)
        self._shift_hook.toggle_voice_triggered.connect(self.toggle_voice_session)
        self._shift_hook.custom_shortcut_triggered.connect(self._on_custom_shortcut)
        self._voice_typing.state_changed.connect(self._typing_state)
        self._voice_typing.text_ready.connect(self._on_voice_typing_text)
        self._voice_typing.action_ready.connect(self._on_voice_typing_action)
        self._voice_typing.status_message.connect(lambda msg: self._pet.show_bubble(msg, 2800))
        self._voice_typing.error_occurred.connect(self._on_live_error)
        self._pc_bridge.chat_plan_ready.connect(self._on_chat_pc_plan_ready)
        self._pc_bridge.live_plan_ready.connect(self._on_live_pc_plan_ready)
        self._pc_bridge.timer_alert.connect(self._on_pc_timer_alert)

        # Wake word detection
        self._wake.wake_detected.connect(self._on_wake_word_detected)
        self._wake.status_changed.connect(self._wake_status)

        # Auto-Ghost Mode & Context Moods
        self._ghost.fullscreen_changed.connect(self._pet.set_ghost_mode)
        self._ghost.activity_mood_changed.connect(self._pet.set_activity_mood)

    def start(self, play_launch_animation: bool = False) -> None:
        self._tray.show()
        self._apply_shortcuts()
        if not self._shift_hook.start():
            self._tray.showMessage("Privacy shortcut unavailable", "Use the tray menu to lock the microphone and screen.")

        self._ghost.configure(
            self._settings.auto_ghost_enabled,
            self._settings.context_moods_enabled,
        )
        self._ghost.start()

        if self._settings.offline_voice_commands_enabled:
            from src import local_stt
            local_stt.warmup_async()

        if self._settings.wake_word_enabled and not self._locked:
            self._wake.start()
        self._update_privacy()

        if play_launch_animation:
            from src.launch_animation import FuturisticLaunchOverlay
            self._launch_overlay = FuturisticLaunchOverlay(
                pet_name=self._settings.pet_name,
                skin=self._settings.skin,
                sound_enabled=self._settings.sound_cues_enabled,
            )
            self._launch_overlay.finished.connect(self._reveal_pet_after_launch)
            self._launch_overlay.start()
            return

        self._pet.show()
        self._show_startup_greeting()

    def _reveal_pet_after_launch(self) -> None:
        self._pet.show()
        self._pet.raise_()
        self._pet.touch_activity()
        self._pet.show_bubble(f"System Online! Hi, I'm {self._settings.pet_name}", 4200)

    def _show_startup_greeting(self) -> None:
        if not self._settings.effective_api_key():
            self._pet.show_bubble(f"Hi! I'm {self._settings.pet_name} (Offline Mode Ready)", 4500)
        else:
            hello = f"Hi! I'm {self._settings.pet_name}"
            if companion.level(self._settings) >= 16:
                hello = f"Welcome back, buddy! • Lv {companion.level(self._settings)}"
            self._pet.show_bubble(hello, 3000)

    def _on_pet_moved(self, x: int, y: int) -> None:
        self._settings.pet_x = x
        self._settings.pet_y = y
        save_settings(self._settings)
        if self._chat.isVisible():
            self._chat.anchor_next_to(self._pet.frameGeometry())

    def toggle_chat_popup(self) -> None:
        self._pet.touch_activity()
        if self._chat.isVisible():
            self._chat.hide()
        else:
            self._chat.anchor_next_to(self._pet.frameGeometry())
            self._chat.show()
            self._chat.raise_()
            self._chat.activateWindow()

    def _update_privacy(self):
        allowed = not self._locked and self._settings.screen_mode != "Privacy Mode"
        self._chat._screen_btn.setEnabled(allowed)
        if not allowed:
            self._chat._screen_btn.setChecked(False)
        self._chat._voice_btn.setEnabled(not self._locked)
        self._panic_action.setText("Resume mic and screen…" if self._locked else "Lock mic and screen   Ctrl+Shift+P")
        if self._locked:
            message = "Privacy lock • microphone and screen off"
        elif self._text_image or self._voice_image:
            message = "Approved image in use"
        elif self._diagnostic_mic or self._live.is_active() or self._fallback_voice.is_active() or self._voice_typing.is_active() or self._wake.is_running():
            message = "Voice or local wake word active"
        else:
            message = "Screen sharing off"
        self._tray.setToolTip(f"{self._settings.pet_name} • {message}")

    def _emergency(self):
        if self._locked:
            return
        self._live_uttr_buf = ""
        self._locked = self._settings.privacy_locked = True
        self._coach.reset()
        self._overlay.hide()
        self._text_client.cancel_images()
        self._text_client.clear_history()
        self._live.stop_session()
        self._live._resumption_handle = None
        self._fallback_voice.stop()
        self._voice_typing.stop()
        self._wake.pause()
        for dialog in QApplication.topLevelWidgets():
            if isinstance(dialog, QDialog) and dialog.isVisible():
                dialog.reject()
        self._wake.stop()
        self._chat.set_voice_active(False)
        self._voice_image = self._text_image = self._diagnostic_mic = False
        self._update_privacy()
        self._pet.show_bubble("Privacy lock • resume in tray", 5000)
        try:
            save_settings(self._settings)
        except OSError:
            self._pet.show_bubble("Locked for this run only")

    def _toggle_lock(self):
        if not self._locked:
            self._emergency()
            return
        if self._reviewing or self._settings_open:
            return
        if QMessageBox.question(None, "Resume", "Restore your mic and screen permissions?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._settings.privacy_locked = self._locked = False
            if self._settings.wake_word_enabled:
                self._wake.start()
            self._update_privacy()
            try:
                save_settings(self._settings)
            except OSError:
                self._pet.show_bubble("Resume applies to this run only")

    def _begin_selection(self, x, y):
        if not (self._locked or self._reviewing or self._settings_open or self._settings.screen_mode == "Privacy Mode"):
            self._overlay.start_stroke(x, y)

    def _move_selection(self, x, y):
        if self._overlay.isVisible():
            self._overlay.add_point(x, y)

    def _review(self, points=None, voice=False):
        """Capture screen directly (zero popup) unless review_before_sharing is enabled."""
        if self._locked or self._reviewing or self._settings_open or self._settings.screen_mode == "Privacy Mode":
            self._pet.show_bubble("Screen sharing unavailable")
            return None
        self._reviewing = True
        visible = self._chat.isVisible()
        if visible:
            self._chat.hide()
            QApplication.processEvents()
        try:
            if self._settings.review_before_sharing:
                return request_image(self, points, voice)
            QApplication.processEvents()
            if sys.platform == "win32":
                try:
                    import ctypes
                    ctypes.windll.dwmapi.DwmFlush()
                except Exception:
                    pass
                time.sleep(0.04)
            return capture_direct_screen(points)
        except Exception as exc:
            logger.warning("Screen capture failed: %s", exc)
            self._pet.show_bubble(str(exc) if isinstance(exc, privacy.Denied) else "Screen capture failed")
            return None
        finally:
            self._reviewing = False
            if visible:
                self._chat.show()

    def toggle_voice_session(self) -> None:
        if self._voice_typing.is_active():
            self._voice_typing.finish()
            return
        if self._locked or self._reviewing or self._settings_open:
            self._pet.show_bubble("Mic unavailable • check privacy")
            return
        self._pet.touch_activity()
        if self._live.is_active() or self._fallback_voice.is_active():
            # If AI is currently speaking and barge-in is enabled, single click interrupts speech cleanly
            if self._settings.barge_in_enabled:
                if self._live.is_speaking():
                    self._live.interrupt_speech()
                    return
                if self._fallback_voice.is_speaking():
                    self._fallback_voice.interrupt_speech()
                    return
            play_audio_cue("cue_listen_stop.wav", self._settings.sound_cues_enabled)
            self._live.stop_session()
            self._fallback_voice.stop()
            self._voice_typing.stop()
            self._wake.resume()
            self._chat.set_voice_active(False)
            self._pet.show_bubble("Voice off", 1800)
            return

        has_api = bool(self._settings.effective_api_key())
        if not has_api and not (self._settings.offline_voice_commands_enabled and self._settings.pc_control_enabled):
            self._pet.flash_surprised()
            self.open_settings()
            return

        play_audio_cue("cue_wake.wav", self._settings.sound_cues_enabled)
        self._wake.pause()
        self._chat.set_voice_active(True)
        if self._settings.prefer_fallback_voice or not has_api:
            self._fallback_voice.start_turn()
        else:
            self._live.start_session()
        self._update_privacy()

    def _typing_click(self,x,y):
        if self._voice_typing.is_active() and not dictation_ui.over_bar(self._mic_bar,x,y):
            self._voice_typing.stop()
            self._pet.show_bubble("Typing cancelled • cursor moved",2000)

    def _typing_press(self):
        self.toggle_voice_typing(self._settings.voice_typing_hold)

    def _typing_release(self):
        s = self._voice_typing.session
        if s and s.hold:
            self._voice_typing.finish()

    def _typing_state(self,state):
        if state=="idle":
            self._typing_timer.stop()
            self._mic_bar.hide()
            self._target = None
            self._typed = ""
        self._on_live_state_changed(state)

    def _typing_tick(self):
        s = self._voice_typing.session
        if not s:
            return
        if self._locked or dictation_ui.focus()!=self._target:
            self._voice_typing.stop()
            self._pet.show_bubble("Typing cancelled • focus changed",2400)
            return
        self._mic_bar.update_state(s)
        if dictation_ui.modifiers():
            if s.finish.is_set():
                self._mic_bar.status.setText("Release shortcut keys")
            return
        self._voice_typing.poll()

    def toggle_voice_typing(self,hold=False) -> None:
        if self._settings_open or self._reviewing:
            return
        if self._locked:
            self._pet.show_bubble("Privacy lock is on")
            return
        if not self._settings.voice_typing_enabled:
            self._pet.show_bubble("Enable Voice Typing in Settings", 2500)
            return
        if self._voice_typing.is_active():
            self._voice_typing.finish()
            return
        if not self._settings.effective_api_key():
            from src import local_stt
            if not local_stt.is_available():
                self._pet.show_bubble("Add Gemini API Key or faster-whisper for Voice Typing", 3200)
                self.open_settings()
                return
        if self._live.is_active():
            self._live.stop_session()
        if self._fallback_voice.is_active():
            self._fallback_voice.stop()
        self._target = dictation_ui.focus()
        if not self._target:
            self._pet.show_bubble("Click in a text field first",2200)
            return
        from src.screen_overlay import _active_window_title
        self._wake.pause()
        self._typed = ""
        self._voice_typing.start_dictation(_active_window_title(),hold)
        self._mic_bar.present(self._voice_typing.session)
        self._typing_timer.start()

    def _on_voice_typing_text(self, text: str) -> None:
        if self._locked or not text or not self._target:
            return
        if self._typed and not self._typed[-1].isspace() and text[0] not in "\n,.!?;:।":
            text = " " + text
        if dictation_ui.insert(text,self._target):
            self._typed = (self._typed+text)[-1500:]
        else:
            self._voice_typing.stop()
            self._pet.show_bubble("Typing stopped • check cursor or app permissions",3000)

    def _on_voice_typing_action(self, action: str) -> None:
        if self._locked or not action or not self._target or dictation_ui.focus()!=self._target:
            self._voice_typing.stop()
            return
        if action=="delete_sentence":
            ok = dictation_ui.delete_sentence(self._typed,self._target)
        else:
            ok = execute_dictation_key_action(action)
        if ok:
            self._typed = ""
        labels = {
            "delete_sentence": "Deleted last sentence",
            "enter": "Sent (Enter)",
            "undo": "Undo",
            "delete_word": "Deleted word",
            "select_all": "Selected all",
            "clear_all": "Cleared",
        }
        if ok:
            self._pet.show_bubble(labels.get(action, action), 1800)
        else:
            self._pet.show_bubble("Voice edit action failed", 2200)

    def _on_fallback_confirm_pc_action(self, transcript, actions):
        if not self._locked and self._settings.pc_control_enabled:
            msg = self._run_pc_actions(actions)
            self._chat.append_system_note(f"PC Control • {msg}")

    def _run_pc_action(self, action, from_chat=False):
        if self._locked or not self._settings.pc_control_enabled:
            return False, "PC control disabled"
        kind = action.kind
        if kind in ("buttons","button","screenshot") and self._settings.screen_mode == "Privacy Mode":
            return False, "Screen access disabled"
        label = action.label
        if kind in ("button","buttons"):
            win = pc_plus.target_window(self._settings.blocked_apps)
            label += f" in {win.app} — {win.title}"
        if kind=="mouse" and action.needs_confirm:
            import win32api, win32gui
            pos = win32api.GetCursorPos()
            hwnd = win32gui.WindowFromPoint(pos)
            label += f" at {pos}"
        if action.needs_confirm or kind in ("buttons","screenshot","find_file"):
            box = QMessageBox(self._chat if from_chat else None)
            box.setWindowTitle("Confirm PC Action")
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(f"{label}?")
            box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            box.setDefaultButton(QMessageBox.StandardButton.No)
            box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            if box.exec() != QMessageBox.StandardButton.Yes or self._locked or not self._settings.pc_control_enabled:
                return False, f"Cancelled: {label}"
        if kind in ("button","buttons"):
            if pc_plus.target_window(self._settings.blocked_apps)!=win:
                return False,"Target changed"
            return pc_plus.buttons(win.handle,action.target)
        if kind=="mouse" and action.needs_confirm:
            if not hwnd or win32gui.WindowFromPoint(pos)!=hwnd:
                return False,"Mouse target changed"
            win32api.SetCursorPos(pos)
        return pc_plus.attempt(action,pc_control.execute_pc_action)

    def _run_pc_actions(self, actions, from_chat=False):
        if getattr(self,"_pc_busy",False):
            return "Another PC action is pending"
        self._pc_busy=True
        try:
            msg=pc_plus.sequence(actions,lambda a:self._run_pc_action(a,from_chat))
        except Exception as exc:
            msg=f"Stopped: {exc}"
        finally:
            self._pc_busy=False
        self._pet.show_bubble(msg[:110],3000)
        return msg

    def _on_pc_timer_alert(self, msg: str) -> None:
        play_audio_cue("cue_wake.wav", self._settings.sound_cues_enabled)
        if not self._pet.isVisible():
            self.show_pet()
        self._pet.show_bubble(msg, 5000)
        self._chat.append_system_note(f"Timer • {msg}")

    def _on_live_pc_plan_ready(self, plan: object) -> None:
        if self._locked or not self._settings.pc_control_enabled:
            return
        if not isinstance(plan, pc_ai_planner.AIPlanResult) or plan.mode != "actions" or not plan.actions:
            return
        now = time.monotonic()
        sig = "|".join(f"{a.kind}:{a.target}" for a in plan.actions)
        if self._last_pc_cmd[0] == sig and (now - self._last_pc_cmd[1]) < 3.5:
            return
        self._last_pc_cmd = (sig, now)
        msg = self._run_pc_actions(plan.actions, from_chat=False)
        self._chat.append_system_note(f"Smart PC Control • {msg}")

    def _clear_pc_text(self):
        self._live_uttr_buf = ""

    def _collect_pc_text(self,text):
        self._chat.append_user_message(text)
        if not self._locked and self._settings.pc_control_enabled:
            self._live_uttr_buf += " " + text

    def _finish_pc_text(self):
        buf = self._live_uttr_buf.strip()
        self._live_uttr_buf = ""
        if not buf or self._locked or not self._settings.pc_control_enabled:
            return
        now = time.monotonic()
        actions = pc_control.parse_pc_commands(buf,self._settings.pc_routines)
        if actions:
            sig = "|".join(f"{a.kind}:{a.target}" for a in actions)
            if self._last_pc_cmd[0] == sig and (now - self._last_pc_cmd[1]) < 3.0:
                return
            self._last_pc_cmd = (sig, now)
            self._live_uttr_buf = ""
            msg = self._run_pc_actions(actions, from_chat=False)
            self._chat.append_system_note(f"PC Control • {msg}")
            return

        # Layer 2 (Smart AI Router only when phrase looks like a PC intent)
        if (
            len(buf.split()) >= 2
            and self._settings.effective_api_key()
            and pc_ai_planner.looks_like_possible_pc_intent(buf)
        ):
            settings_snap = self._settings
            threading.Thread(
                target=lambda q=buf, s=settings_snap: self._pc_bridge.live_plan_ready.emit(
                    pc_ai_planner.plan_pc_actions(q, s)
                ),
                daemon=True,
                name="LivePCPlanner",
            ).start()

    def _wake_status(self, message):
        QTimer.singleShot(100, self._update_privacy)

    def _apply_shortcuts(self) -> None:
        s = self._settings
        self._typing_tray.setText("Voice Typing   "+s.shortcut_voice_typing)
        self._shift_hook.configure_shortcuts(
            {
                "privacy_lock": s.shortcut_privacy_lock,
                "voice_typing": s.shortcut_voice_typing,
                "toggle_pet": s.shortcut_toggle_pet,
                "toggle_voice": s.shortcut_toggle_voice,
            },
            s.custom_shortcuts,
        )

    def hide_pet(self) -> None:
        if self._chat.isVisible():
            self._chat.hide()
        self._pet.hide()
        self._tray.showMessage(
            self._settings.pet_name,
            f"Pet hidden • Say wake word or press {self._settings.shortcut_toggle_pet} to bring back.",
            QSystemTrayIcon.MessageIcon.Information,
            2600,
        )

    def show_pet(self) -> None:
        self._pet.show()
        self._pet.raise_()
        self._pet.touch_activity()

    def toggle_pet_visibility(self) -> None:
        if self._pet.isVisible():
            self.hide_pet()
        else:
            self.show_pet()
            self._pet.show_bubble("I'm back!", 1800)

    def _on_custom_shortcut(self, command: str) -> None:
        if self._locked or not command:
            return
        if not self._pet.isVisible():
            self.show_pet()
        actions = pc_control.parse_pc_commands(command,self._settings.pc_routines)
        if actions:
            msg = self._run_pc_actions(actions, from_chat=False)
            self._chat.append_system_note(f"Shortcut • {msg}")
        else:
            if not self._chat.isVisible():
                self.toggle_chat_popup()
            self._chat.append_user_message(command)
            self._on_chat_send(command, False)

    def _on_wake_word_detected(self, model_name: str, score: float) -> None:
        if self._settings_open or self._reviewing or self._locked:
            return
        logger.info("Wake word detected: %s (%.2f)", model_name, score)
        if not self._pet.isVisible():
            self.show_pet()
        self._pet.touch_activity()
        if not (self._live.is_active() or self._fallback_voice.is_active() or self._voice_typing.is_active()):
            self._pet.show_bubble(f"Yes? ({self._settings.pet_name} listening)", 2500)
            self.toggle_voice_session()

    def _on_highlight_captured(self, points):
        if self._locked or self._reviewing or self._settings_open or self._settings.screen_mode == "Privacy Mode":
            return
        if not self._settings.effective_api_key():
            self.open_settings()
            return
        if self._fallback_voice.is_active():
            self._pet.show_bubble("Finish the voice turn first")
            return
        bundle = self._review(points, True)
        if bundle is None or self._locked:
            return
        self._voice_image = True
        self._update_privacy()
        self._wake.pause()
        self._chat.set_voice_active(True)
        self._pet.show_bubble("Screen dekha — bata raha hu!", 2200)
        hint = "The user just underlined/highlighted something in neon cyan on their screen. Immediately explain or answer about what they underlined in a short, clear spoken reply right now."
        if self._settings.prefer_fallback_voice:
            self._fallback_voice.start_turn(bundle=bundle, prompt_hint=hint)
        else:
            self._live.send_screen_bundle(bundle, prompt_hint=hint)

    def _run_tray_quick_action(self, label: str, prompt: str) -> None:
        if not self._chat.isVisible():
            self.toggle_chat_popup()
        self._chat.append_user_message(label)
        self._on_chat_send(prompt, True)

    def _refresh_companion(self):
        s = self._settings
        self._pet.set_companion(s.skin, companion.level(s))
        self._chat.avatar.setPixmap(QPixmap(str(skins.path(s.skin, "idle"))).scaled(
            36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self._schedule()

    def _schedule(self):
        s = self._settings
        if s.tracking or s.reminders.strip() or self._coach.focus_until:
            if not self._coach_timer.isActive():
                self._coach_timer.start()
        else:
            self._coach_timer.stop()

    def _save_progress(self):
        try:
            save_settings(self._settings)
        except OSError:
            self._pet.show_bubble("Could not save local progress")
            return False
        return True

    def _reward(self, event):
        s = self._settings
        before = companion.level(s)
        if self._locked or not companion.award(s,event):
            return
        self._save_progress()
        n = companion.level(s)
        self._pet.set_companion(s.skin, n)
        if n>=6 and not s.dnd:
            self._pet.celebrate()
        if n>before:
            self._chat.append_system_note(f"Level {n} • {companion.tier(n)[1]}")

    def _voice_reward(self):
        self._reward("voice")

    def _alert(self, text):
        self._pet.show_bubble(text, 6500)
        self._tray.showMessage(self._settings.pet_name, text)

    def _coach_tick(self):
        s, coach = self._settings, self._coach
        if self._locked or self._reviewing or self._settings_open:
            coach.reset()
            return
        now = datetime.now()
        active = not (self._live.is_active() or self._fallback_voice.is_active() or self._sending)
        quiet = s.dnd or self._pet._is_ghost or not active
        kind = None
        if s.tracking:
            try:
                kind = companion.current_category(s, self._own_hwnds())
            except Exception:
                kind = None
            tip, changed = coach.sample(s,kind,now)
            quiet = quiet or kind is None
            if changed:
                self._save_progress()
            if tip and not quiet:
                self._alert(tip)
        if coach.focus_until and time.monotonic()>=coach.focus_until:
            coach.focus_until = 0
            self._reward("focus")
            if not quiet:
                self._alert("Focus session complete!")
        if not quiet and not coach.focus_until:
            note = companion.due(s,now)
            if note:
                self._save_progress()
                self._alert(note)
        self._schedule()

    def _local(self, action, arg):
        s = self._settings
        reply = self._chat.append_system_note
        if action == "buddy":
            self.open_settings(page=8)
            return
        if action == "recap":
            draft = self._text_client.recap_draft()
            if not draft:
                reply("No recent text-only chat to summarize.")
                return
            self.open_settings(memory_page=True, draft=draft)
            return
        if action == "continue":
            if not s.memory_enabled or not s.recap:
                reply("Enable memory and approve a recap with /recap first.")
                return
            self._on_chat_send("Continue from my approved previous discussion. Suggest the next step.",False)
            return
        if action == "focus":
            if arg and (not arg.isdecimal() or len(arg)>3 or not 1<=int(arg)<=180):
                reply("Try /focus 25 • choose 1 to 180 minutes.")
                return
            mins = int(arg or 25)
            self._coach.start_focus(mins)
            self._schedule()
            self._pet.show_bubble(f"Focus • {mins} min")
            reply(f"Focus started for {mins} min. Use /stopfocus to cancel.")
            return
        if action=="stopfocus":
            self._coach.focus_until = 0
            self._schedule()
            reply("Focus timer stopped.")
            return
        if action=="tasks":
            reply("\n".join(f"{i}. {v}" for i,v in enumerate(s.tasks,1)) or "Use /task or /goal to add a local plan.")
            return
        if action=="done":
            if not arg.isdecimal() or len(arg)>2 or not 1<=int(arg)<=len(s.tasks):
                reply("Check /tasks and use /done 1.")
                return
            item = s.tasks.pop(int(arg)-1)
            event = "goal" if item.casefold().startswith("goal ") else "task"
            if not s.friendship or self._locked or s.xp>=9900:
                self._save_progress()
            else:
                self._reward(event)
            reply("Completed • "+item)
            return
        if action=="dnd":
            s.dnd = not s.dnd
            msg = "Do Not Disturb " + ("on" if s.dnd else "off")
            self._pet.show_bubble(msg)
        else:
            if not arg or len(arg)>140 or memory.SECRET.search(arg):
                reply("Use a short non-sensitive description.")
                return
            if action=="remind":
                try:
                    stamp,_ = companion.reminder(arg)
                    if stamp<=datetime.now() or len(s.reminders.splitlines())>=50:
                        raise ValueError()
                except ValueError:
                    reply("Try /remind YYYY-MM-DD HH:MM message with a future local date. Limit 50.")
                    return
                s.reminders = (s.reminders+"\n"+arg).strip()
                msg = "Local reminder added."
            else:
                if len(s.tasks)>=50:
                    reply("Finish or remove a task first.")
                    return
                s.tasks.append(action.title()+"   "+arg)
                msg = "Added locally. Use /tasks to review."
        self._schedule()
        if self._save_progress():
            reply(msg)

    def _memory_command(self, action, value):
        if action == "show":
            self.open_settings(memory_page=True)
            return
        try:
            notes = memory.edit(self._settings.memory_notes, action, value)
            enabled = self._settings.memory_enabled
            if action == "add" and not enabled:
                confirm = QMessageBox.question(
                    self._chat, "Enable memory?",
                    "Store notes in plain text on this PC and include all saved notes in "
                    "Gemini chat and voice requests? Avoid sensitive details.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)
                if confirm != QMessageBox.StandardButton.Yes:
                    self._chat.append_system_note("Memory unchanged.")
                    return
                enabled = True
            updated = replace(self._settings, memory_notes=notes, memory_enabled=enabled)
            save_settings(updated)
            set_windows_autostart(updated.auto_start_windows)
        except ValueError as exc:
            self._chat.append_system_note(str(exc))
            return
        except OSError:
            self._chat.append_system_note("Could not write settings. Memory unchanged.")
            return
        self._apply_profile(updated)
        self._chat.append_system_note("Memory updated. Use /memory to review saved notes.")

    def _apply_profile(self, updated):
        old = self._settings
        self._live.stop_session()
        self._fallback_voice.stop()
        self._voice_typing.stop()
        if (updated.effective_api_key() != old.effective_api_key() or
                updated.memory_notes != old.memory_notes or updated.memory_enabled != old.memory_enabled or
                updated.recap != old.recap):
            self._text_client.clear_history()
        self._text_client.cancel_images()
        self._settings = updated
        self._text_client.update_settings(updated)
        self._live.update_settings(updated)
        self._fallback_voice.update_settings(updated)
        self._voice_typing.update_settings(updated)
        if (old.tracking != updated.tracking or old.ignore_apps != updated.ignore_apps or
                old.study_hours != updated.study_hours):
            self._coach.reset()
        self._refresh_companion()

    def _on_chat_send(self, prompt: str, include_screen: bool) -> None:
        match = companion.local_command(prompt)
        if match:
            self._local(match[1].lower(), (match[2] or "").strip())
            return
        cmd = memory.command(prompt)
        if cmd:
            self._memory_command(*cmd)
            return
        if self._settings.pc_control_enabled and not self._locked and not include_screen:
            pc_actions = pc_control.parse_pc_commands(prompt,self._settings.pc_routines)
            if pc_actions:
                msg = self._run_pc_actions(pc_actions, from_chat=True)
                self._chat.begin_assistant_stream()
                self._chat.append_assistant_chunk(msg)
                self._chat.finish_assistant_stream()
                return
            if (
                not self._sending
                and not self._reviewing
                and self._settings.effective_api_key()
                and pc_ai_planner.looks_like_possible_pc_intent(prompt)
            ):
                self._sending = True
                self._pet.touch_activity()
                self._pet.set_core_state("thinking")
                self._pet.show_bubble("Checking PC action...", 0)
                self._chat.set_busy(True)
                settings_snap = self._settings
                threading.Thread(
                    target=lambda q=prompt, s=settings_snap: self._pc_bridge.chat_plan_ready.emit(
                        q, pc_ai_planner.plan_pc_actions(q, s)
                    ),
                    daemon=True,
                    name="ChatPCPlanner",
                ).start()
                return
        if self._sending or self._reviewing:
            self._pet.show_bubble("Finish the current request first")
            return
        bundle = None
        if include_screen:
            if not self._settings.effective_api_key():
                self.open_settings()
                return
            bundle = self._review()
            if bundle is None or self._locked:
                self._chat.append_system_note("Nothing sent. Screen sharing cancelled or blocked.")
                return
        self._sending = True
        self._text_image = bundle is not None
        self._update_privacy()
        self._pet.touch_activity()
        self._pet.set_core_state("thinking")
        self._pet.show_bubble("Thinking...", 0)
        self._chat.set_busy(True)

        self._chat.begin_assistant_stream()
        self._text_client.stream_reply(
            prompt=prompt,
            capture=bundle,
            on_chunk=self._text_bridge.chunk_ready.emit,
            on_done=self._text_bridge.done_ready.emit,
            on_error=self._text_bridge.error_ready.emit,
        )

    def _on_chat_pc_plan_ready(self, prompt: str, plan: object) -> None:
        if (
            isinstance(plan, pc_ai_planner.AIPlanResult)
            and plan.mode == "actions"
            and plan.actions
            and not self._locked
        ):
            msg = self._run_pc_actions(plan.actions, from_chat=True)
            reply_text = msg
            self._chat.begin_assistant_stream()
            self._chat.append_assistant_chunk(reply_text)
            self._chat.finish_assistant_stream()
            self._sending = False
            self._pet.set_core_state("idle")
            self._chat.set_busy(False)
            return
        # Not a PC action -> continue seamlessly to normal Gemini Flash chat stream
        self._pet.show_bubble("Thinking...", 0)
        self._chat.begin_assistant_stream()
        self._text_client.stream_reply(
            prompt=prompt,
            capture=None,
            on_chunk=self._text_bridge.chunk_ready.emit,
            on_done=self._text_bridge.done_ready.emit,
            on_error=self._text_bridge.error_ready.emit,
        )

    def _on_text_chunk(self, chunk: str) -> None:
        self._pet.set_core_state("speaking")
        self._chat.append_assistant_chunk(chunk)

    def _on_text_done(self, full_reply: str) -> None:
        if full_reply.strip():
            self._reward("chat")
        self._chat.finish_assistant_stream()
        self._sending = self._text_image = False
        self._update_privacy()
        self._chat.set_busy(False)
        self._pet.set_core_state("idle")
        self._pet.show_bubble("Done!", 1600)
        lowered = full_reply.lower()
        if any(w in lowered for w in ("error", "exception", "traceback", "crash")):
            self._pet.flash_surprised(2800)

    def _on_text_error(self, err: str) -> None:
        self._chat.finish_assistant_stream()
        self._chat.append_system_note(f"Error: {err}")
        self._sending = self._text_image = False
        self._update_privacy()
        self._chat.set_busy(False)
        self._pet.set_core_state("idle")
        self._pet.flash_surprised(3000)
        self._pet.show_bubble("See chat for details", 3500)

    def _on_live_state_changed(self, state: str) -> None:
        if state == "idle":
            self._voice_image = False
            QTimer.singleShot(100, self._update_privacy)
        self._update_privacy()
        if self._locked:
            self._pet.set_core_state("idle")
            return
        self._pet.set_core_state(state)
        if state == "idle":
            self._chat.set_voice_active(False)
            if not self._voice_typing.is_active():
                self._wake.resume()
        elif state == "speaking":
            self._chat.set_status("Speaking", "#34D399")
        elif state == "listening":
            self._chat.set_status("Listening", "#A5B4FC")
        elif state == "thinking":
            self._chat.set_status("Thinking", "#FACC15")

    def _on_live_quota_exhausted(self, bundle, prompt_hint: str) -> None:
        if self._locked or self._live._stop_event.is_set():
            return
        self._chat.append_system_note(
            "Live unavailable. Switching to recorded voice + TTS. Please repeat your question."
        )
        self._chat.set_voice_active(True)
        self._fallback_voice.start_turn(bundle=bundle, prompt_hint=prompt_hint)

    def _on_fallback_reply(self, reply: str) -> None:
        self._voice_reward()
        self._chat.begin_assistant_stream()
        self._chat.append_assistant_chunk(reply)
        self._chat.finish_assistant_stream()

    def _on_live_error(self, err: str) -> None:
        if not self._chat.isVisible():
            self.toggle_chat_popup()
        self._chat.append_system_note(err + " You can type your question here.")
        self._chat.set_voice_active(False)
        self._pet.set_core_state("idle")
        self._pet.flash_surprised(3000)
        self._pet.show_bubble("Voice error — check Chat", 3500)
        self._wake.resume()

    def _mic_test(self, active):
        self._diagnostic_mic = active
        self._update_privacy()

    def open_settings(self, *, memory_page=False, page=0, draft=None) -> None:
        if self._reviewing or self._settings_open:
            return
        if self._chat.isVisible():
            self._chat.hide()
        self._voice_typing.stop()
        dlg = SettingsDialog(self._settings, parent=self._pet)
        dlg._sidebar.setCurrentRow(4 if memory_page else page)
        if draft is not None:
            dlg._recap.setPlainText(draft)
            dlg._recap.setFocus()
        mood = self._pet._resolve_sprite_key().title()
        dlg.prefs.rank.setText(dlg.prefs.rank.text() + "   •   " + mood)
        dlg.mic_test.connect(self._mic_test)
        dlg.quit_requested.connect(self.shutdown)
        dlg._mic_allowed = not self._locked and not (self._live.is_active() or self._fallback_voice.is_active())
        dlg._mic_btn.setEnabled(dlg._mic_allowed)
        self._settings_open = True
        self._wake.pause()
        try:
            accepted = dlg.exec() == QDialog.DialogCode.Accepted
        finally:
            self._settings_open = False
            self._mic_test(False)
            if not self._live.is_active() and not self._fallback_voice.is_active():
                self._wake.resume()
        updated = dlg.build_updated_settings() if accepted else None
        dlg.deleteLater()
        if accepted:
            try:
                save_settings(updated)
            except OSError:
                QMessageBox.warning(self._pet, "Settings", "Changes could not be saved.")
                return
            if any(getattr(updated,k)!=getattr(self._settings,k) for k in
                   ("mic_name","mic_sensitivity","mic_floor","audio_mode")):
                self._wake.stop()
            self._apply_profile(updated)

            self._pet.set_pet_size(updated.pet_size)
            self._chat.set_pet_name(updated.pet_name)
            self._tray.setToolTip(f"{updated.pet_name} — AI Desktop Pet v{__version__}")
            self._ghost.configure(updated.auto_ghost_enabled, updated.context_moods_enabled)
            self._apply_shortcuts()

            self._wake.configure(updated.wake_word_model, updated.wake_word_threshold)
            if updated.wake_word_enabled and not self._locked:
                self._wake.start()
            else:
                self._wake.stop()

            self._update_privacy()
            self._pet.show_bubble("Settings saved!", 2000)

    def shutdown(self) -> None:
        self._text_client.cancel_images()
        self._live.stop_session()
        self._fallback_voice.stop()
        self._voice_typing.stop()
        self._wake.stop()
        self._shift_hook.stop()
        self._ghost.stop()
        self._tray.hide()
        self._app.quit()


def _acquire_single_instance(app_key: str) -> Optional[QLocalServer]:
    """Ensure only one instance of DesktopPetAI runs at a time."""
    socket = QLocalSocket()
    socket.connectToServer(app_key)
    if socket.waitForConnected(200):
        socket.disconnectFromServer()
        return None
    QLocalServer.removeServer(app_key)
    server = QLocalServer()
    if server.listen(app_key):
        return server
    return None


def main() -> int:
    _enable_windows_dpi_awareness()

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setQuitOnLastWindowClosed(False)

    icon_path = get_resource_path("assets/icon.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    lock_server = _acquire_single_instance("DesktopPetAI_SingleInstance_v1")
    if lock_server is None:
        QMessageBox.information(
            None,
            __app_name__,
            "DesktopPetAI is already running in your system tray.",
        )
        return 0

    play_intro = False
    initial = load_settings()
    if not initial.setup_completed:
        from src.setup_wizard import SetupWizardDialog
        wizard = SetupWizardDialog(initial)
        wizard.exec()
        configured = wizard.build_settings()
        save_settings(configured)
        set_windows_autostart(configured.auto_start_windows)
        play_intro = True

    controller = DesktopPetApp(app)
    controller.start(play_launch_animation=play_intro)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
