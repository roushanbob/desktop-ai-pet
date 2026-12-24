"""Entry point, DPI awareness, system tray, premium Settings UI, and orchestrator for AI Desktop Companion Pet."""

from __future__ import annotations

from dataclasses import replace
import logging
import time
from datetime import datetime, timedelta

import sys
import threading
from pathlib import Path
from typing import Optional

if not getattr(sys, "frozen", False):
    _repo_root = str(Path(__file__).resolve().parent.parent)
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)

from PySide6.QtCore import QObject, Qt, Signal, QTimer, QEventLoop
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
    QInputDialog,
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

from src import automation, pet_queue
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
from src import pc_ai_planner, pc_control, pc_plus, pc_targets, app_catalog
from src import dictation_ui, daily, dictation_edits, smart_reminders as smart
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


def _pc_background(function):
    """Keep Qt object ownership on the UI thread while Windows calls run."""
    from concurrent.futures import Future
    result = Future()

    def worker():
        try:
            result.set_result(function())
        except BaseException as error:
            result.set_exception(error)

    thread = threading.Thread(target=worker, daemon=True, name="PCAction")
    thread.start()
    if not result.done():
        loop = QEventLoop()
        timer = QTimer(loop)
        timer.timeout.connect(lambda: loop.quit() if result.done() else None)
        timer.start(10)
        loop.exec()
        timer.stop()
    if not result.done():
        raise RuntimeError("PC operation interrupted")
    return result.result()


class _PCPlanBridge(QObject):
    """Marshals background Layer 2 AI PC-action plans & timer alerts onto the Qt main thread."""

    chat_plan_ready = Signal(str, object)
    live_plan_ready = Signal(object)
    timer_alert = Signal(str)


class _ApiTestBridge(QObject):
    result_ready = Signal(int, object, str, bool)


from src.settings_controls import DropDown, Switch, Choice, ShortcutButton, add_presets

SETTINGS_QSS = """
QDialog {
    background-color: #111215;
    color: #F3F4F6;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
}
QLabel { color: #E5E7EB; }
QWidget#SettingsPage, QScrollArea > QWidget > QWidget { background: #111215; }
QPushButton, QDateEdit { background:#252936; color:#F3F4F6; border:1px solid #394051; padding:7px; border-radius:7px; }
QPushButton:hover { border-color:#818CF8; }
QPushButton:disabled { color:#858B99; }
QListWidget { background:#16181D; color:#E5E7EB; }
QListWidget::item:selected { background:#4F46E5; }
QCalendarWidget QAbstractItemView { background:#181B22; color:#E5E7EB; selection-background-color:#4F46E5; }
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
    width: 34px;
    height: 19px;
    border-radius: 10px;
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

    recording = Signal(bool)
    mic_test = Signal(bool)
    quit_requested = Signal()

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{__app_name__} — Settings")
        self.setMinimumSize(780, 560)
        self.resize(880, min(700, self.screen().availableGeometry().height()-60))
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
        for i in range(self._stack.count()):
            page = self._stack.widget(i)
            if not isinstance(page, QScrollArea):
                self._stack.removeWidget(page)
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setWidget(page)
                self._stack.insertWidget(i, scroll)
            else:
                scroll = page
            scroll.widget().setObjectName("SettingsPage")
        self._stack.widget(8).widget().setMinimumHeight(640)
        self._stack.setCurrentIndex(0)
        self._apply_theme(self._theme.currentText())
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
        footer.setObjectName("Footer")
        footer.setStyleSheet("QFrame#Footer {background-color: #16181D; border-top: 1px solid #252932;}")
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

        self.reset_btn = QPushButton("Reset to Defaults", footer)
        self.reset_btn.setObjectName("SecondaryBtn")
        self.reset_btn.clicked.connect(self._reset_defaults)
        foot_row.addWidget(self.reset_btn)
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
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def _apply_theme(self, theme):
        palette = {"Ocean": ("#0F1B2B","#13263C","#0879BD","#0369A1","8,121,189"),
                   "Forest": ("#101D1B","#172C26","#078360","#066C50","7,131,96")}
        css = SETTINGS_QSS
        if theme in palette:
            for before, after in zip(("#111215","#181B22","#6366F1","#4F46E5","99, 102, 241"),palette[theme]):
                css = css.replace(before,after)
        self.setStyleSheet(css)

    def _reset_defaults(self):
        if self.audio_panel.token is not None:
            QMessageBox.information(self, "Audio test", "Stop the audio test before resetting.")
            return
        if QMessageBox.question(self, "Reset to Defaults",
                "Reset preferences and built-in shortcuts? Personal text, API key, custom shortcuts, plans and privacy settings stay unchanged. Save Changes applies the reset.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        d = AppSettings()
        p, a = self.prefs, self.audio_panel
        for box, value in ((self._language,d.language),(self._theme,d.settings_theme),
                (self._live_model,d.live_model),(self._text_model,d.text_model),
                (self._voice_name,d.voice_name),(self._wake_model,d.wake_word_model),
                (self._vt_script,d.voice_typing_script),(self._vt_mode,d.voice_typing_mode),
                (p.skin,d.skin),(p.style,d.personality),(a.mode,d.audio_mode),(a.eq,d.speaker_eq)):
            box.setCurrentText(value)
        self._offline_model.setCurrentIndex(0)
        a.device.setCurrentIndex(0)
        a.reset_floor()
        for field, value in ((self._wake_thresh,round(d.wake_word_threshold*100)),
                (self._pet_size,d.pet_size),(self._sleep,d.sleep_timeout_seconds),
                (self._memory_min,d.session_memory_minutes),(self._idle_timeout,d.live_idle_timeout_seconds),
                (p.start,d.work_start),(p.end,d.work_end),(p.gap,d.frequency),(p.water,d.water_minutes),
                (a.sensitivity,d.mic_sensitivity),(a.speed,d.voice_speed),(a.volume,d.voice_volume)):
            field.setValue(value)
        for box, value in ((self._prefer_fallback,d.prefer_fallback_voice),(self._wake_enabled,d.wake_word_enabled),
                (self._auto_ghost,d.auto_ghost_enabled),(self._context_moods,d.context_moods_enabled),
                (self._sound_cues,d.sound_cues_enabled),(self._auto_start_cb,d.auto_start_windows),
                (self._pc_control_cb,d.pc_control_enabled),(self._pc_suggest,d.pc_suggestions),
                (self._offline_voice_cb,d.offline_voice_commands_enabled),(self._barge_in_cb,d.barge_in_enabled),
                (self._voice_typing_cb,d.voice_typing_enabled),(self._vt_continuous_cb,d.voice_typing_continuous),
                (self._vt_verbatim,d.voice_typing_verbatim),(self._vt_hold,d.voice_typing_hold),(self._use_memory,d.memory_enabled),
                (p.track,d.tracking),(p.tips,d.suggestions),(p.dnd,d.dnd),(p.spoken,d.spoken_reminders),(p.bond,d.friendship)):
            box.setChecked(value)
        for button, key in zip(self._bindings, (d.shortcut_toggle_pet,d.shortcut_toggle_voice,
                                               d.shortcut_voice_typing,d.shortcut_privacy_lock)):
            button.setShortcutValue(key)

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
        lbl.setWordWrap(True)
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
        self._language = DropDown()
        self._language.addItems(LANGUAGE_OPTIONS)
        idx = self._language.findText(s.language)
        if idx >= 0:
            self._language.setCurrentIndex(idx)
        c2.addWidget(self._language)
        c2.addWidget(self._label("Hinglish is recommended. Auto follows the language of your message.", "HintText"))
        c2.addWidget(self._label("Settings theme"))
        self._theme = DropDown()
        self._theme.addItems(["Midnight", "Ocean", "Forest"])
        self._theme.setCurrentText(s.settings_theme)
        self._theme.currentTextChanged.connect(self._apply_theme)
        c2.addWidget(self._theme)
        c2.addWidget(self._label("Preview the panel colours here. Save Changes keeps your choice.", "HintText"))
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
        self._live_model = DropDown()
        self._live_model.addItems(["Auto", *DEFAULT_LIVE_MODELS])
        if s.live_model and self._live_model.findText(s.live_model) < 0:
            self._live_model.addItem(s.live_model)
        self._live_model.setCurrentText(s.live_model)
        c.addWidget(self._live_model)
        c.addWidget(self._label("Auto is recommended for both models. A valid key loads the list for your account.", "HintText"))

        c.addWidget(self._label("Voice Personality"))
        self._voice_name = DropDown()
        self._voice_name.addItems(DEFAULT_VOICES)
        if s.voice_name and self._voice_name.findText(s.voice_name) < 0:
            self._voice_name.addItem(s.voice_name)
        self._voice_name.setCurrentText(s.voice_name)
        c.addWidget(self._voice_name)
        c.addWidget(self._label("Choose the speaker for Gemini Live. Kore is the default.", "HintText"))

        c.addWidget(self._label("Text Chat Model (Right-Click Popup)"))
        self._text_model = DropDown()
        self._text_model.addItems(["Auto", *DEFAULT_TEXT_MODELS])
        if s.text_model and self._text_model.findText(s.text_model) < 0:
            self._text_model.addItem(s.text_model)
        self._text_model.setCurrentText(s.text_model)
        c.addWidget(self._text_model)

        row_mem = QHBoxLayout()
        col_m1 = QVBoxLayout()
        col_m1.addWidget(self._label("Session Memory"))
        self._memory_min = Choice(s.session_memory_minutes, range(1,31), lambda n:f"{n} min")
        col_m1.addWidget(self._memory_min)

        col_m2 = QVBoxLayout()
        col_m2.addWidget(self._label("Auto-Pause Silence (Quota Saver)"))
        self._idle_timeout = Choice(s.live_idle_timeout_seconds, range(0,301,5),
                                    lambda n:f"{n} sec" if n else "Off")
        col_m2.addWidget(self._idle_timeout)

        row_mem.addLayout(col_m1)
        row_mem.addLayout(col_m2)
        c.addLayout(row_mem)
        c.addWidget(self._label("Keep recent conversation for 10 minutes and pause Live after 45 seconds of silence by default.", "HintText"))

        self._prefer_fallback = Switch("Use quota-saver voice with Gemini Flash and Edge TTS")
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
        self._wake_enabled = Switch("Enable offline wake word detection (openWakeWord)")
        self._wake_enabled.setChecked(s.wake_word_enabled)
        c.addWidget(self._wake_enabled)
        c.addWidget(
            self._label(
                "Off is recommended. When enabled, the mic listens locally for the selected phrase.",
                "HintText",
            )
        )

        c.addWidget(self._label("Wake Word Model"))
        self._wake_model = DropDown()
        self._wake_model.addItems(list(dict.fromkeys([*discover_available_wake_models(), "hey bob", "hey chotu", "hey_jarvis"])))
        if s.wake_word_model and self._wake_model.findText(s.wake_word_model) < 0:
            self._wake_model.addItem(s.wake_word_model)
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
        c.addWidget(self._label("Start at 0.55. Raise the threshold to reduce accidental wake-ups with ONNX models.", "HintText"))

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
        c1.addWidget(self._label("Drag to resize the pet. The default size is 148 px.", "HintText"))
        c1.addWidget(self._label("Sleep animation after inactivity"))
        self._sleep = Choice(s.sleep_timeout_seconds, [30,60,120,300,600,900,1800],
                             lambda n:f"{n//60} min" if n%60==0 else f"{n} sec")
        c1.addWidget(self._sleep)
        lay.addWidget(card1)

        card2, c2 = self._make_card()
        self._auto_ghost = Switch("Auto-Ghost Mode (hide pet during fullscreen games/videos)")
        self._auto_ghost.setChecked(s.auto_ghost_enabled)
        c2.addWidget(self._auto_ghost)

        self._context_moods = Switch("Context-Aware Moods (coding glasses, surprised on errors, Zzz sleep)")
        self._context_moods.setChecked(s.context_moods_enabled)
        c2.addWidget(self._context_moods)

        self._sound_cues = Switch("Play subtle wake & highlight sound cues")
        self._sound_cues.setChecked(s.sound_cues_enabled)
        c2.addWidget(self._sound_cues)

        self._auto_start_cb = Switch("Start DesktopPetAI automatically with Windows")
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
        self._scope = DropDown()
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
        self._review_before_sharing = Switch("Show preview popup before sharing screen (off = instant direct vision)")
        self._review_before_sharing.setChecked(settings.review_before_sharing)
        layout.addWidget(self._review_before_sharing)
        self._redact = Switch("Mask sensitive text locally before preview")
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
        add_presets(layout, self._blocked, "Block an app or title…",
                    ["Gmail","Outlook","Zoom","Teams","Discord","Chrome", *privacy.DEFAULT_BLOCK.splitlines()])
        reset = QPushButton("Restore default block list")
        reset.setObjectName("SecondaryBtn")
        reset.clicked.connect(lambda: self._blocked.setPlainText(privacy.DEFAULT_BLOCK))
        layout.addWidget(reset)
        footer = self._label("Private browser titles are also blocked when detectable. "
                             "The privacy shortcut locks screen and microphone. Resume from the tray menu.", "HintText")
        footer.setWordWrap(True)
        layout.addWidget(footer)
        return page

    def _build_memory_page(self, settings):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 20, 22, 16)
        layout.addWidget(self._label("Personal memory", "PageTitle"))
        self._use_memory = Switch("Use saved notes in chat and voice")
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

    def _shortcut_conflict(self, extra=None):
        from src.screen_overlay import parse_shortcut_combo
        keys = [b.value for b in self._bindings] + [str(item.get("keys","")) for item in self._custom_shortcuts_data]
        if extra:
            keys.append(extra)
        seen = set()
        for key in keys:
            combo = parse_shortcut_combo(key)
            if not combo or combo in seen:
                self._sidebar.setCurrentRow(10)
                QMessageBox.warning(self, "Check shortcuts", f"Choose a valid, unique shortcut for {key or 'the empty entry'}.")
                return True
            seen.add(combo)
        return False

    def accept(self):
        if self._shortcut_conflict():
            return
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
        self._pc_control_cb = Switch("Basic PC control for apps, search, media and volume")
        self._pc_control_cb.setChecked(s.pc_control_enabled)
        c.addWidget(self._pc_control_cb)
        self._pc_suggest = Switch("Ask Gemini to suggest actions for unclear PC requests")
        self._pc_suggest.setChecked(s.pc_suggestions)
        c.addWidget(self._pc_suggest)
        c.addWidget(self._label("Voice & chat routines • up to 3 steps per line"))
        self._routines = QPlainTextEdit()
        self._routines.setFixedHeight(78)
        self._routines.setPlaceholderText("coding mode = VS Code kholo aur GitHub kholo aur volume 30%")
        self._routines.setPlainText(s.pc_routines)
        c.addWidget(self._routines)
        add_presets(c, self._routines, "Add a routine…",
                    ["study mode = Chrome kholo aur volume 30%", "writing mode = Notepad kholo aur volume 20%"])

        self._offline_voice_cb = Switch("Try basic voice commands offline first")
        self._offline_voice_cb.setChecked(s.offline_voice_commands_enabled)
        c.addWidget(self._offline_voice_cb)
        c.addWidget(self._label("Offline speech model • restart after changing"))
        self._offline_model = DropDown()
        self._offline_model.addItem("Tiny • lightweight (default)", "tiny")
        self._offline_model.addItem("Base • larger download, higher CPU", "base")
        self._offline_model.setCurrentIndex(int(s.offline_model=="base"))
        c.addWidget(self._offline_model)

        self._barge_in_cb = Switch("Allow Mid-Speech Interrupt / Barge-in (speak or click pet to interrupt)")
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
        self._voice_typing_cb = Switch(f"Enable Voice Typing / Dictation ({s.shortcut_voice_typing})")
        self._voice_typing_cb.setChecked(s.voice_typing_enabled)
        c2.addWidget(self._voice_typing_cb)

        c2.addWidget(self._label("Dictation Script / Language"))
        self._vt_script = DropDown()
        self._vt_script.addItems(DICTATION_SCRIPTS)
        idx = self._vt_script.findText(s.voice_typing_script)
        self._vt_script.setCurrentIndex(idx if idx >= 0 else 0)
        c2.addWidget(self._vt_script)
        c2.addWidget(self._label("Auto is recommended for Hinglish. Roman Hindi uses English letters.", "HintText"))

        c2.addWidget(self._label("Dictation Mode / Tone"))
        self._vt_mode = DropDown()
        self._vt_mode.addItems(DICTATION_MODES)
        mode_idx = self._vt_mode.findText(s.voice_typing_mode)
        self._vt_mode.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        c2.addWidget(self._vt_mode)
        c2.addWidget(self._label("Clean (Smart) can send speech online. Choose Fast Offline for local typing.", "HintText"))

        self._vt_verbatim = Switch("Type my exact words • skip rewriting and automatic punctuation")
        self._vt_verbatim.setChecked(s.voice_typing_verbatim)
        c2.addWidget(self._vt_verbatim)
        c2.addWidget(self._label("Turn off for Clean or Professional formatting. Say ‘translate karke likho’ for English.", "HintText"))
        self._vt_continuous_cb = Switch("Continuous Multi-Sentence Dictation (keeps typing until stopped)")
        self._vt_continuous_cb.setChecked(s.voice_typing_continuous)
        c2.addWidget(self._vt_continuous_cb)
        self._vt_hold = Switch("Push-to-talk • hold shortcut, release to type")
        self._vt_hold.setChecked(s.voice_typing_hold)
        c2.addWidget(self._vt_hold)

        vt_hint = self._label(
            "Shortcut again or Finish keeps the last phrase. Esc cancels pending speech. "
            "Say typing rok do to stop. Send and clear require a click on the mic bar.",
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
        c1.addWidget(self._label("Click a shortcut, then press the new keys together. Esc cancels."))

        def _sc_row(title: str, value: str):
            row = QHBoxLayout()
            lbl = QLabel(title)
            lbl.setFixedWidth(180)
            edit = ShortcutButton(value)
            edit.recording.connect(self.recording)
            row.addWidget(lbl)
            row.addWidget(edit, stretch=1)
            c1.addLayout(row)
            return edit

        self._sc_toggle_pet = _sc_row("Show / Hide Pet", s.shortcut_toggle_pet)
        self._sc_toggle_voice = _sc_row("Toggle Live Voice", s.shortcut_toggle_voice)
        self._sc_voice_typing = _sc_row("Voice Typing / Dictation", s.shortcut_voice_typing)
        self._sc_privacy_lock = _sc_row("Privacy Lock / Unlock", s.shortcut_privacy_lock)

        self._bindings = (self._sc_toggle_pet,self._sc_toggle_voice,self._sc_voice_typing,self._sc_privacy_lock)
        self._sc_voice_typing.changed.connect(lambda key: self._voice_typing_cb.setText(f"Enable Voice Typing / Dictation ({key})"))
        c1.addWidget(self._label("Use Ctrl, Alt or Shift with a letter, digit, Space or F1–F12. Avoid Windows and app shortcuts.", "HintText"))
        hl_note = self._label("Screen Highlight Vision: Shift + Left-Click Drag (fixed mouse gesture)", "HintText")
        c1.addWidget(hl_note)
        lay.addWidget(card1)

        card2, c2 = self._make_card()
        c2.addWidget(self._label("Add Your Own Custom Shortcuts"))
        add_row = QHBoxLayout()
        self._custom_sc_keys = ShortcutButton()
        self._custom_sc_keys.recording.connect(self.recording)
        self._custom_sc_keys.setMinimumWidth(150)
        self._commands = DropDown()
        self._commands.addItems(["Chrome kholo", "Notepad kholo", "YouTube kholo",
                                 "volume badhao", "volume kam karo", "pause karo", "Custom…"])
        self._custom_sc_cmd = QLineEdit()
        self._custom_sc_cmd.setPlaceholderText("Enter your custom command")
        self._custom_sc_cmd.hide()
        self._commands.currentTextChanged.connect(lambda name: self._custom_sc_cmd.setVisible(name=="Custom…"))
        add_btn = QPushButton("+ Add")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_row.addWidget(self._custom_sc_keys)
        add_row.addWidget(self._commands, stretch=1)
        add_row.addWidget(add_btn)
        self._voice_alias = QLineEdit()
        self._voice_alias.setPlaceholderText("Optional voice name, e.g. Study time (say: Run shortcut Study time)")
        self._voice_alias.setMaxLength(48)
        c2.addWidget(self._voice_alias)
        c2.addLayout(add_row)
        c2.addWidget(self._custom_sc_cmd)

        self._custom_sc_list = QListWidget()
        self._custom_sc_list.setMaximumHeight(120)
        self._custom_shortcuts_data = [dict(x) for x in (s.custom_shortcuts or []) if isinstance(x, dict)]
        for item in self._custom_shortcuts_data:
            self._custom_sc_list.addItem((item.get("name","")+" | " if item.get("name") else "")+f"{item.get('keys', '')}  →  {item.get('command', '')}")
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
            k = self._custom_sc_keys.value
            cmd = self._commands.currentText()
            if cmd == "Custom…":
                cmd = self._custom_sc_cmd.text().strip()
            if not k or not cmd:
                QMessageBox.warning(self, "Shortcut", "Record keys and choose a command first.")
                return
            if self._shortcut_conflict(k):
                return
            name = " ".join(self._voice_alias.text().split())
            if name and (name.isdecimal() or any(str(row.get("name","")).casefold()==name.casefold() for row in self._custom_shortcuts_data)):
                QMessageBox.warning(self, "Voice name", "Use a unique name, not a number.")
                return
            self._custom_shortcuts_data.append({"keys": k, "command": cmd, **({"name":name} if name else {})})
            self._voice_alias.clear()
            self._custom_sc_list.addItem((name+" | " if name else "")+f"{k}  →  {cmd}")
            self._custom_sc_keys.setShortcutValue("")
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
            settings_theme=self._theme.currentText(),
            pet_size=int(self._pet_size.value()),
            wake_word_enabled=self._wake_enabled.isChecked(),
            wake_word_model=self._wake_model.currentText().strip() or "hey_jarvis",
            wake_word_threshold=round(self._wake_thresh.value() / 100.0, 2),
            auto_ghost_enabled=self._auto_ghost.isChecked(),
            context_moods_enabled=self._context_moods.isChecked(),
            sound_cues_enabled=self._sound_cues.isChecked(),
            sleep_timeout_seconds=self._sleep.value(),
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
            pc_suggestions=self._pc_suggest.isChecked(),
            pc_routines=self._routines.toPlainText(),
            offline_model=self._offline_model.currentData(),
            voice_typing_enabled=self._voice_typing_cb.isChecked(),
            voice_typing_script=self._vt_script.currentText(),
            voice_typing_mode=self._vt_mode.currentText(),
            voice_typing_continuous=self._vt_continuous_cb.isChecked(),
            voice_typing_hold=self._vt_hold.isChecked(),
            voice_typing_verbatim=self._vt_verbatim.isChecked(),
            barge_in_enabled=self._barge_in_cb.isChecked(),
            offline_voice_commands_enabled=self._offline_voice_cb.isChecked(),
            shortcut_toggle_pet=self._sc_toggle_pet.value or "Ctrl+Shift+H",
            shortcut_toggle_voice=self._sc_toggle_voice.value or "Ctrl+Shift+V",
            shortcut_voice_typing=self._sc_voice_typing.value or "Ctrl+Shift+Space",
            shortcut_privacy_lock=self._sc_privacy_lock.value or "Ctrl+Shift+P",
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
        from src import local_stt
        local_stt.configure(self._settings.offline_model)
        self._voice_typing = VoiceTypingManager(self._settings)
        self._mic_bar = dictation_ui.MicBar(self._voice_typing)
        self._typing_timer = QTimer(self)
        self._typing_timer.setInterval(55)
        self._typing_timer.timeout.connect(self._typing_tick)
        self._target = None
        self._typed = ""
        self._last_pc_cmd = ("", 0.0)
        self._live_uttr_buf = ""
        self._live_text_shown = False

        # Wake word & Auto-Ghost / Activity mood
        self._wake = WakeWordListener(
            model_name=self._settings.wake_word_model,
            threshold=self._settings.wake_word_threshold,
            settings_provider=lambda: self._settings,
        )
        self._ghost = GhostModeMonitor(ignore_hwnd_provider=self._own_hwnds)

        # System tray
        self._automation_epoch = 0
        self._pet_queue = pet_queue.Queue()
        self._queue_status = None
        self._tray = self._create_tray()

        self._pending_daily = None
        self._coach = companion.Coach()
        self._last_reminder = ""
        self._reminder_speaker = smart.Speaker()
        self._reminder_timer = QTimer(self)
        self._reminder_timer.setInterval(1000)
        self._reminder_timer.timeout.connect(self._check_reminders)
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

        self._panic_action = menu.addAction("Lock mic and screen   "+self._settings.shortcut_privacy_lock)
        self._panic_action.triggered.connect(self._toggle_lock)

        menu.addAction("Pair browser (ChatGPT / Gemini)", lambda: automation.handle(self,"/pair"))
        menu.addAction("Queue status", lambda: automation.handle(self,"/status"))
        menu.addAction("Stop automation", lambda: automation.handle(self,"/stop"))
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
        self._chat.clear_history_requested.connect(lambda: setattr(self, "_pending_daily", None))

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
        self._live.assistant_transcript.connect(self._live_answer_chunk)
        self._live.interrupted.connect(self._clear_pc_text)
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
        self._fallback_voice.automation_requested.connect(self._spoken_action)
        self._fallback_voice.daily_requested.connect(self._daily_voice)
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
        self._draft = ""
        self._voice_typing.draft_ready.connect(self._on_typing_draft)
        self._voice_typing.text_ready.connect(self._on_voice_typing_text)
        self._voice_typing.action_ready.connect(self._on_voice_typing_action)
        self._voice_typing.approved.connect(lambda action: self._on_voice_typing_action(action, approved=True))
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

        if sys.platform=="win32":
            self._app_refresh = QTimer(self)
            self._app_refresh.timeout.connect(self._refresh_apps)
            self._app_refresh.start(300000)
            self._refresh_apps()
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
        self._panic_action.setText("Resume mic and screen…" if self._locked else "Lock mic and screen   "+self._settings.shortcut_privacy_lock)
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
        if hasattr(self,"_pet_queue"):
            self._automation_epoch += 1
            self._pet_queue.reset()
        if self._locked:
            return
        self._live_uttr_buf = ""
        self._pending_daily = None
        self._last_reminder = ""
        self._reminder_speaker.stop()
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

    def _review(self, points=None, voice=False, force_review=False):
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
            if force_review or self._settings.review_before_sharing:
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
        self._reminder_speaker.stop()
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
        if not has_api and not self._settings.offline_voice_commands_enabled:
            self._pet.flash_surprised()
            self.open_settings()
            return

        play_audio_cue("cue_wake.wav", self._settings.sound_cues_enabled)
        self._wake.pause()
        self._chat.set_voice_active(True)
        if self._settings.prefer_fallback_voice or not has_api:
            self._fallback_voice.pending_daily = self._pending_daily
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
            if self._draft and self._target:
                dictation_ui.revise(self._target,self._draft,"",temporary=True)
            self._draft = ""
            self._typing_timer.stop()
            self._mic_bar.hide()
            self._target = None
            self._typed = self._last_phrase = ""
        self._on_live_state_changed(state)
        if state=="listening":
            self._chat.set_status("Voice typing", "#34D399")
        elif state=="idle" and not self._locked:
            self._chat.set_status("Typing off", "#A5B4FC")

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
        self._clear_pc_text()
        self._target = dictation_ui.focus()
        if not self._target:
            self._pet.show_bubble("Click in a text field first",2200)
            return
        from src.screen_overlay import _active_window_title
        self._reminder_speaker.stop()
        self._wake.pause()
        self._typed = self._last_phrase = ""
        self._voice_typing.start_dictation(_active_window_title(),hold)
        self._mic_bar.present(self._voice_typing.session)
        self._typing_timer.start()

    def _on_typing_draft(self, text):
        if self._locked or not self._target or (not text and not self._draft):
            return
        if text and self._typed and not self._typed[-1].isspace() and text[0] not in "\n,.!?;:।":
            text = " "+text
        if self._draft==text:
            return
        if dictation_ui.revise(self._target,self._draft,text,temporary=True):
            self._draft = text
        elif self._draft:
            self._voice_typing.stop()
            self._pet.show_bubble("Cursor changed • check the last words",2200)

    def _on_voice_typing_text(self, text: str) -> None:
        if self._locked or not text or not self._target:
            return
        if self._typed and not self._typed[-1].isspace() and text[0] not in "\n,.!?;:।":
            text = " " + text
        if self._draft:
            ok = dictation_ui.revise(self._target,self._draft,text)
            if ok:
                self._draft = ""
        else:
            ok = dictation_ui.insert(text,self._target)
        if ok:
            if text.strip():
                self._last_phrase = text.lstrip()
            self._typed = (self._typed+text)[-1500:]
        else:
            self._voice_typing.stop()
            self._pet.show_bubble("Typing stopped • check cursor or app permissions",3000)

    def _on_voice_typing_action(self, action: str, approved=False) -> None:
        if action=="privacy_lock":
            self._emergency()
            return
        if action in ("enter","clear_all") and not approved:
            return
        if self._locked or not action or not self._target or dictation_ui.focus()!=self._target:
            self._voice_typing.stop()
            return
        if dictation_ui.modifiers():
            return
        if action=="repeat":
            self._on_voice_typing_text(self._last_phrase)
            return
        if action.startswith("edit:") or action in ("delete_word","delete_line","delete_sentence","remove_phrase"):
            change = dictation_edits.change(self._typed,action,self._last_phrase)
            if not change or "\n" in change[0]:
                self._pet.show_bubble("No matching dictated text on this line",2200)
                return
            old,new = change
            ok = dictation_ui.revise(self._target,old,new)
            if not ok:
                ok = dictation_ui.delete_sentence(old,self._target,line=True,replacement=new)
            if ok:
                previous = self._last_phrase
                self._typed = self._typed[:-len(old)] + new
                self._last_phrase = (previous[:-len(old)] + new).strip() if previous.endswith(old) else ""
            else:
                self._pet.show_bubble("Could not verify text • edit skipped",2200)
            return
        ok = execute_dictation_key_action(action)
        if ok:
            self._typed = ""
        labels = {
            "delete_sentence": "Deleted last sentence",
            "enter": "Enter key sent",
            "delete_line": "Last dictated line removed",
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
        if self._pc_allowed() and not self._fallback_voice._stop_event.is_set():
            self._chat.append_user_message(transcript)
            msg = self._run_pc_actions(actions)
            self._chat.append_system_note(f"PC Control • {msg}")

    def _pc_allowed(self):
        return not self._locked and self._settings.pc_control_enabled and not self._settings_open and not (getattr(self,"_voice_typing",None) and self._voice_typing.is_active())

    def _refresh_apps(self):
        if self._settings.pc_control_enabled and not self._locked and not pc_control._SCAN_LOCK.locked():
            threading.Thread(target=pc_control.scan_installed_apps, args=(True,),
                             daemon=True, name="AppCatalog").start()

    def _pc_confirm(self, label, from_chat):
        box = QMessageBox(self._chat if from_chat else None)
        box.setWindowTitle("Confirm PC Action")
        box.setTextFormat(Qt.TextFormat.PlainText)
        if len(label)>360:
            box.setText(label[:240]+"...\nReview the full command in Show Details before approving.")
            box.setDetailedText(label)
        else:
            box.setText(label + "?")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        return box.exec() == QMessageBox.StandardButton.Yes and self._pc_allowed()

    def _pc_choose(self, title, choices, from_chat):
        if len(choices)==1:
            return 0
        labels = [f"{i}. {name}" for i,name in enumerate(choices,1)]
        selected, ok = QInputDialog.getItem(self._chat if from_chat else None,
            "Desktop Pet", title, labels, 0, False)
        return labels.index(selected) if ok and self._pc_allowed() else None

    def _run_pc_action(self, action, from_chat=False):
        if not self._pc_allowed():
            return False, "PC control paused."
        reason = pc_targets.disabled(action)
        if reason:
            return False, reason
        kind, key = action.kind, action.target
        if kind in ("list_apps","check_app","choose_app"):
            apps = _pc_background(lambda: pc_control.scan_installed_apps(kind!="choose_app"))
            if not self._pc_allowed():
                return False, "PC control paused."
            if kind=="list_apps":
                if not apps:
                    return False, "No launchable apps detected."
                dialog = QDialog(self._chat if from_chat else None)
                dialog.setWindowTitle(f"Detected apps ({len(apps)})")
                dialog.resize(460, 540)
                layout = QVBoxLayout(dialog)
                search = QLineEdit()
                search.setPlaceholderText("Search apps")
                layout.addWidget(search)
                results = QPlainTextEdit()
                results.setReadOnly(True)
                layout.addWidget(results)
                names = sorted((entry[0] for entry in apps.values()), key=str.casefold)
                def render(query):
                    results.setPlainText("\n".join(n for n in names if query.casefold() in n.casefold()))
                search.textChanged.connect(render)
                render("")
                dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
                dialog.exec()
                return True, f"Detected {len(names)} apps."
            matches = app_catalog.candidates(key, apps, fuzzy=kind=="choose_app")
            if not matches:
                return False, f"{key} not found in detected apps."
            if kind=="check_app":
                return True, "Found: " + ", ".join(n for n,_ in matches[:8])
            idx = self._pc_choose("Choose an app", [f"{n} ({path})" for n,path in matches], from_chat)
            if idx is None:
                return False, "Open cancelled."
            name, path = matches[idx]
            return self._run_pc_action(pc_control.PCAction("open_app", path, f"Open {name} ({path})", True), from_chat)
        if kind=="screenshot" and self._settings.screen_mode=="Privacy Mode":
            return False, "Screen access disabled"
        if kind=="find_file":
            if action.label.startswith("AI suggestion") and not self._pc_confirm(action.label,from_chat):
                return False, "Search cancelled."
            paths = _pc_background(lambda: pc_targets.find_files(key, action.folder))
            if not self._pc_allowed():
                return False, "Search cancelled."
            if not paths:
                return False, f"No matching document or media file in {action.folder or 'personal folders'}."
            idx = self._pc_choose("Choose a file", [str(p) for p in paths], from_chat)
            if idx is None or not self._pc_confirm(f"Open file\n{paths[idx]}", from_chat):
                return False, "File opening cancelled."
            return _pc_background(lambda: pc_targets.open_selected(paths[idx]))

        global_key = kind=="hotkey" and key in ("show_desktop","minimize_all","task_view","switch_window")
        if kind in ("window","focus_app","close_app","close_all","type_text","hotkey") and not global_key:
            if key=="maximize|@last":
                previous = getattr(self, "_last_minimized", None)
                windows = [w for w in pc_control._list_user_windows()
                           if previous and w[:3]==previous[:3] and w[3]]
            else:
                windows = pc_targets.matching_windows(action, pc_control._list_user_windows())
            if not windows:
                return False, "No matching window. Open the app first."
            labels = [f"{app} • {title}" for _,title,app,_ in windows]
            if kind=="close_all":
                if len(windows)>3:
                    return False, "More than 3 matching windows. Close one at a time."
                if not self._pc_confirm("Close these windows\n" + "\n".join(labels),from_chat):
                    return False, "Close cancelled."
                for win in windows:
                    if not self._pc_allowed():
                        return False, "Stopped."
                    ok, msg = _pc_background(lambda w=win: pc_targets.operate(w,action))
                    if not ok:
                        return False, msg
                return True, f"Closed {len(windows)} windows."
            index = self._pc_choose("Choose one window", labels, from_chat)
            if index is None:
                return False, "Window selection cancelled."
            window = windows[index]
            label = action.label + "\n" + labels[index]
            if kind=="type_text":
                label += "\n\n" + key
            if action.needs_confirm or kind in ("close_app","type_text","hotkey") or key.startswith("close"):
                if not self._pc_confirm(label,from_chat):
                    return False, "Action cancelled."
            if not self._pc_allowed():
                return False, "PC control paused."
            if kind in ("type_text","hotkey"):
                return pc_targets.key_action(window,action,self._settings.blocked_apps)
            if kind=="close_app" or key.startswith("close"):
                return _pc_background(lambda: pc_targets.operate(window, action))
            result = pc_targets.operate(window, action)
            if result[0] and kind=="window" and key.startswith("minimize"):
                self._last_minimized = window
            return result

        if action.needs_confirm or kind in ("clipboard","screenshot","power","lock","manage_file") or (
                kind in ("wifi","bluetooth") and key=="off"):
            if not self._pc_confirm(action.label,from_chat):
                return False, "Action cancelled."
        if global_key:
            return pc_control._execute_hotkey(key)
        if kind=="clipboard" and key=="read":
            ok, msg = pc_control._handle_clipboard(key)
            if ok:
                # Never put clipboard contents in the pet bubble or chat history.
                preview = QMessageBox(self._chat if from_chat else None)
                preview.setWindowTitle("Clipboard preview")
                preview.setTextFormat(Qt.TextFormat.PlainText)
                preview.setText(msg)
                preview.exec()
                return True, "Clipboard preview closed."
            return False, msg

        def run():
            return pc_plus.attempt(action,pc_control.execute_pc_action)
        if kind == "screenshot":
            restore_chat = self._chat.isVisible()
            if restore_chat:
                self._chat.hide()
            try:
                # The pet helper waits for Windows to remove both windows before capture.
                return self._pet.capture_without_pet(run)
            finally:
                if restore_chat:
                    self._chat.show()
        if kind in ("open_app","open_folder","open_url","play_music","play_youtube","search_youtube",
                    "search_web","status","brightness","wifi","bluetooth","manage_file","power"):
            return _pc_background(run)
        return run()

    def _run_pc_actions(self, actions, from_chat=False):
        if not self._pc_allowed():
            return "PC control paused."
        if getattr(self,"_pc_busy",False):
            return "Another PC action is pending."
        if not 1<=len(actions)<=3:
            return "Use 1–3 commands at a time."
        if len(actions)>1 and any(a.kind=="close_all" for a in actions):
            return "Request all-window closing separately."
        for action in actions:
            reason = pc_targets.disabled(action)
            if reason:
                self._pet.show_bubble(reason,3000)
                return reason
        # Only retain a short-lived fingerprint, never dictated text.
        signature = hash(tuple((a.kind,a.target,a.folder) for a in actions))
        now = time.monotonic()
        previous, stamp = getattr(self,"_last_dispatch",(None,0))
        if previous==signature and now-stamp<1.2:
            return "Duplicate command skipped."
        self._pc_busy=True
        self._pet.show_bubble("Working…",0)
        try:
            msg=pc_plus.sequence(actions,lambda a:self._run_pc_action(a,from_chat))
        except Exception as exc:
            msg=f"Stopped: {exc}"
        finally:
            self._pc_busy=False
            self._last_dispatch = signature, time.monotonic()
        if self._locked:
            return "PC control paused."
        self._pet.show_bubble(msg[:110],3500)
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
        if not self._settings.pc_suggestions or not isinstance(plan, pc_ai_planner.AIPlanResult) or plan.mode != "actions" or not plan.actions:
            return
        now = time.monotonic()
        sig = "|".join(f"{a.kind}:{a.target}" for a in plan.actions)
        if self._last_pc_cmd[0] == hash(sig) and (now - self._last_pc_cmd[1]) < 3.5:
            return
        self._last_pc_cmd = (hash(sig), now)
        msg = self._run_pc_actions(plan.actions, from_chat=False)
        self._chat.append_system_note(f"Smart PC Control • {msg}")

    def _live_answer_chunk(self, chunk):
        if self._locked:
            return
        if self._live_uttr_buf.strip() and not self._live_text_shown:
            self._chat.append_user_message(self._live_uttr_buf.strip())
            self._live_text_shown = True
        self._chat.append_assistant_chunk(chunk)

    def _clear_pc_text(self):
        self._live_text_shown = False
        self._live_uttr_buf = ""

    def _collect_pc_text(self,text):
        if not self._locked and not self._voice_typing.is_active():
            self._live_uttr_buf += text

    def _spoken_action(self, text):
        if not self._locked and not self._voice_typing.is_active():
            automation.handle(self,text)

    def _finish_pc_text(self):
        buf = self._live_uttr_buf.strip()
        self._live_uttr_buf = ""
        if not buf or self._locked or self._voice_typing.is_active():
            return
        if not self._live_text_shown:
            self._chat.append_user_message(buf)
        self._live_text_shown = False
        if automation.handle(self,buf):
            return
        command = self._daily_parse(buf)
        if command:
            self._daily_voice("", command)
            return
        if not self._settings.pc_control_enabled:
            return
        now = time.monotonic()
        actions = pc_control.parse_pc_commands(buf,self._settings.pc_routines)
        if actions:
            sig = "|".join(f"{a.kind}:{a.target}" for a in actions)
            if self._last_pc_cmd[0] == hash(sig) and (now - self._last_pc_cmd[1]) < 3.0:
                return
            self._last_pc_cmd = (hash(sig), now)
            self._live_uttr_buf = ""
            msg = self._run_pc_actions(actions, from_chat=False)
            self._chat.append_system_note(f"PC Control • {msg}")
            return

        # Layer 2 (Smart AI Router only when phrase looks like a PC intent)
        if (
            len(buf.split()) >= 2
            and self._settings.effective_api_key()
            and self._settings.pc_suggestions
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
        if not self._pc_allowed() or not command:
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

    def _on_highlight_captured(self, points, force_review=False):
        if self._locked or self._reviewing or self._settings_open or self._settings.screen_mode == "Privacy Mode":
            return
        if not self._settings.effective_api_key():
            self.open_settings()
            return
        if self._fallback_voice.is_active():
            self._pet.show_bubble("Finish the voice turn first")
            return
        bundle = self._review(points, True, True) if force_review else self._review(points, True)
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
        if not s.reminders.strip():
            self._reminder_timer.stop()
        elif not self._reminder_timer.isActive():
            self._reminder_timer.start()
        if s.dnd or not s.spoken_reminders or self._coach.focus_until:
            self._reminder_speaker.stop()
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
        self._check_reminders()
        self._schedule()

    def _speak_reminder(self, text):
        if (self._settings.spoken_reminders and not self._locked and not self._settings.dnd
                and not self._coach.focus_until and not self._voice_typing.is_active()
                and not self._settings_open and not self._reviewing):
            if not self._reminder_speaker.speak(text) and sys.platform=="win32":
                self._chat.append_system_note("Windows speech unavailable. Check installed voices.")

    def _check_reminders(self):
        if hasattr(self,"_pet_queue"):
            q = self._pet_queue
            if q.bound and (time.monotonic()-q.seen > 45 or (q.items and time.monotonic()>q.expiry)):
                q.reset()
            status = (q.status,len(q.items))
            if self._queue_status != status:
                if self._queue_status and not self._locked and not self._settings.dnd:
                    self._pet.show_bubble(f"Browser: {status[0]} ({status[1]} waiting)",3500)
                    self._chat.append_system_note(f"Browser: {status[0]} ({status[1]} waiting)")
                self._queue_status = status
        s = self._settings
        if (not s.reminders or self._locked or self._reviewing or self._settings_open or s.dnd
                or self._coach.focus_until or self._pet._is_ghost or self._voice_typing.is_active()
                or self._live.is_active() or self._fallback_voice.is_active() or self._sending):
            return
        now = datetime.now()
        first = min(smart.entries(s.reminders), key=lambda item:item[1], default=None)
        if not first or first[1]>now:
            return
        previous = s.reminders
        note = companion.due(s,now)
        if note:
            if self._save_progress():
                self._reminder_timer.setInterval(1000)
                self._last_reminder = note
                self._alert(note)
                self._speak_reminder(smart.announce(first[0],now))
                self._schedule()
            else:
                s.reminders = previous
                self._reminder_timer.start(30000)

    def _daily_parse(self, text):
        pending, self._pending_daily = self._pending_daily, None
        if pending and time.monotonic() < pending[0]:
            import re
            answer = daily.speech_text(text.lower().strip(" .!।"))
            if pending[1].startswith("ask_"):
                result=smart.answer(pending[1],pending[2],text.strip() if pending[1]=="ask_message" else answer,datetime.now())
                if result:
                    return result
            if pending[1] == "period" and answer in ("subah","shaam","sham","am","pm"):
                answer={"am":"subah","pm":"shaam"}.get(answer,answer)
                return daily.with_period(pending[2], answer)
            if pending[1] == "missing" and re.fullmatch(r"message .+", answer):
                return daily.with_message(pending[2], text.strip()[8:])
        return daily.parse(text)

    def _daily_voice(self, transcript, command):
        if self._locked or self._settings_open or self._voice_typing.is_active():
            return
        if command is None:
            command = self._daily_parse(transcript)
            if not command:
                return
        if transcript:
            self._pending_daily = None
            self._chat.append_user_message(transcript)
        self._local(*command, voice=True)

    def _local(self, action, arg, voice=False):
        s = self._settings

        def reply(message):
            self._chat.append_system_note(message)
            if voice:
                self._pet.show_bubble(message[:125], 5500)

        if action == "quiet":
            if self._live.is_active():
                self._live.stop_session()
            if self._fallback_voice.is_active():
                self._fallback_voice.stop()
            self._reminder_speaker.stop()
            reply("Voice off")
            return
        if action in ("ask_time","ask_period","ask_message","period","missing"):
            self._pending_daily = (time.monotonic()+90,action,arg)
            question = ("Kitne baje yaad dilana hai? Say 6 AM or 10 PM." if action=="ask_time" else
                        "Subah ya shaam?" if action in ("period","ask_period") else
                        "Kis cheez ki yaad dilani hai? Say message followed by your reminder.")
            reply(question)
            self._speak_reminder(question)
            return
        if action=="day_list":
            day=datetime.now()+timedelta(days=int(arg))
            items=smart.agenda(s.reminders,day)
            summary=day.strftime("%d %B")+": "+("\n".join(items) or "No reminders.")
            reply(summary)
            if voice:
                self._speak_reminder(summary)
            return
        if action in ("cancel_reminder","move_reminder"):
            before=s.reminders
            updated,result=smart.edit(before,action,arg,datetime.now())
            if updated!=before:
                s.reminders=updated
                if not self._save_progress():
                    s.reminders=before
                    reply("Reminder could not be changed.")
                    return
                self._schedule()
            reply(result)
            self._speak_reminder(result)
            return
        if action == "hint":
            reply(arg)
            return
        if action in ("today", "reminders"):
            lines = sorted(s.reminders.splitlines())
            if action == "today":
                lines = [line for line in lines if line[:10] <= datetime.now().strftime("%Y-%m-%d")]
                tasks = "\n".join(f"{i}. {v}" for i,v in enumerate(s.tasks,1))
                reply(f"Pending tasks ({len(s.tasks)})\n" + (tasks or "No pending tasks. Try ‘add task Buy milk’.")
                      + "\nToday & overdue\n" + ("\n".join(lines) or "No reminders."))
            else:
                reply("\n".join(lines) or "No reminders. Try ‘10 min baad pani yaad dilana’.")
                if voice:
                    self._speak_reminder("\n".join(lines) or "No reminders.")
            return
        if action == "notes":
            reply("\n".join(f"{i}. {v}" for i,v in enumerate(s.daily_notes,1))
                  or "Try ‘Note kar le milk lana’. Remove with /delnote 1.")
            return
        if action in ("note","delnote"):
            notes = s.daily_notes.copy()
            if action == "note":
                if not arg or len(arg)>160 or memory.SECRET.search(arg) or len(notes)>=50:
                    reply("Use a non-sensitive note up to 160 characters. Limit 50 notes.")
                    return
                notes.append(arg)
                msg = "Note saved locally. Use /notes to review."
            elif (arg == "last" and notes) or (arg.isdecimal() and 1 <= int(arg) <= len(notes)):
                notes.pop(-1 if arg=="last" else int(arg)-1)
                msg = "Note removed."
            else:
                reply("Check the note number in /notes.")
                return
            previous, s.daily_notes = s.daily_notes, notes
            if self._save_progress():
                reply(msg)
            else:
                s.daily_notes = previous
                reply("Notes could not be saved.")
            return
        if action == "timer":
            reply(pc_control.control_timer(arg))
            return
        if action == "starttimer":
            reply(pc_control._start_quick_timer(arg)[1] if 1<=int(arg)<=86400 else "Use 1 sec to 24 hours.")
            return
        if action == "snooze":
            if not self._last_reminder:
                reply("No recent reminder to snooze.")
                return
            stamp = datetime.now()+timedelta(minutes=int(arg or 10))
            action, arg = "remind", f"{stamp:%Y-%m-%d %H:%M} {self._last_reminder}"
        previous = (s.tasks.copy(), s.reminders, s.dnd)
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
            if not self._save_progress():
                s.tasks = previous[0]
                reply("Task could not be saved.")
                return
            self._reward(event)
            reply("Completed • "+item)
            return
        if action=="dnd":
            s.dnd = not s.dnd
            msg = "Do Not Disturb " + ("on" if s.dnd else "off")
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
                msg = "Reminder saved • " + arg
            else:
                if len(s.tasks)>=50:
                    reply("Finish or remove a task first.")
                    return
                s.tasks.append(action.title()+"   "+arg)
                msg = "Added • " + arg + " • /tasks"
        self._schedule()
        if self._save_progress():
            if action=="remind":
                self._speak_reminder(smart.confirmation(arg))
            if action == "dnd" and not voice:
                self._pet.show_bubble(msg)
            reply(msg)
        else:
            s.tasks, s.reminders, s.dnd = previous
            self._schedule()
            reply("Could not save changes.")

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
        if not updated.pc_control_enabled and hasattr(self,"_pet_queue"):
            self._pet_queue.reset()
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
        if automation.handle(self, prompt, True):
            return
        from src.capabilities import local_answer
        from src.config import get_resource_path
        answer = local_answer(prompt, self._settings, get_resource_path("assets/features"))
        if answer:
            self._chat.begin_assistant_stream()
            self._chat.append_assistant_chunk(answer)
            self._chat.finish_assistant_stream()
            return
        match = companion.local_command(prompt)
        if match:
            self._pending_daily = None
            self._local(match[1].lower(), (match[2] or "").strip())
            return
        command = self._daily_parse(prompt)
        if command:
            self._local(*command)
            return
        cmd = memory.command(prompt)
        if cmd:
            self._memory_command(*cmd)
            return
        if prompt in ("Explain the last answer in simpler words.", "Give a different everyday example for the last answer."):
            if not self._text_client.recap_draft():
                self._chat.append_system_note("Ask a text question first. These buttons use recent text chat only.")
                return
        if getattr(self,"_pc_busy",False):
            self._chat.append_system_note("Wait for the current PC action.")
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
                and self._settings.pc_suggestions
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
            self._settings.pc_suggestions and isinstance(plan, pc_ai_planner.AIPlanResult)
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
        self._pet.show_bubble("Reply ready" if full_reply.strip() else "No answer received", 1600)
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
        dlg.recording.connect(lambda active: setattr(self._shift_hook, "recording_shortcut", active))
        dlg.mic_test.connect(self._mic_test)
        dlg.quit_requested.connect(self.shutdown)
        dlg._mic_allowed = not self._locked and not (self._live.is_active() or self._fallback_voice.is_active())
        dlg._mic_btn.setEnabled(dlg._mic_allowed)
        self._settings_open = True
        self._wake.pause()
        try:
            accepted = dlg.exec() == QDialog.DialogCode.Accepted
        finally:
            self._shift_hook.recording_shortcut = False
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
            if updated.auto_start_windows != self._settings.auto_start_windows:
                if not set_windows_autostart(updated.auto_start_windows):
                    QMessageBox.warning(self._pet, "Windows startup", "Settings saved, but Windows could not update startup. Check Startup Apps.")
            if any(getattr(updated,k)!=getattr(self._settings,k) for k in
                   ("mic_name","mic_sensitivity","mic_floor","audio_mode")):
                self._wake.stop()
            self._apply_profile(updated)

            self._pet.set_pet_size(updated.pet_size)
            self._pet.set_sleep_timeout(updated.sleep_timeout_seconds)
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
        if hasattr(self,"_pet_queue"):
            self._pet_queue.close()
        self._reminder_timer.stop()
        self._reminder_speaker.stop()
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

    uninstall = sys.argv[1:] == ["--uninstall-cleanup"]
    manual = sys.argv[1:] == ["--remove-local-data"]
    lock_server = _acquire_single_instance("DesktopPetAI_SingleInstance_v1")
    if (manual or uninstall) and lock_server is None:
        if manual:
            QMessageBox.warning(None,__app_name__,"Quit DesktopPetAI from the tray first, then retry.")
        return 2
    if manual or uninstall:
        from src.cleanup import cleanup
        if manual and QMessageBox.question(None,"Delete DesktopPetAI data?",
            "Permanently remove this Windows user's saved API key, notes, tasks, reminders, "
            "settings, imported skins, models and startup entry? All local copies share this profile.",
            QMessageBox.Yes | QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return 1
        try:
            cleanup()
        except (OSError,ValueError) as exc:
            if manual:
                QMessageBox.warning(None,__app_name__,"Cleanup incomplete: "+str(exc))
            return 3
        if manual:
            QMessageBox.information(None,__app_name__,"App data removed. The source folder is unchanged.")
        return 0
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
