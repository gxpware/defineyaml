"""The badger / raccoon tips. Texts and conditions are in defineyaml_editor.helpers, shared
with the web editor; this only shows them.
"""

from __future__ import annotations

import random

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from defineyaml_editor.helpers import desktop_tips_for

from .theme import theme

FACES = {"badger": "🦡", "raccoon": "🦝"}


def helpers_on() -> bool:
    return str(QSettings().value("helpers", "true")).lower() != "false"


class HelperStrip(QFrame):
    hidden_by_user = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("helper")
        self.tips: list = []
        self.index = 0
        self.context: dict | None = None
        box = QVBoxLayout(self)
        box.setContentsMargins(10, 8, 10, 6)
        row = QHBoxLayout()
        box.addLayout(row)
        self.face = QLabel()
        self.face.setObjectName("helperFace")
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.face, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.text, 1)
        buttons = QHBoxLayout()
        box.addLayout(buttons)
        buttons.addStretch()
        for name, slot in (("Next tip", self.next_tip), ("Hide", self.hide_tips)):
            button = QPushButton(name)
            button.setObjectName("link")
            button.clicked.connect(lambda _=False, s=slot: s())
            buttons.addWidget(button)
        self.hide()

    def show_for(self, context: dict) -> None:
        """An unchanged context keeps the tip the user is reading."""
        if context == self.context:
            return
        self.context = context
        self.tips = desktop_tips_for(context)
        # Tips about the current state come first and stay first; the general ones
        # start anywhere, so a page doesn't open with the same joke every time.
        now = bool(self.tips) and "-now-" in self.tips[0].id
        self.index = 0 if now or not self.tips else random.randrange(len(self.tips))
        self._render()

    def next_tip(self) -> None:
        if self.tips:
            self.index = (self.index + 1) % len(self.tips)
            self._render()

    def hide_tips(self) -> None:
        self.set_on(False)
        self.hidden_by_user.emit()

    def set_on(self, on: bool) -> None:
        QSettings().setValue("helpers", "true" if on else "false")
        self._render()

    def refresh_look(self) -> None:
        self._render()

    def _render(self) -> None:
        self.setVisible(theme.fun and helpers_on() and bool(self.tips))
        if self.tips:
            tip = self.tips[self.index]
            self.face.setText(FACES.get(tip.who, ""))
            self.face.setAccessibleName(tip.who.capitalize())
            self.text.setText(tip.text)
