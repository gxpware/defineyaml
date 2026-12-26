"""The start screen: recent trees, open a folder, create a tree, import define.xml."""

from __future__ import annotations

import random
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from defineyaml_editor import config
from defineyaml_editor.setup_tree import tree_label

from . import quips
from .cards import Card, Hero
from .theme import theme
from .widgets import enter_activates


class Launcher(QWidget):
    open_tree = Signal(object)  # Path
    open_folder = Signal()
    new_tree = Signal()
    import_tree = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards: list[Card] = []
        outer = QHBoxLayout(self)
        outer.addStretch(1)
        column = QVBoxLayout()
        outer.addLayout(column, 3)
        outer.addStretch(1)
        column.addSpacing(40)
        self.hero = Hero("🦝", "DefineYAML")
        column.addWidget(self.hero)
        column.addSpacing(16)
        buttons = QHBoxLayout()
        column.addLayout(buttons)
        buttons.setSpacing(12)
        for face, text, note, signal in (
            ("📂", "Open folder", "A tree you already regret", self.open_folder),
            ("🌱", "New tree", "Innocent. For now", self.new_tree),
            ("☣️", "Import define.xml", "Someone else's mess", self.import_tree),
        ):
            card = Card(face, text, note)
            card.clicked.connect(lambda _=False, s=signal: s.emit())
            buttons.addWidget(card)
            self.cards.append(card)
        column.addSpacing(16)
        label = QLabel("&Recent trees")
        label.setObjectName("section")
        column.addWidget(label)
        self.recent = QListWidget()
        self.recent.setAccessibleName("Recent trees")
        self.recent.setSpacing(3)
        label.setBuddy(self.recent)
        enter_activates(self.recent)
        self.recent.itemActivated.connect(
            lambda item: self.open_tree.emit(item.data(Qt.ItemDataRole.UserRole))
        )
        column.addWidget(self.recent, 1)
        column.addSpacing(40)

    def refresh(self) -> None:
        self.hero.face.setText("🦝" if theme.fun else "")
        self.hero.line.setText(random.choice(quips.STARTS) if theme.fun else "")
        for card in self.cards:
            card.note.setVisible(theme.fun)
        self.recent.clear()
        for path in config.get_recent_trees():
            info = tree_label(path)
            protocol = f" - {info['protocol']}" if info["protocol"] else ""
            item = QListWidgetItem(f"{info['name']}{protocol}\n{path}")
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.recent.addItem(item)
        if self.recent.count():
            self.recent.setCurrentRow(0)
        else:
            self.recent.addItem(
                "No trees opened yet. A clean record. Enjoy it."
                if theme.fun
                else "No trees opened yet"
            )
            self.recent.item(0).setFlags(Qt.ItemFlag.NoItemFlags)


class PathRow(QWidget):
    """A path field with a Browse button."""

    def __init__(self, title: str, *, directory: bool, parent=None):
        super().__init__(parent)
        self.title, self.directory = title, directory
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setAccessibleName(title)
        self.edit.setMinimumWidth(360)
        button = QPushButton("Browse...")
        button.clicked.connect(self._browse)
        row.addWidget(self.edit)
        row.addWidget(button)

    def _browse(self) -> None:
        if self.directory:
            path = QFileDialog.getExistingDirectory(self, self.title, self.edit.text())
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, self.title, self.edit.text(), "define.xml (*.xml);;All files (*)"
            )
        if path:
            self.edit.setText(path)


class FormDialog(QDialog):
    """OK / Cancel around a form layout."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        box = QVBoxLayout(self)
        self.form = QFormLayout()
        box.addLayout(self.form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def line(self, label: str, text: str = "") -> QLineEdit:
        edit = QLineEdit(text)
        edit.setMinimumWidth(320)
        self.form.addRow(label, edit)
        return edit

    def check(self, label: str) -> QCheckBox:
        box = QCheckBox(label)
        self.form.addRow("", box)
        return box


def default_parent() -> str:
    last = config.get_last_tree()
    return str(last.parent if last else Path.home())
