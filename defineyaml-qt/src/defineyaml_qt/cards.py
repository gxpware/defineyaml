"""The big friendly things on the start screen and the overview."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from .theme import theme


def _label(name: str, text: str = "", *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    return label


def section(text: str) -> QLabel:
    return _label("section", text)


class Hero(QFrame):
    def __init__(self, face: str, title: str, line: str = ""):
        super().__init__()
        self.setObjectName("hero")
        row = QHBoxLayout(self)
        row.setContentsMargins(28, 20, 28, 20)
        row.setSpacing(20)
        self.face = _label("heroFace", face)
        row.addWidget(self.face)
        column = QVBoxLayout()
        column.setSpacing(4)
        row.addLayout(column, 1)
        self.title = _label("heroTitle", title, wrap=True)
        self.line = _label("heroLine", line, wrap=True)
        column.addStretch()
        column.addWidget(self.title)
        column.addWidget(self.line)
        column.addStretch()


class Card(QPushButton):
    """A button with an emoji, a title and a note, optionally a big number."""

    def __init__(self, face: str, title: str, note: str = "", number: str = ""):
        super().__init__()
        self.setObjectName("card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(" ".join(filter(None, (number, title))))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(3)
        top = QHBoxLayout()
        box.addLayout(top)
        top.addWidget(_label("cardFace", face if theme.fun else ""))
        top.addStretch()
        if number:
            top.addWidget(_label("cardNumber", number))
        self.title = _label("cardTitle", title)
        self.note = _label("cardNote", note, wrap=True)
        box.addWidget(self.title)
        box.addWidget(self.note)
        box.addStretch()
        self.setMinimumHeight(118)
