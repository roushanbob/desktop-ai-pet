"""Modern Obsidian + Indigo native Qt6 design system for Settings, Setup Wizard, and dialogs."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

APP_DIALOG_QSS = """
QDialog {
    background-color: #0B0D12;
    color: #F1F5F9;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
    font-size: 12.5px;
}
QWidget#DialogHeader {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #111520, stop:1 #161B2A);
    border-bottom: 1px solid #23293B;
}
QLabel#DialogTitle {
    color: #F8FAFC;
    font-size: 17px;
    font-weight: 700;
}
QLabel#DialogSubtitle {
    color: #94A3B8;
    font-size: 11.5px;
}
QLabel#SectionTitle, QLabel#PageTitle {
    color: #F1F5F9;
    font-size: 14px;
    font-weight: 700;
    padding-bottom: 4px;
}
QLabel#HintText {
    color: #8B95AA;
    font-size: 11px;
}
QLabel#StatusBadge {
    color: #A5B4FC;
    background-color: #161B29;
    border: 1px solid #2B334B;
    border-radius: 10px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: 600;
}
QLabel {
    color: #CBD5E1;
    background: transparent;
}
QFrame#CardPanel {
    background-color: #121621;
    border: 1px solid #232A3C;
    border-radius: 14px;
}
QTabWidget::pane {
    background-color: #10131C;
    border: 1px solid #22283A;
    border-radius: 14px;
    top: -1px;
    padding: 6px;
}
QTabBar::tab {
    background-color: #131722;
    color: #94A3B8;
    border: 1px solid #22283A;
    border-bottom: none;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    padding: 8px 10px;
    margin-right: 3px;
    font-weight: 600;
    font-size: 12px;
}
QTabBar::tab:hover {
    background-color: #1B2132;
    color: #F1F5F9;
}
QTabBar::tab:selected {
    background-color: #1E243B;
    color: #FFFFFF;
    border-color: #6366F1;
}
QScrollArea {
    background-color: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background-color: transparent;
}
QLineEdit, QSpinBox, QComboBox {
    background-color: #151925;
    color: #F8FAFC;
    border: 1px solid #283044;
    border-radius: 9px;
    padding: 7px 11px;
    min-height: 20px;
    selection-background-color: #4F46E5;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #6366F1;
    background-color: #1A1F2E;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #151925;
    color: #F1F5F9;
    border: 1px solid #303952;
    selection-background-color: #4F46E5;
    selection-color: #FFFFFF;
    outline: none;
}
QCheckBox {
    color: #E2E8F0;
    spacing: 9px;
    padding: 4px 0;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 6px;
    border: 1px solid #384158;
    background-color: #151925;
}
QCheckBox::indicator:hover {
    border-color: #6366F1;
}
QCheckBox::indicator:checked {
    background-color: #6366F1;
    border-color: #818CF8;
}
QListWidget, QPlainTextEdit {
    background-color: #111520;
    color: #E2E8F0;
    border: 1px solid #232A3C;
    border-radius: 11px;
    padding: 6px;
    outline: none;
}
QListWidget::item {
    padding: 7px 10px;
    border-radius: 8px;
    margin-bottom: 3px;
}
QListWidget::item:hover {
    background-color: #1B2132;
}
QListWidget::item:selected {
    background-color: #312E81;
    color: #FFFFFF;
}
QPushButton {
    background-color: #1A1F2E;
    color: #E2E8F0;
    border: 1px solid #2C344A;
    border-radius: 9px;
    padding: 7px 15px;
    font-weight: 600;
    font-size: 12px;
}
QPushButton:hover {
    background-color: #232A3E;
    border-color: #6366F1;
    color: #FFFFFF;
}
QPushButton:pressed {
    background-color: #161B28;
}
QPushButton:disabled {
    background-color: #131620;
    color: #64748B;
    border-color: #1F2534;
}
QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366F1, stop:1 #4F46E5);
    color: #FFFFFF;
    border: 1px solid #818CF8;
    padding: 8px 18px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4F46E5, stop:1 #4338CA);
}
QPushButton#DangerBtn {
    background-color: #2A141A;
    color: #FCA5A5;
    border: 1px solid #7F1D1D;
}
QPushButton#DangerBtn:hover {
    background-color: #7F1D1D;
    color: #FFFFFF;
}
QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 4px 2px 4px 0;
}
QScrollBar::handle:vertical {
    background: #2C3448;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #4B5775;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""


def bring_window_to_front(widget: QWidget) -> None:
    """Ensure a dialog or window always opens cleanly above the always-on-top pet."""
    flags = widget.windowFlags()
    widget.setWindowFlags(
        flags
        | Qt.WindowType.WindowStaysOnTopHint
        | Qt.WindowType.WindowTitleHint
        | Qt.WindowType.WindowCloseButtonHint
    )
    widget.show()
    widget.raise_()
    widget.activateWindow()
