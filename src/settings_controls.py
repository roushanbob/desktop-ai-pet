"""Mouse-friendly controls shared by the settings pages."""
from PySide6.QtCore import Qt, Signal, QDateTime
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QPushButton, QHBoxLayout,
    QDateEdit, QLineEdit, QLabel, QMessageBox, QStyle, QStyleOptionButton)


class Switch(QCheckBox):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setText(text)

    def setText(self, text):
        # Qt checkboxes do not wrap labels automatically.
        import textwrap
        self.setAccessibleName(text)
        super().setText(textwrap.fill(text, width=36, break_long_words=False,
                                     break_on_hyphens=False))

    def paintEvent(self, event):
        super().paintEvent(event)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        rect = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, opt, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#ffffff" if self.isChecked() else "#b5bfd1"))
        x = rect.right()-15 if self.isChecked() else rect.left()+3
        painter.drawEllipse(x, rect.center().y()-6, 13, 13)
        painter.end()


class DropDown(QComboBox):
    def __init__(self):
        super().__init__()
        self.setMaxVisibleItems(10)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(4)

    def wheelEvent(self, event):
        # Scrolling long settings pages must not change a selection.
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor("#B5BFD1"))
        x, y = self.width()-18, self.height()//2
        painter.drawLine(x-4,y-2,x,y+2)
        painter.drawLine(x,y+2,x+4,y-2)
        painter.end()


class Choice(DropDown):
    """Keep selected numbers independent of their human-readable labels."""
    def __init__(self, value, options, label=str):
        super().__init__()
        for n in sorted(set(options) | {value}):
            self.addItem(label(n), n)
        self.setValue(value)

    def value(self):
        return self.currentData()

    def setValue(self, value):
        self.setCurrentIndex(self.findData(value))


class ShortcutButton(QPushButton):
    recording = Signal(bool)
    changed = Signal(str)

    def __init__(self, value=""):
        super().__init__()
        self.active = False
        self.setAutoDefault(False)
        self.setShortcutValue(value)
        self.clicked.connect(self.record)
        self.setToolTip("Click, then press Ctrl, Alt or Shift with a letter, number, Space or F1–F12. Esc cancels.")

    def setShortcutValue(self, value):
        self.value = value
        self.setText(value or "Record keys")
        self.changed.emit(value)

    def record(self):
        if self.active:
            self.finish()
            return
        self.setFocus()
        self.active = True
        self.recording.emit(True)
        self.setText("Press keys…")

    def finish(self):
        if self.active:
            self.active = False
            self.recording.emit(False)
            self.setText(self.value or "Record keys")

    def focusOutEvent(self, event):
        self.finish()
        super().focusOutEvent(event)

    def event(self, event):
        from PySide6.QtCore import QEvent
        if self.active and event.type() == QEvent.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if not self.active:
            return super().keyPressEvent(event)
        key = event.key()
        if key == Qt.Key_Escape:
            self.finish()
            return
        mods = event.modifiers()
        parts = [name for flag, name in ((Qt.ControlModifier,"Ctrl"),
            (Qt.AltModifier,"Alt"),(Qt.ShiftModifier,"Shift")) if mods & flag]
        if key in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift) or event.isAutoRepeat():
            return
        if not parts or mods & (Qt.MetaModifier | Qt.KeypadModifier):
            self.setText("Use Ctrl / Alt / Shift")
            return
        if Qt.Key_A <= key <= Qt.Key_Z or Qt.Key_0 <= key <= Qt.Key_9:
            name = chr(key)
        elif Qt.Key_F1 <= key <= Qt.Key_F12:
            name = f"F{key-Qt.Key_F1+1}"
        elif key == Qt.Key_Space:
            name = "Space"
        else:
            self.setText("Try a letter or F1–F12")
            return
        self.setShortcutValue("+".join(parts+[name]))
        self.finish()


def add_presets(layout, editor, prompt, options):
    row = QHBoxLayout()
    box = DropDown()
    box.addItem(prompt)
    box.addItems(options)
    button = QPushButton("Add")
    button.setEnabled(False)
    box.currentIndexChanged.connect(lambda i: button.setEnabled(i > 0))
    def add():
        text = box.currentText()
        if box.currentIndex() and text.casefold() not in editor.toPlainText().casefold().splitlines():
            editor.appendPlainText(text)
        box.setCurrentIndex(0)
    button.clicked.connect(add)
    row.addWidget(box, 1)
    row.addWidget(button)
    layout.addLayout(row)


def reminder_picker(layout, editor):
    now = QDateTime.currentDateTime().addSecs(3600)
    row = QHBoxLayout()
    date = QDateEdit(now.date())
    date.setCalendarPopup(True)
    date.setDisplayFormat("dd MMM yyyy")
    date.setMinimumDate(QDateTime.currentDateTime().date())
    hour = Choice(now.time().hour(), range(24), lambda n:f"{n:02d}")
    minute = Choice(now.time().minute(), range(60), lambda n:f"{n:02d}")
    for widget in (date, hour, QLabel(":"), minute):
        row.addWidget(widget)
    layout.addLayout(row)
    row = QHBoxLayout()
    message = QLineEdit()
    message.setMaxLength(123)
    message.setPlaceholderText("Reminder message")
    add = QPushButton("Add reminder")
    def insert():
        if not message.text().strip():
            message.setFocus()
            return
        stamp = QDateTime(date.date(), now.time())
        time = stamp.time()
        time.setHMS(hour.value(), minute.value(), 0)
        stamp.setTime(time)
        if stamp <= QDateTime.currentDateTime():
            QMessageBox.warning(editor, "Reminder", "Choose a future date and time.")
            return
        editor.appendPlainText(stamp.toString("yyyy-MM-dd HH:mm")+" "+message.text().strip())
        message.clear()
    add.clicked.connect(insert)
    message.returnPressed.connect(insert)
    row.addWidget(message, 1)
    row.addWidget(add)
    layout.addLayout(row)
    return date, hour, minute, message, add
