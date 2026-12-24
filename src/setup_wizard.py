"""First-Time Setup & Customization Wizard for DesktopPetAI."""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QMovie
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src import __app_name__, __version__, companion, skins
from src.config import (
    DEFAULT_VOICES,
    LANGUAGE_OPTIONS,
    AppSettings,
    get_resource_path,
)
from src.voice_typing import DICTATION_MODES, DICTATION_SCRIPTS


class SetupWizardDialog(QDialog):
    """Sleek 3-step first-run onboarding wizard with pre-filled smart defaults."""

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle(f"Welcome to {__app_name__} v{__version__}")
        self.setFixedSize(640, 520)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        icon_path = get_resource_path("assets/icon.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.setStyleSheet(
            """
            QDialog {
                background-color: #0D1117;
                color: #F1F5F9;
                font-family: "Segoe UI", sans-serif;
            }
            QFrame#Card {
                background-color: #161B26;
                border: 1px solid #263043;
                border-radius: 14px;
            }
            QLabel#HeroTitle {
                font-size: 20px;
                font-weight: 700;
                color: #E2E8F0;
            }
            QLabel#StepBadge {
                font-size: 11px;
                font-weight: 700;
                color: #38BDF8;
                letter-spacing: 1px;
            }
            QLabel#Subtle {
                font-size: 12px;
                color: #94A3B8;
            }
            QLineEdit, QComboBox {
                background-color: #0F141E;
                border: 1px solid #2E3A4F;
                border-radius: 8px;
                padding: 7px 10px;
                color: #F8FAFC;
                font-size: 13px;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1px solid #38BDF8;
            }
            QCheckBox {
                spacing: 8px;
                font-size: 13px;
                color: #E2E8F0;
            }
            QPushButton#PrimaryBtn {
                background-color: #0EA5E9;
                color: #082F49;
                border: none;
                border-radius: 9px;
                padding: 9px 20px;
                font-size: 13px;
                font-weight: 700;
            }
            QPushButton#PrimaryBtn:hover {
                background-color: #38BDF8;
            }
            QPushButton#GhostBtn {
                background-color: #1E293B;
                color: #CBD5E1;
                border: 1px solid #334155;
                border-radius: 9px;
                padding: 9px 16px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton#GhostBtn:hover {
                background-color: #334155;
                color: #FFFFFF;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self._step_badge = QLabel("STEP 1 OF 3  •  CUSTOMIZE YOUR PET")
        self._step_badge.setObjectName("StepBadge")
        title_col.addWidget(self._step_badge)
        self._hero_title = QLabel(f"Welcome to {__app_name__}")
        self._hero_title.setObjectName("HeroTitle")
        title_col.addWidget(self._hero_title)
        hdr.addLayout(title_col, 1)
        root.addLayout(hdr)

        # Stacked Steps
        self._stack = QStackedWidget(self)
        self._movie: Optional[QMovie] = None
        self._stack.addWidget(self._build_step1_pet(settings))
        self._stack.addWidget(self._build_step2_voice_ai(settings))
        self._stack.addWidget(self._build_step3_features(settings))
        root.addWidget(self._stack, 1)

        # Footer Buttons
        foot = QHBoxLayout()
        self._skip_btn = QPushButton("Quick Launch (Defaults)")
        self._skip_btn.setObjectName("GhostBtn")
        self._skip_btn.clicked.connect(self.accept)
        foot.addWidget(self._skip_btn)
        foot.addStretch(1)

        self._back_btn = QPushButton("Back")
        self._back_btn.setObjectName("GhostBtn")
        self._back_btn.clicked.connect(self._go_back)
        self._back_btn.setVisible(False)
        foot.addWidget(self._back_btn)

        self._next_btn = QPushButton("Next →")
        self._next_btn.setObjectName("PrimaryBtn")
        self._next_btn.clicked.connect(self._go_next)
        foot.addWidget(self._next_btn)
        root.addLayout(foot)

        self.finished.connect(self._stop_preview_movie)

    def _make_card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        return card, lay

    def _build_step1_pet(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        # Left: Live Pet Preview Card
        prev_card, pc = self._make_card()
        prev_card.setFixedWidth(210)
        pc.addStretch(1)
        self._preview_lbl = QLabel()
        self._preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_lbl.setFixedSize(160, 160)
        pc.addWidget(self._preview_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        self._preview_name = QLabel(s.pet_name or "Chotu")
        self._preview_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_name.setStyleSheet("font-size: 15px; font-weight: 700; color: #38BDF8;")
        pc.addWidget(self._preview_name)
        hint = QLabel("Live Preview")
        hint.setObjectName("Subtle")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pc.addWidget(hint)
        pc.addStretch(1)
        lay.addWidget(prev_card)

        # Right: Customization Fields
        form_card, fc = self._make_card()
        fc.addWidget(QLabel("Pet Name"))
        self._pet_name = QLineEdit(s.pet_name or "Chotu")
        self._pet_name.setPlaceholderText("e.g. Chotu, Bob, Jarvis...")
        self._pet_name.textChanged.connect(lambda txt: self._preview_name.setText(txt.strip() or "Chotu"))
        fc.addWidget(self._pet_name)

        fc.addWidget(QLabel("Pet Skin"))
        self._skin = QComboBox()
        self._skin.addItems(skins.options())
        idx = self._skin.findText(s.skin)
        self._skin.setCurrentIndex(idx if idx >= 0 else 0)
        self._skin.currentTextChanged.connect(self._load_preview_skin)
        fc.addWidget(self._skin)

        fc.addWidget(QLabel("Language"))
        self._language = QComboBox()
        self._language.addItems(LANGUAGE_OPTIONS)
        lidx = self._language.findText(s.language)
        self._language.setCurrentIndex(lidx if lidx >= 0 else 0)
        fc.addWidget(self._language)

        fc.addWidget(QLabel("Personality"))
        self._personality = QComboBox()
        self._personality.addItems(list(companion.STYLES.keys()))
        pidx = self._personality.findText(s.personality)
        self._personality.setCurrentIndex(pidx if pidx >= 0 else 0)
        fc.addWidget(self._personality)

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Pet Size"))
        self._size_lbl = QLabel(f"{s.pet_size}px")
        self._size_lbl.setObjectName("Subtle")
        size_row.addStretch(1)
        size_row.addWidget(self._size_lbl)
        fc.addLayout(size_row)

        self._pet_size = QSlider(Qt.Orientation.Horizontal)
        self._pet_size.setRange(110, 220)
        self._pet_size.setValue(max(110, min(220, int(s.pet_size))))
        self._pet_size.valueChanged.connect(lambda v: self._size_lbl.setText(f"{v}px"))
        fc.addWidget(self._pet_size)
        fc.addStretch(1)
        lay.addWidget(form_card, 1)

        self._load_preview_skin(self._skin.currentText())
        return page

    def _build_step2_voice_ai(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        card, c = self._make_card()
        c.addWidget(QLabel("Gemini API Key (Optional — Offline PC Control & Voice Typing work without it)"))
        key_row = QHBoxLayout()
        self._api_key = QLineEdit(s.api_key)
        self._api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key.setPlaceholderText("Paste Gemini API key here (or leave empty for offline mode)")
        key_row.addWidget(self._api_key, 1)
        show_btn = QPushButton("Show")
        show_btn.setObjectName("GhostBtn")
        show_btn.setCheckable(True)
        show_btn.toggled.connect(
            lambda on: (
                self._api_key.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password),
                show_btn.setText("Hide" if on else "Show"),
            )
        )
        key_row.addWidget(show_btn)
        c.addLayout(key_row)

        c.addWidget(QLabel("AI Voice Style"))
        self._voice = QComboBox()
        self._voice.addItems(DEFAULT_VOICES)
        vidx = self._voice.findText(s.voice_name)
        self._voice.setCurrentIndex(vidx if vidx >= 0 else 0)
        c.addWidget(self._voice)
        lay.addWidget(card)

        card2, c2 = self._make_card()
        self._wake_cb = QCheckBox("Enable Hands-Free Wake Word (Offline faster-whisper)")
        self._wake_cb.setChecked(s.wake_word_enabled)
        c2.addWidget(self._wake_cb)

        from src.wake_word import discover_available_wake_models
        c2.addWidget(QLabel("Offline wake word"))
        self._wake_phrase = QComboBox()
        self._wake_phrase.addItems(list(dict.fromkeys([*discover_available_wake_models(), "hey bob", "hey chotu", s.wake_word_model])))
        self._wake_phrase.setCurrentText(s.wake_word_model)
        c2.addWidget(self._wake_phrase)

        note = QLabel("Tip: You can change any of these anytime in Settings.")
        note.setObjectName("Subtle")
        c2.addWidget(note)
        lay.addWidget(card2)
        lay.addStretch(1)
        return page

    def _build_step3_features(self, s: AppSettings) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        card, c = self._make_card()
        self._pc_cb = QCheckBox("Enable 3-Layer Smart PC Control (Offline apps, media, Wi-Fi, Bluetooth, timers)")
        self._pc_cb.setChecked(s.pc_control_enabled)
        c.addWidget(self._pc_cb)

        self._vt_cb = QCheckBox("Enable Pro Voice Typing / Dictation (Global hotkey: Ctrl+Shift+Space)")
        self._vt_cb.setChecked(s.voice_typing_enabled)
        c.addWidget(self._vt_cb)

        row = QHBoxLayout()
        col1 = QVBoxLayout()
        col1.addWidget(QLabel("Dictation Language"))
        self._vt_script = QComboBox()
        self._vt_script.addItems(DICTATION_SCRIPTS)
        sidx = self._vt_script.findText(s.voice_typing_script)
        self._vt_script.setCurrentIndex(sidx if sidx >= 0 else 0)
        col1.addWidget(self._vt_script)
        row.addLayout(col1, 1)

        col2 = QVBoxLayout()
        col2.addWidget(QLabel("Dictation Mode"))
        self._vt_mode = QComboBox()
        self._vt_mode.addItems(DICTATION_MODES)
        midx = self._vt_mode.findText(s.voice_typing_mode)
        self._vt_mode.setCurrentIndex(midx if midx >= 0 else 0)
        col2.addWidget(self._vt_mode)
        row.addLayout(col2, 1)
        c.addLayout(row)
        lay.addWidget(card)

        card2, c2 = self._make_card()
        self._sound_cb = QCheckBox("Enable Futuristic Launch Animation & Sound Effects")
        self._sound_cb.setChecked(s.sound_cues_enabled)
        c2.addWidget(self._sound_cb)

        self._autostart_cb = QCheckBox("Launch DesktopPetAI automatically when Windows starts")
        self._autostart_cb.setChecked(s.auto_start_windows)
        c2.addWidget(self._autostart_cb)
        lay.addWidget(card2)
        lay.addStretch(1)
        return page

    def _load_preview_skin(self, skin_name: str) -> None:
        self._stop_preview_movie()
        p = skins.path(skin_name, "idle")
        if p.exists():
            movie = QMovie(str(p))
            movie.setScaledSize(QSize(150, 150))
            self._preview_lbl.setMovie(movie)
            movie.start()
            self._movie = movie

    def _stop_preview_movie(self) -> None:
        if self._movie is not None:
            self._movie.stop()
            self._movie = None

    def _update_step_chrome(self) -> None:
        idx = self._stack.currentIndex()
        badges = [
            "STEP 1 OF 3  •  CUSTOMIZE YOUR PET",
            "STEP 2 OF 3  •  VOICE & AI BRAIN",
            "STEP 3 OF 3  •  POWER FEATURES & LAUNCH",
        ]
        titles = [
            f"Welcome to {__app_name__}",
            "Configure Voice & AI",
            "Ready for Launch",
        ]
        self._step_badge.setText(badges[idx])
        self._hero_title.setText(titles[idx])
        self._back_btn.setVisible(idx > 0)
        self._next_btn.setText("Launch My Pet 🚀" if idx == 2 else "Next →")

    def _go_back(self) -> None:
        idx = self._stack.currentIndex()
        if idx > 0:
            self._stack.setCurrentIndex(idx - 1)
            self._update_step_chrome()

    def _go_next(self) -> None:
        idx = self._stack.currentIndex()
        if idx < 2:
            self._stack.setCurrentIndex(idx + 1)
            self._update_step_chrome()
        else:
            self.accept()

    def build_settings(self) -> AppSettings:
        """Return updated AppSettings with user's onboarding choices and setup_completed=True."""
        return replace(
            self._settings,
            pet_name=self._pet_name.text().strip() or "Chotu",
            skin=self._skin.currentText() or "Robo",
            language=self._language.currentText(),
            personality=self._personality.currentText(),
            pet_size=int(self._pet_size.value()),
            api_key=self._api_key.text().strip(),
            voice_name=self._voice.currentText(),
            wake_word_enabled=self._wake_cb.isChecked(),
            wake_word_model=self._wake_phrase.currentText().strip() or "hey bob",
            pc_control_enabled=self._pc_cb.isChecked(),
            voice_typing_enabled=self._vt_cb.isChecked(),
            voice_typing_script=self._vt_script.currentText(),
            voice_typing_mode=self._vt_mode.currentText(),
            sound_cues_enabled=self._sound_cb.isChecked(),
            auto_start_windows=self._autostart_cb.isChecked(),
            setup_completed=True,
        )
