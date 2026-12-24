"""Companion preferences and local progress dashboard."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QMovie
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QCheckBox, QComboBox, QPlainTextEdit, QSpinBox, QProgressBar, QFileDialog, QMessageBox)
from src.settings_controls import DropDown, Choice, Switch, add_presets, reminder_picker
from src import companion as c, skins


def page(name):
    widget = QWidget()
    widget.setStyleSheet("""
        QPlainTextEdit {background:#111215; color:#F3F4F6; padding:8px; border:1px solid #2C313D; border-radius:8px}
        QPushButton {background:#21252F; color:#E5E7EB; padding:7px 12px; border-radius:8px; border:1px solid #303645; font-weight:600}
        QPushButton:checked {background:rgba(99,102,241,38); color:#C7D2FE; border:1px solid #6366F1}
        QPushButton:hover {background:#2A2F3C; border-color:#6366F1}
        QProgressBar {background:#232732; border-radius:5px; border:0}
        QProgressBar::chunk {background:#6366F1; border-radius:5px}
    """)
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(21,16,21,16)
    layout.setSpacing(9)
    title = QLabel(name)
    title.setObjectName("PageTitle")
    layout.addWidget(title)
    return widget, layout


def caption(layout, text):
    label = QLabel(text)
    label.setObjectName("HintText")
    label.setWordWrap(True)
    layout.addWidget(label)
    return label


def row(layout):
    line = QHBoxLayout()
    layout.addLayout(line)
    return line


def toggle(layout, text, state):
    box = Switch(text)
    box.setChecked(state)
    layout.addWidget(box)
    return box


def spin(layout, label, value, lo, hi):
    layout.addWidget(QLabel(label))
    if hi == 23:
        control = Choice(value, range(24), lambda n:f"{n:02d}:00")
    else:
        control = Choice(value, range(lo, hi+1, 5), lambda n:str(n) if n else "Off")
    layout.addWidget(control)
    return control


def editor(layout, value, hint, h):
    control = QPlainTextEdit()
    control.setPlainText(value)
    control.setPlaceholderText(hint)
    control.setFixedHeight(h)
    layout.addWidget(control)
    return control


class Preferences:
    def __init__(self, stack, s):
        self.s = s
        self.reset_hours = False
        self.look, layout = page("Choose your companion")
        stack.addWidget(self.look)
        self.buttons = {}
        strip = row(layout)
        for name in c.SKINS:
            button = QPushButton()
            button.setIcon(QIcon(str(skins.path(name,"idle"))))
            button.setIconSize(QSize(48,48))
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setCheckable(True)
            button.clicked.connect(lambda checked, key=name: self.skin.setCurrentText(key) or self.preview())
            strip.addWidget(button)
            self.buttons[name] = button
        line = row(layout)
        self.portrait = QLabel()
        self.portrait.setFixedSize(108,108)
        line.addWidget(self.portrait)
        side = QVBoxLayout()
        line.addLayout(side,1)
        self.skin = DropDown()
        self.skin.addItems(skins.options())
        self.skin.setCurrentText(s.skin)
        side.addWidget(self.skin)
        import_btn = QPushButton("Import skin folder…")
        import_btn.clicked.connect(self.install)
        side.addWidget(import_btn)
        caption(side,"Choose a folder with idle.webp. Other state files are optional.")
        line = row(layout)
        line.addWidget(QLabel("Animation preview"))
        self.pose = DropDown()
        self.pose.addItems([name.title() for name in c.STATES])
        line.addWidget(self.pose, 1)
        self.pose.currentTextChanged.connect(self.preview)
        self.skin.currentTextChanged.connect(self.preview)
        self.preview()
        layout.addWidget(QLabel("Personality"))
        self.style = DropDown()
        self.style.addItems(list(c.STYLES))
        self.style.setCurrentText(s.personality)
        layout.addWidget(self.style)
        self.tip = caption(layout, "")
        self.custom = editor(layout,s.custom_style,"Describe the tone and style you prefer (400 characters)",72)
        self.style.currentTextChanged.connect(self.style_changed)
        self.style_changed()
        caption(layout,"Change the voice independently in Voice & Models.")
        layout.addStretch()
        page2, layout = page("Habits & suggestions")
        stack.addWidget(page2)
        self.track = toggle(layout,"Learn my routine on this PC",s.tracking)
        caption(layout,"Samples the active app locally every 30 seconds. Only study dates by hour are saved. No titles, keystrokes or images are stored.")
        self.tips = toggle(layout,"Allow proactive suggestions",s.suggestions)
        self.dnd = toggle(layout,"Do Not Disturb • pause tips and alerts",s.dnd)
        line = row(layout)
        self.start = spin(line,"Start hour",s.work_start,0,23)
        self.end = spin(line,"End hour",s.work_end,0,23)
        caption(layout,"Local 24-hour clock. Equal start and end allows all hours.")
        line = row(layout)
        self.gap = spin(line,"Tip gap (min)",s.frequency,5,240)
        self.water = spin(line,"Water (min)",s.water_minutes,0,240)
        caption(layout,"Water at 0 disables hydration tips. Tips need both permissions. Fullscreen apps silence tips.")
        self.ignore = editor(layout,s.ignore_apps,"Ignore apps or title keywords, one per line",59)
        add_presets(layout, self.ignore, "Ignore a common app…",
                    ["Chrome", "Firefox", "WhatsApp", "Zoom", "Teams", "Discord"])
        learned = ", ".join(f"{h:02d}:00" for h in range(24) if len(set(s.study_hours.get(str(h),[])))>=3)
        self.learned = caption(layout, "Usual study hours • " + (learned or "Waiting for three different days"))
        reset = QPushButton("Forget learned study hours")
        reset.clicked.connect(lambda: self.reset(reset))
        layout.addWidget(reset)
        caption(layout,"Start a 25-minute focus session with /focus. Use /stopfocus to end it early.")
        layout.addStretch()
        page3, layout = page("Friendship & plans")
        stack.addWidget(page3)
        self.bond = toggle(layout, "Earn friendship XP", s.friendship)
        n = c.level(s)
        self.rank = QLabel(f"Level {n}   •   {c.tier(n)[1]}   •   {s.xp} XP   •   {c.days(s)} days together" if n else "Progress paused")
        self.rank.setWordWrap(True)
        layout.addWidget(self.rank)
        bar = QProgressBar()
        bar.setFixedHeight(10)
        bar.setTextVisible(False)
        bar.setValue(s.xp%100 if n<100 else 100)
        layout.addWidget(bar)
        caption(layout, "   •   ".join(f"{a}  {b}" for a,_,b in c.TIERS))
        caption(layout,"First activity +20 daily, chat or voice +10, focus +25, task +30, goal +50. No XP loss.")
        layout.addWidget(QLabel("Local plans • one task or goal per line"))
        self.tasks = editor(layout,"\n".join(s.tasks),"Task   Review notes\nGoal   Learn Python",78)
        caption(layout,"Add with /task or /goal in chat. Use /tasks to list and /done 1 to finish.")
        layout.addWidget(QLabel("Local reminders • choose a date and time below"))
        self.spoken = toggle(layout,"Speak reminders aloud with the Windows voice",s.spoken_reminders)
        self.reminders = editor(layout,s.reminders,"2027-01-10 18:30   Practice Python",69)
        self.picker = reminder_picker(layout, self.reminders)
        caption(layout,"The app checks reminders while running. Missed reminders appear when available. Plans and alerts stay local.")
        layout.addStretch()

    def reset(self, button):
        self.reset_hours = True
        self.learned.setText("No learned hours after saving")
        button.setText("Study hours will clear when saved")

    def preview(self):
        name = self.skin.currentText()
        for key, button in self.buttons.items():
            button.setChecked(key==name)
        if hasattr(self,"movie"):
            self.movie.stop()
        self.movie = QMovie(str(skins.path(name,self.pose.currentText().lower())))
        self.movie.setScaledSize(QSize(108,108))
        self.portrait.setMovie(self.movie)
        if self.look.isVisible():
            self.movie.start()

    def style_changed(self):
        self.tip.setText(c.STYLES[self.style.currentText()])
        self.custom.setVisible(self.style.currentText()=="Custom")

    def install(self):
        path = QFileDialog.getExistingDirectory(self.look,"Choose a WebP skin folder")
        if path:
            try:
                name = skins.install(path)
                self.skin.addItem(name)
                self.skin.setCurrentText(name)
            except Exception as exc:
                QMessageBox.warning(self.look,"Skin import failed",str(exc))

    def values(self):
        return dict(skin=self.skin.currentText(),personality=self.style.currentText(),
            custom_style=self.custom.toPlainText().strip()[:400],friendship=self.bond.isChecked(),
            tracking=self.track.isChecked(),suggestions=self.tips.isChecked(),dnd=self.dnd.isChecked(),
            work_start=self.start.value(),work_end=self.end.value(),frequency=self.gap.value(),
            water_minutes=self.water.value(),ignore_apps=self.ignore.toPlainText(),
            study_hours={} if self.reset_hours else self.s.study_hours,
            spoken_reminders=self.spoken.isChecked(),
            reminders=self.reminders.toPlainText().strip(),
            tasks=[t.strip() for t in self.tasks.toPlainText().splitlines() if t.strip()])
