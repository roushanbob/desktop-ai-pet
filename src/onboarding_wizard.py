"""All-in-one English First-Time Setup Wizard matching the Midnight Dark + Indigo UI theme."""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src import audio_quality as aq, companion, skins
from src.config import AppSettings, LANGUAGE_OPTIONS, get_resource_path
from src.settings_controls import ShortcutButton
from src.ui_theme import APP_DIALOG_QSS, bring_window_to_front


class OnboardingWizard(QDialog):
    """4-step modern dark first-time setup wizard covering API key, identity, voice, and features."""

    STEP_TITLES = (
        "1. API Key",
        "2. Pet Identity",
        "3. Voice & Audio",
        "4. Smart Features",
    )

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._settings = settings
        self.setWindowTitle("Desktop AI Pet — First-Time Setup")
        self.setMinimumSize(640, 560)
        self.resize(680, 590)
        self.setStyleSheet(APP_DIALOG_QSS)

        icon_path = get_resource_path("assets/icon.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header banner
        header = QWidget(self)
        header.setObjectName("DialogHeader")
        h_lay = QVBoxLayout(header)
        h_lay.setContentsMargins(24, 18, 24, 16)
        h_lay.setSpacing(6)

        title = QLabel("Welcome to Desktop AI Pet", header)
        title.setObjectName("DialogTitle")
        subtitle = QLabel(
            "Configure your Gemini API key, pet companion, voice profile, and smart controls in under a minute.",
            header,
        )
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        h_lay.addWidget(title)
        h_lay.addWidget(subtitle)

        # Step pills row
        pills_row = QHBoxLayout()
        pills_row.setSpacing(8)
        self._step_pills: list[QLabel] = []
        for text in self.STEP_TITLES:
            pill = QLabel(text, header)
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._step_pills.append(pill)
            pills_row.addWidget(pill, 1)
        h_lay.addLayout(pills_row)
        root.addWidget(header)

        # Stacked step pages
        body_wrap = QVBoxLayout()
        body_wrap.setContentsMargins(24, 18, 24, 14)
        body_wrap.setSpacing(14)

        self._stack = QStackedWidget(self)
        self._stack.addWidget(self._build_step_api())
        self._stack.addWidget(self._build_step_identity())
        self._stack.addWidget(self._build_step_voice())
        self._stack.addWidget(self._build_step_features())
        body_wrap.addWidget(self._stack, 1)

        # Footer navigation
        footer = QHBoxLayout()
        footer.setSpacing(10)
        self._back_btn = QPushButton("← Back", self)
        self._back_btn.clicked.connect(self._go_back)
        self._skip_btn = QPushButton("Skip for Now", self)
        self._skip_btn.clicked.connect(self._finish_setup)
        self._next_btn = QPushButton("Next →", self)
        self._next_btn.setObjectName("PrimaryBtn")
        self._next_btn.clicked.connect(self._go_next)

        footer.addWidget(self._back_btn)
        footer.addStretch(1)
        footer.addWidget(self._skip_btn)
        footer.addWidget(self._next_btn)
        body_wrap.addLayout(footer)
        root.addLayout(body_wrap, 1)

        self._set_step(0)

    def _build_step_api(self) -> QWidget:
        page = QWidget(self)
        lay = QVBoxLayout(page)
        lay.setSpacing(14)

        card = QFrame(page)
        card.setObjectName("CardPanel")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(18, 18, 18, 18)
        c_lay.setSpacing(12)

        sec = QLabel("Connect Your Gemini API Key", card)
        sec.setObjectName("SectionTitle")
        desc = QLabel(
            "Your key stays stored locally on your PC and powers Gemini Live voice, text chat, and proactive online reminders. "
            "You can create a free key in Google AI Studio.",
            card,
        )
        desc.setObjectName("HintText")
        desc.setWordWrap(True)
        c_lay.addWidget(sec)
        c_lay.addWidget(desc)

        key_row = QHBoxLayout()
        self.api_key_input = QLineEdit(self._settings.api_key, card)
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("Paste your Gemini API key (AIza...)")
        self._toggle_key_btn = QPushButton("Show", card)
        self._toggle_key_btn.setCheckable(True)
        self._toggle_key_btn.toggled.connect(self._on_toggle_key)
        key_row.addWidget(self.api_key_input, 1)
        key_row.addWidget(self._toggle_key_btn)
        c_lay.addLayout(key_row)

        verify_row = QHBoxLayout()
        self._test_key_btn = QPushButton("Validate Key Format", card)
        self._test_key_btn.clicked.connect(self._validate_key)
        self._key_status = QLabel("Optional during setup — you can also update it anytime in Settings.", card)
        self._key_status.setObjectName("HintText")
        self._key_status.setWordWrap(True)
        verify_row.addWidget(self._test_key_btn)
        verify_row.addWidget(self._key_status, 1)
        c_lay.addLayout(verify_row)

        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _build_step_identity(self) -> QWidget:
        page = QWidget(self)
        lay = QVBoxLayout(page)
        lay.setSpacing(12)

        card = QFrame(page)
        card.setObjectName("CardPanel")
        row = QHBoxLayout(card)
        row.setContentsMargins(18, 18, 18, 18)
        row.setSpacing(18)

        # Left preview box
        preview_col = QVBoxLayout()
        preview_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._skin_preview = QLabel(card)
        self._skin_preview.setFixedSize(140, 140)
        self._skin_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._skin_preview.setStyleSheet(
            "background-color: #0E1017; border: 1px solid #2A2F42; border-radius: 16px;"
        )
        preview_lbl = QLabel("Live Pet Preview", card)
        preview_lbl.setObjectName("HintText")
        preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_col.addWidget(self._skin_preview)
        preview_col.addWidget(preview_lbl)
        row.addLayout(preview_col)

        # Right form
        form = QFormLayout()
        form.setSpacing(10)
        self.name_input = QLineEdit(self._settings.pet_name, card)
        self.name_input.setPlaceholderText("e.g., Nova, Chotu, Jarvis")

        self.skin_combo = QComboBox(card)
        self.skin_combo.addItems(skins.options())
        self.skin_combo.setCurrentText(self._settings.skin)
        self.skin_combo.currentTextChanged.connect(self._update_skin_preview)

        self.style_combo = QComboBox(card)
        self.style_combo.addItems(list(companion.STYLES))
        self.style_combo.setCurrentText(self._settings.personality)

        self.language_combo = QComboBox(card)
        self.language_combo.addItems(LANGUAGE_OPTIONS)
        self.language_combo.setCurrentText(self._settings.language)

        self.size_spin = QSpinBox(card)
        self.size_spin.setRange(100, 220)
        self.size_spin.setSuffix(" px")
        self.size_spin.setValue(self._settings.pet_size)

        form.addRow("Pet Name", self.name_input)
        form.addRow("Skin", self.skin_combo)
        form.addRow("Personality", self.style_combo)
        form.addRow("Reply Language", self.language_combo)
        form.addRow("Pet Size", self.size_spin)
        row.addLayout(form, 1)

        lay.addWidget(card)
        lay.addStretch(1)
        self._update_skin_preview(self.skin_combo.currentText())
        return page

    def _build_step_voice(self) -> QWidget:
        page = QWidget(self)
        lay = QVBoxLayout(page)
        lay.setSpacing(12)

        card = QFrame(page)
        card.setObjectName("CardPanel")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(18, 18, 18, 18)
        c_lay.setSpacing(12)

        sec = QLabel("Voice & Microphone Preferences", card)
        sec.setObjectName("SectionTitle")
        c_lay.addWidget(sec)

        form = QFormLayout()
        form.setSpacing(10)

        self.mic_combo = QComboBox(card)
        self.mic_combo.addItem("Windows Default", "")
        try:
            for _, dev_name in aq.input_choices():
                self.mic_combo.addItem(dev_name, dev_name)
        except Exception:
            pass
        if self._settings.mic_name:
            idx = self.mic_combo.findData(self._settings.mic_name)
            if idx < 0:
                self.mic_combo.addItem("Disconnected • " + self._settings.mic_name, self._settings.mic_name)
                idx = self.mic_combo.count() - 1
            self.mic_combo.setCurrentIndex(idx)

        self.room_combo = QComboBox(card)
        self.room_combo.addItems(list(aq.MODES))
        self.room_combo.setCurrentText(self._settings.audio_mode)

        self.eq_combo = QComboBox(card)
        self.eq_combo.addItems(list(aq.EQ))
        self.eq_combo.setCurrentText(self._settings.speaker_eq)

        self.shortcut_btn = ShortcutButton(self._settings.shortcut_toggle_voice)

        form.addRow("Microphone", self.mic_combo)
        form.addRow("Room Profile", self.room_combo)
        form.addRow("Voice EQ", self.eq_combo)
        form.addRow("Mic ON / OFF Shortcut", self.shortcut_btn)
        c_lay.addLayout(form)

        self.one_turn_check = QCheckBox("Turn mic off automatically after one reply", card)
        self.one_turn_check.setChecked(self._settings.voice_one_turn)
        self.barge_check = QCheckBox("Allow voice interrupt / barge-in (best with headphones)", card)
        self.barge_check.setChecked(self._settings.barge_in_enabled)
        c_lay.addWidget(self.one_turn_check)
        c_lay.addWidget(self.barge_check)
        self.duplex_check = QCheckBox("Full duplex • send mic audio to Gemini during Live replies", card)
        self.duplex_check.setChecked(self._settings.full_duplex)
        def sync_duplex():
            enabled = self.barge_check.isChecked() and self.room_combo.currentText() != "Low CPU"
            self.duplex_check.setEnabled(enabled)
            if not enabled:
                self.duplex_check.setChecked(False)
        self.barge_check.toggled.connect(sync_duplex)
        self.room_combo.currentTextChanged.connect(sync_duplex)
        sync_duplex()
        c_lay.addWidget(self.duplex_check)

        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _build_step_features(self) -> QWidget:
        page = QWidget(self)
        lay = QVBoxLayout(page)
        lay.setSpacing(12)

        card = QFrame(page)
        card.setObjectName("CardPanel")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(18, 18, 18, 18)
        c_lay.setSpacing(10)

        sec = QLabel("Enable Smart Capabilities", card)
        sec.setObjectName("SectionTitle")
        c_lay.addWidget(sec)

        self.memory_check = QCheckBox(
            "Local AI Memory — remember your preferences and context privately on this PC", card
        )
        self.memory_check.setChecked(bool(getattr(self._settings, "auto_memory_enabled", True)))

        self.quick_controls_check = QCheckBox(
            "5 Quick Controls — Wi-Fi ON/OFF, Bluetooth ON/OFF, Brightness, Volume & YouTube Play", card
        )
        self.quick_controls_check.setChecked(bool(getattr(self._settings, "quick_controls_enabled", True)))

        self.sound_cues_check = QCheckBox(
            "Futuristic launch sound effects and subtle audio cues", card
        )
        self.sound_cues_check.setChecked(bool(getattr(self._settings, "sound_cues_enabled", True)))

        self.autostart_check = QCheckBox(
            "Launch Desktop AI Pet automatically when Windows starts", card
        )
        self.autostart_check.setChecked(bool(getattr(self._settings, "auto_start_windows", False)))

        for chk in (
            self.memory_check,
            self.quick_controls_check,
            self.sound_cues_check,
            self.autostart_check,
        ):
            c_lay.addWidget(chk)

        info = QLabel(
            "Proactive Voice Reminders are enabled automatically: your pet speaks reminders when online, "
            "stays silent while offline, and apologizes before delivering missed reminders once reconnected.",
            card,
        )
        info.setObjectName("HintText")
        info.setWordWrap(True)
        c_lay.addWidget(info)

        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _on_toggle_key(self, checked: bool) -> None:
        self.api_key_input.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self._toggle_key_btn.setText("Hide" if checked else "Show")

    def _validate_key(self) -> None:
        raw = self.api_key_input.text().strip()
        if not raw:
            self._key_status.setText("No API key entered yet.")
            self._key_status.setStyleSheet("color: #FBBF24; font-size: 11px;")
        elif len(raw) >= 20 and raw.startswith("AIza"):
            self._key_status.setText("Key format looks valid and ready to use.")
            self._key_status.setStyleSheet("color: #34D399; font-size: 11px;")
        else:
            self._key_status.setText("Unusual key format — double-check your Google AI Studio key.")
            self._key_status.setStyleSheet("color: #F87171; font-size: 11px;")

    def _update_skin_preview(self, skin_name: str) -> None:
        path = skins.path(skin_name, "idle")
        if path.exists():
            pix = QPixmap(str(path)).scaled(
                116,
                116,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._skin_preview.setPixmap(pix)
        else:
            self._skin_preview.setText(skin_name)

    def _set_step(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        self._back_btn.setEnabled(index > 0)
        is_last = index == self._stack.count() - 1
        self._next_btn.setText("Complete Setup & Launch" if is_last else "Next →")
        for i, pill in enumerate(self._step_pills):
            if i == index:
                pill.setStyleSheet(
                    "background-color: #312E81; color: #FFFFFF; border: 1px solid #6366F1; "
                    "border-radius: 8px; padding: 6px 8px; font-size: 11px; font-weight: 700;"
                )
            elif i < index:
                pill.setStyleSheet(
                    "background-color: #162425; color: #34D399; border: 1px solid #065F46; "
                    "border-radius: 8px; padding: 6px 8px; font-size: 11px; font-weight: 600;"
                )
            else:
                pill.setStyleSheet(
                    "background-color: #181B24; color: #8E95A5; border: 1px solid #262B38; "
                    "border-radius: 8px; padding: 6px 8px; font-size: 11px; font-weight: 500;"
                )

    def _go_back(self) -> None:
        idx = self._stack.currentIndex()
        if idx > 0:
            self._set_step(idx - 1)

    def _go_next(self) -> None:
        idx = self._stack.currentIndex()
        if idx < self._stack.count() - 1:
            self._set_step(idx + 1)
        else:
            self._finish_setup()

    def _finish_setup(self) -> None:
        self.accept()

    def open_in_front(self) -> int:
        bring_window_to_front(self)
        return self.exec()

    def build_updated_settings(self) -> AppSettings:
        return replace(
            self._settings,
            api_key=self.api_key_input.text().strip(),
            pet_name=self.name_input.text().strip() or "Chotu",
            skin=self.skin_combo.currentText(),
            personality=self.style_combo.currentText(),
            language=self.language_combo.currentText(),
            pet_size=self.size_spin.value(),
            mic_name=self.mic_combo.currentData() or "",
            mic_floor=self._settings.mic_floor if (self.mic_combo.currentData() or "") == self._settings.mic_name else 25,
            full_duplex=self.duplex_check.isChecked() and self.duplex_check.isEnabled(),
            audio_mode=self.room_combo.currentText(),
            speaker_eq=self.eq_combo.currentText(),
            shortcut_toggle_voice=self.shortcut_btn.value,
            voice_one_turn=self.one_turn_check.isChecked(),
            barge_in_enabled=self.barge_check.isChecked(),
            auto_memory_enabled=self.memory_check.isChecked(),
            memory_enabled=self.memory_check.isChecked(),
            quick_controls_enabled=self.quick_controls_check.isChecked(),
            sound_cues_enabled=self.sound_cues_check.isChecked(),
            auto_start_windows=self.autostart_check.isChecked(),
            setup_completed=True,
        )
