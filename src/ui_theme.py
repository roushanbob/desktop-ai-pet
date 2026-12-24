"""Shared Midnight Dark + Indigo glass design system for Settings, Setup Wizard, and dialogs."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

APP_DIALOG_QSS = """
QDialog {
    background-color: #0E0F13;
    color: #F3F4F6;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
    font-size: 12.5px;
}
QWidget#DialogHeader {
    background-color: #14161C;
    border-bottom: 1px solid #242834;
}
QLabel#DialogTitle {
    color: #F9FAFB;
    font-size: 17px;
    font-weight: 700;
}
QLabel#DialogSubtitle {
    color: #9CA3AF;
    font-size: 11.5px;
}
QLabel#SectionTitle, QLabel#PageTitle {
    color: #E5E7EB;
    font-size: 14px;
    font-weight: 700;
    padding-bottom: 4px;
}
QLabel#HintText {
    color: #8E95A5;
    font-size: 11px;
}
QLabel#StatusBadge {
    color: #A5B4FC;
    background-color: #1A1D27;
    border: 1px solid #2D3244;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
QLabel {
    color: #D1D5DB;
    background: transparent;
}
QFrame#CardPanel {
    background-color: #14171F;
    border: 1px solid #252A36;
    border-radius: 12px;
}
QTabWidget::pane {
    background-color: #12141A;
    border: 1px solid #252936;
    border-radius: 12px;
    top: -1px;
    padding: 6px;
}
QTabBar::tab {
    background-color: #161922;
    color: #9CA3AF;
    border: 1px solid #252936;
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
    font-size: 12px;
}
QTabBar::tab:hover {
    background-color: #1E2230;
    color: #E5E7EB;
}
QTabBar::tab:selected {
    background-color: #202438;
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
    background-color: #181B24;
    color: #F9FAFB;
    border: 1px solid #2B3040;
    border-radius: 8px;
    padding: 7px 10px;
    min-height: 20px;
    selection-background-color: #4F46E5;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #6366F1;
    background-color: #1C202B;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #181B24;
    color: #F3F4F6;
    border: 1px solid #31374A;
    selection-background-color: #4F46E5;
    selection-color: #FFFFFF;
    outline: none;
}
QCheckBox {
    color: #E5E7EB;
    spacing: 8px;
    padding: 3px 0;
}
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid #3A4154;
    background-color: #181B24;
}
QCheckBox::indicator:hover {
    border-color: #6366F1;
}
QCheckBox::indicator:checked {
    background-color: #6366F1;
    border-color: #818CF8;
}
QListWidget {
    background-color: #14171F;
    color: #E5E7EB;
    border: 1px solid #262B38;
    border-radius: 10px;
    padding: 6px;
    outline: none;
}
QListWidget::item {
    padding: 7px 10px;
    border-radius: 7px;
    margin-bottom: 3px;
}
QListWidget::item:hover {
    background-color: #1E2230;
}
QListWidget::item:selected {
    background-color: #312E81;
    color: #FFFFFF;
}
QPushButton {
    background-color: #1E222E;
    color: #E5E7EB;
    border: 1px solid #2F3547;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
    font-size: 12px;
}
QPushButton:hover {
    background-color: #262C3D;
    border-color: #6366F1;
    color: #FFFFFF;
}
QPushButton:pressed {
    background-color: #1A1E2A;
}
QPushButton:disabled {
    background-color: #161820;
    color: #6B7280;
    border-color: #222633;
}
QPushButton#PrimaryBtn {
    background-color: #6366F1;
    color: #FFFFFF;
    border: 1px solid #818CF8;
    padding: 8px 18px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background-color: #4F46E5;
}
QPushButton#DangerBtn {
    background-color: #2A161B;
    color: #FCA5A5;
    border: 1px solid #7F1D1D;
}
QPushButton#DangerBtn:hover {
    background-color: #7F1D1D;
    color: #FFFFFF;
}
QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 4px 2px 4px 0;
}
QScrollBar::handle:vertical {
    background: #2E3445;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #4B556E;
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
