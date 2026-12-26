"""Ctrl+P: type a few letters of any object or command, press Enter."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .theme import theme

_LIMIT = 60
SCATTERED = 1000


@dataclass(frozen=True)
class Entry:
    text: str
    run: Callable[[], object]


def score(query: str, text: str) -> int | None:
    """Lower is better, None is no match. Every word must occur, as letters in order;
    a word found whole beats scattered letters, an early one a late one."""
    text = text.lower()
    total = 0
    for word in query.lower().split():
        at = text.find(word)
        if at >= 0:
            total += at if at and text[at - 1].isalnum() else at // 4
            continue
        pos = -1
        for letter in word:
            pos = text.find(letter, pos + 1)
            if pos < 0:
                return None
        total += SCATTERED + pos
    return total


class Palette(QFrame):
    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setObjectName("palette")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self.entries: list[Entry] = []
        box = QVBoxLayout(self)
        self.edit = QLineEdit()
        self.edit.setAccessibleName("Find an object or a command")
        self.edit.textChanged.connect(self._fill)
        self.edit.installEventFilter(self)
        self.list = QListWidget()
        self.list.setAccessibleName("Matches")
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(lambda _: self._run())
        box.addWidget(self.edit)
        box.addWidget(self.list)
        self.hide()

    def open(self, entries: list[Entry]) -> None:
        self.entries = entries
        self.edit.setPlaceholderText(
            "What are we digging for?" if theme.fun else "Object or command"
        )
        self.edit.clear()
        self._fill()
        parent = self.parentWidget()
        self.resize(min(640, parent.width() - 40), min(430, parent.height() - 80))
        self.move((parent.width() - self.width()) // 2, 70)
        self.show()
        self.raise_()
        self.edit.setFocus()

    def _fill(self, _text: str = "") -> None:
        query = self.edit.text()
        found = [(score(query, e.text), i) for i, e in enumerate(self.entries)]
        found = sorted(f for f in found if f[0] is not None)
        if found and found[0][0] < SCATTERED:  # real hits: leave the guesses out
            found = [f for f in found if f[0] < SCATTERED]
        found = found[:_LIMIT]
        self.list.clear()
        for _score, i in found:
            item = QListWidgetItem(self.entries[i].text)
            item.setData(Qt.ItemDataRole.UserRole, i)
            self.list.addItem(item)
        if found:
            self.list.setCurrentRow(0)
        else:
            text = "Nothing. Not even a chicken bone." if theme.fun else "No match"
            self.list.addItem(text)
            self.list.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def _run(self) -> None:
        item = self.list.currentItem()
        index = item.data(Qt.ItemDataRole.UserRole) if item else None
        if index is None:
            return
        self.hide()
        self.entries[index].run()

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.FocusOut and self.isVisible():
            self.hide()
        if event.type() == QEvent.Type.KeyPress:
            key, count = event.key(), self.list.count()
            if key == Qt.Key.Key_Escape:
                self.hide()
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._run()
                return True
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and count:
                step = 1 if key == Qt.Key.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % count)
                return True
        return super().eventFilter(watched, event)
