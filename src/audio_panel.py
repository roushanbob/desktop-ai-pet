"""Clean, lightweight Microphone & Audio settings panel."""
from PySide6.QtWidgets import (
    QComboBox,
    QCheckBox,
    QFormLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from src import audio_quality as aq
from src.settings_controls import Choice, DropDown


class AudioPanel(QScrollArea):
    def __init__(self, dlg, s):
        super().__init__()
        self.dlg = dlg
        self.s = s
        self.setWidgetResizable(True)
        page = QWidget()
        self.setWidget(page)
        col = QVBoxLayout(page)
        col.setContentsMargins(20, 16, 20, 16)
        col.setSpacing(12)
        col.addWidget(dlg._label("Mic & Audio", "PageTitle"))

        form = QFormLayout()
        form.setSpacing(10)
        col.addLayout(form)

        def combo(label, items, value):
            box = DropDown()
            box.addItems(items)
            box.setCurrentText(value)
            form.addRow(label, box)
            return box

        def preset(label, low, high, value, names):
            box = Choice(
                max(low, min(high, value)),
                names if len(names) > 1 else range(low, high + 1, 5),
                lambda n: names.get(n, f"{n}%"),
            )
            form.addRow(label, box)
            return box

        self.device = combo("Microphone", ["Windows default"], "")
        self.device.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.device.setMinimumContentsLength(18)
        try:
            for _, name in aq.input_choices():
                self.device.addItem(name, name)
        except Exception:
            pass
        if s.mic_name:
            if self.device.findData(s.mic_name) < 0:
                self.device.addItem("Disconnected • " + s.mic_name, s.mic_name)
            self.device.setCurrentIndex(self.device.findData(s.mic_name))

        self.mode = combo("Room profile", aq.MODES, s.audio_mode)
        self.sensitivity = preset(
            "Mic sensitivity",
            50,
            220,
            s.mic_sensitivity,
            {
                75: "Low • 75%",
                100: "Medium • 100%",
                135: "High • 135% (recommended)",
                180: "Ultra (Soft Voice) • 180%",
            },
        )
        self.eq = combo("Voice EQ", aq.EQ, s.speaker_eq)
        self.speed = preset(
            "Reply speed",
            80,
            125,
            s.voice_speed,
            {
                85: "Slow • 85%",
                95: "Relaxed • 95%",
                100: "Normal • 100% (recommended)",
                110: "Fast • 110%",
                120: "Very Fast • 120%",
            },
        )
        self.volume = preset(
            "Pet volume", 10, 150, s.voice_volume, {100: "Normal • 100% (recommended)"}
        )

        self.duplex = QCheckBox("Full duplex during replies in Headphones mode")
        self.duplex.setChecked(s.full_duplex)
        self.hybrid = QCheckBox("Use local speech-end detection with Gemini")
        self.hybrid.setChecked(s.hybrid_vad)
        form.addRow(self.duplex)
        form.addRow(self.hybrid)

        def sync_mode(*_):
            supported = self.mode.currentText() != "Low CPU"
            self.hybrid.setEnabled(supported)
            self.duplex.setEnabled(supported and dlg.barge.isChecked())
            if not self.duplex.isEnabled():
                self.duplex.setChecked(False)

        self.mode.currentTextChanged.connect(sync_mode)
        dlg.barge.toggled.connect(sync_mode)
        sync_mode()
        hint = QLabel(
            "Speakers use echo protection. Only confirmed interruptions send buffered speech during playback. "
            "Low CPU disables local speech-end detection and speaker interruption. "
            "Soft speech boost and adaptive noise floor are automatic. "
            "Use 'Ultra (Soft Voice) • 180%' if you speak very softly, or 'Low CPU' on older PCs."
        )
        hint.setWordWrap(True)
        hint.setObjectName("HintText")
        col.addWidget(hint)
        col.addStretch(1)

    def values(self):
        barge_on = bool(self.dlg.barge.isChecked())
        mode = self.mode.currentText()
        return dict(
            hybrid_vad=self.hybrid.isChecked(),
            full_duplex=barge_on and self.duplex.isChecked() and mode != "Low CPU",
            mic_name=self.device.currentData() or "",
            mic_floor=self.s.mic_floor if (self.device.currentData() or "") == self.s.mic_name else 25,
            audio_mode=mode,
            mic_sensitivity=self.sensitivity.value(),
            voice_speed=self.speed.value(),
            voice_volume=self.volume.value(),
            speaker_eq=self.eq.currentText(),
        )
