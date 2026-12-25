"""Small widget helpers shared by the pages."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget


def text(value: str = "", role: str = "", wrap: bool = True) -> QLabel:
    made = QLabel(value)
    made.setProperty("role", role)
    made.setWordWrap(wrap)
    made.setTextFormat(Qt.TextFormat.PlainText)
    if wrap:
        made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def button(title: str, action: Callable | None = None, kind: str = "", tip: str = "") -> QPushButton:
    made = QPushButton(title)
    made.setProperty("kind", kind)
    made.setAutoDefault(False)
    if tip:
        made.setToolTip(tip)
    if action:
        made.clicked.connect(lambda: action())
    return made


class Card(QPushButton):
    """A button whose words wrap: it grows until all of them fit."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setMinimumHeight(max(66, self.layout().totalHeightForWidth(self.width())))


def stack(*items, spacing: int = 10, margin: int = 0, across: bool = False) -> QWidget:
    """Widgets in a column, or in a row when ``across``. None is a stretch."""
    holder = QWidget()
    layout = (QHBoxLayout if across else QVBoxLayout)(holder)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(spacing)
    for item in items:
        layout.addStretch(1) if item is None else layout.addWidget(item)
    return holder


def row(*items, spacing: int = 8) -> QWidget:
    return stack(*items, spacing=spacing, across=True)


def frame(role: str, *items, spacing: int = 6) -> QFrame:
    made = QFrame()
    made.setProperty("role", role)
    layout = QVBoxLayout(made)
    layout.setContentsMargins(14, 10, 14, 10)
    layout.setSpacing(spacing)
    for item in items:
        layout.addWidget(item)
    return made


def scrolled(content: QWidget) -> QScrollArea:
    content.setObjectName("page")
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(content)
    return area


def clear(widget: QWidget) -> None:
    layout = widget.layout()
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


def choose(box: QComboBox, items: list[tuple[str, object]], current) -> None:
    """Refill a combo box without firing its signal."""
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    box.blockSignals(True)
    box.clear()
    for title, value in items:
        box.addItem(title, value)
    box.setCurrentIndex(next((i for i, (_, v) in enumerate(items) if v == current), -1))
    box.blockSignals(False)


def grid(items: list[QWidget], across: int = 3) -> QWidget:
    holder = QWidget()
    layout = QGridLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    for i, item in enumerate(items):
        layout.addWidget(item, i // across, i % across)
    for c in range(across):
        layout.setColumnStretch(c, 1)
    return holder


class Tabs(QWidget):
    """One choice from a few, as joined buttons."""

    def __init__(self, items: list[tuple[str, str]], action: Callable[[str], None], name: str):
        super().__init__()
        self.setAccessibleName(name)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.group, self.buttons = QButtonGroup(self), {}
        for key, title in items:
            b = button(title, lambda key=key: action(key), "tab")
            b.setCheckable(True)
            self.group.addButton(b)
            self.buttons[key] = b
            b.setProperty("last", key == items[-1][0])
            layout.addWidget(b)
        layout.addStretch(1)

    def pick(self, key: str) -> None:
        self.buttons[key].setChecked(True)


class Dial(QWidget):
    """A labelled slider that says its value in words."""

    def __init__(self, title: str, low: int, high: int, step: int, words: Callable[[int], str], action: Callable[[int], None]):
        super().__init__()
        self.step, self.words = step, words
        self.name, self.value = text(title, wrap=False), text("", "soft", wrap=False)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName(title)
        self.limits(low, high)
        self.slider.valueChanged.connect(self._say)
        self.slider.valueChanged.connect(lambda v: action(v * step))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(row(self.name, None, self.value))
        layout.addWidget(self.slider)

    def limits(self, low: int, high: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setRange(low // self.step, max(low, high) // self.step)
        self.slider.blockSignals(False)

    def _say(self, _=None) -> None:
        said = self.words(self.slider.value() * self.step)
        self.value.setText(said)
        self.slider.setAccessibleDescription(said)

    def put(self, value: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(round(value / self.step))
        self.slider.blockSignals(False)
        self._say()
