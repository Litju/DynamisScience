"""Colours, type and the one stylesheet. Colour identifies a plan and nothing else; states are always written in words."""
from __future__ import annotations

from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

LIGHT = dict(bg="#ffffff", panel="#f5f5f3", raised="#ffffff", line="#dededa", strong="#8b8f96", ink="#15171a", soft="#5b6068", c0="#15171a", c1="#257de0", c2="#f47230", c3="#00b894",
             bar="#b9bcc1", notice="#fff3dc")
DARK = dict(bg="#121316", panel="#1a1c20", raised="#22252a", line="#33363d", strong="#777d87", ink="#eef0f2", soft="#a4aab3", c0="#eef0f2", c1="#338ced", c2="#e76624", c3="#00a888",
            bar="#4d525a", notice="#33280f")
FAMILY = "Segoe UI Variable Text"
SIZE = 14

SHEET = Template("""
* { font-family: "$family", "Segoe UI"; font-size: ${size}px; color: $ink; }
QMainWindow, QWidget#page, QScrollArea, QScrollArea > QWidget > QWidget { background: $bg; border: 0; }
QWidget#nav, QWidget#ask { background: $panel; }
QWidget#nav { border-right: 1px solid $line; } QWidget#ask { border-bottom: 1px solid $line; } QWidget#scope { background: $bg; border-bottom: 1px solid $line; }
QLabel { background: transparent; } QLabel[role="title"] { font-size: 24px; font-weight: 600; } QLabel[role="head"] { font-size: 15px; font-weight: 600; }
QLabel[role="soft"] { color: $soft; } QLabel[role="small"] { color: $soft; font-size: 13px; }
QPushButton { background: $raised; border: 1px solid $line; border-radius: 7px; padding: 0 12px; min-height: 32px; }
QPushButton:hover { border-color: $soft; } QPushButton:disabled { color: $strong; background: $panel; }
QPushButton:focus, QComboBox:focus, QDateEdit:focus, QLineEdit:focus, QTableWidget:focus, QSlider:focus, QCheckBox:focus { border: 2px solid $c1; }
QPushButton[kind="go"] { background: $ink; color: $bg; border-color: $ink; } QPushButton[kind="go"]:disabled { background: $strong; border-color: $strong; }
QPushButton[kind="tab"] { border-radius: 0; border-right: 0; } QPushButton[kind="tab"][last="true"] { border-right: 1px solid $line; } QPushButton[kind="tab"]:checked { background: $ink; color: $bg; border-color: $ink; }
QPushButton[kind="nav"] { text-align: left; background: transparent; border: 1px solid transparent; min-height: 38px; }
QPushButton[kind="nav"]:checked { background: $raised; border-color: $line; font-weight: 600; } QPushButton[kind="nav"]:focus { border: 2px solid $c1; }
QPushButton[kind="plan"] { text-align: left; min-height: 36px; } QPushButton[kind="plan"]:checked { border: 2px solid $ink; }
QPushButton[kind="question"] { text-align: left; padding: 10px 12px; min-height: 48px; }
QFrame[role="card"] { background: $raised; border: 1px solid $line; border-radius: 8px; } QFrame[role="quiet"] { background: $bg; border: 1px dashed $strong; border-radius: 8px; }
QFrame[role="notice"] { background: $notice; border-radius: 8px; } QFrame[role="proposal"] { background: $raised; border: 2px dashed $ink; border-radius: 9px; }
QLineEdit, QComboBox, QDateEdit { background: $raised; border: 1px solid $line; border-radius: 7px; min-height: 32px; padding: 0 8px; selection-background-color: $c1; selection-color: #ffffff; }
QComboBox::drop-down, QDateEdit::drop-down { border: 0; width: 24px; } QComboBox::down-arrow, QDateEdit::down-arrow { image: url("$chevron"); width: 12px; height: 12px; } QComboBox QAbstractItemView { background: $raised; border: 1px solid $strong; selection-background-color: $panel; selection-color: $ink; outline: 0; }
QTableWidget { background: $bg; border: 0; gridline-color: transparent; selection-background-color: $panel; selection-color: $ink; outline: 0; }
QHeaderView { background: $bg; border: 0; } QHeaderView::section { background: $bg; color: $soft; border: 0; border-bottom: 1px solid $strong; padding: 0 8px; font-size: 13px; font-weight: 400; }
QTableWidget::item { padding: 0 8px; border-bottom: 1px solid $line; }
QSlider { min-height: 24px; } QSlider::groove:horizontal { height: 4px; background: $line; border-radius: 2px; } QSlider::sub-page:horizontal { background: $ink; border-radius: 2px; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: $ink; }
QProgressBar { background: $line; border: 0; border-radius: 3px; max-height: 6px; min-height: 6px; } QProgressBar::chunk { background: $ink; border-radius: 3px; }
QScrollBar:vertical { width: 12px; background: transparent; } QScrollBar::handle:vertical { background: $line; border-radius: 4px; min-height: 40px; margin: 2px; } QScrollBar::handle:vertical:hover { background: $strong; }
QScrollBar:horizontal { height: 12px; background: transparent; } QScrollBar::handle:horizontal { background: $line; border-radius: 4px; min-width: 40px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; } QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolTip { background: $ink; color: $bg; border: 0; padding: 5px 8px; } QStatusBar { background: $panel; border-top: 1px solid $line; } QStatusBar QLabel { color: $soft; font-size: 13px; }
QCheckBox { spacing: 8px; } QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid $strong; border-radius: 4px; background: $raised; } QCheckBox::indicator:checked { background: $ink; border-color: $ink; image: url("$tick"); }
""")

_tokens = dict(LIGHT)


def token(name: str) -> QColor:
    return QColor(_tokens[name])


def slot(index: int) -> QColor:
    return QColor(_tokens[f"c{index % 4}"])


def font(bold: bool = False, size: int = SIZE) -> QFont:
    made = QFont(FAMILY)
    made.setPixelSize(size)
    made.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return made


def apply(app: QApplication, dark: bool | None = None) -> None:
    """Follow the system theme unless one is forced."""
    if dark is None:
        dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    _tokens.clear()
    _tokens.update(DARK if dark else LIGHT)
    app.setStyle("Fusion")
    palette = QPalette()
    for role, name in ((QPalette.ColorRole.Window, "bg"), (QPalette.ColorRole.Base, "bg"), (QPalette.ColorRole.Text, "ink"), (QPalette.ColorRole.WindowText, "ink"), (QPalette.ColorRole.Button, "raised"),
                       (QPalette.ColorRole.ButtonText, "ink"), (QPalette.ColorRole.Highlight, "panel"), (QPalette.ColorRole.HighlightedText, "ink"), (QPalette.ColorRole.PlaceholderText, "soft")):
        palette.setColor(role, token(name))
    app.setPalette(palette)
    app.setFont(font())
    app.setStyleSheet(SHEET.substitute(_tokens, family=FAMILY, size=SIZE, chevron=Path(__file__).with_name("chevron.svg").as_posix(),
                                       tick=Path(__file__).with_name("tick-dark.svg" if dark else "tick-light.svg").as_posix()))
