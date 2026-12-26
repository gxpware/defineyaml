"""Both sides changed the same file: see who did what, pick a side for each. Nothing is
applied until every file has a choice.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from defineyaml import vcs

from .history import change_table, fill_changes, when

_SIDES = {"mine": ("Mine", "Keep mine"), "theirs": ("Theirs", "Take theirs")}


def _who(commit: vcs.Commit | None) -> str:
    if commit is None:
        return "not committed by anyone known"
    return f"{commit.author}, {when(commit.date)}: {commit.message}"


class ConflictDialog(QDialog):
    def __init__(
        self, conflicts: list[vcs.Conflict], chosen: dict[str, str], parent=None
    ):
        super().__init__(parent)
        self.conflicts = conflicts
        self.chosen = {c.path: chosen[c.path] for c in conflicts if c.path in chosen}
        self.setWindowTitle("Conflicting changes")
        self.resize(1080, 640)
        box = QVBoxLayout(self)
        note = QLabel(
            "These files changed on both sides. Choose a side for each; nothing is "
            "changed until you press Resolve."
        )
        note.setWordWrap(True)
        box.addWidget(note)

        split = QSplitter(Qt.Orientation.Vertical)
        box.addWidget(split, 1)
        self.list = QTreeWidget()
        self.list.setAccessibleName("Conflicting files")
        self.list.setHeaderLabels(["File", "What happened", "Your choice"])
        self.list.setRootIsDecorated(False)
        header = self.list.header()
        for i in (0, 1):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        for conflict in conflicts:
            item = QTreeWidgetItem([conflict.path, conflict.reason, ""])
            item.setToolTip(1, conflict.reason)
            self.list.addTopLevelItem(item)
        split.addWidget(self.list)

        sides = QWidget()
        row = QHBoxLayout(sides)
        row.setContentsMargins(0, 0, 0, 0)
        self.who: dict[str, QLabel] = {}
        self.tables: dict[str, QTreeWidget] = {}
        self.radios: dict[str, QRadioButton] = {}
        self.group = QButtonGroup(self)
        for side, (title, choice) in _SIDES.items():
            frame = QGroupBox(title)
            column = QVBoxLayout(frame)
            who = QLabel()
            who.setTextFormat(Qt.TextFormat.PlainText)
            who.setWordWrap(True)
            column.addWidget(who)
            table = change_table(f"{title}: what changed")
            column.addWidget(table, 1)
            radio = QRadioButton(choice)
            radio.clicked.connect(lambda _=False, s=side: self.choose(s))
            self.group.addButton(radio)
            column.addWidget(radio)
            row.addWidget(frame)
            self.who[side], self.tables[side], self.radios[side] = who, table, radio
        split.addWidget(sides)
        split.setSizes([120, 450])

        bottom = QHBoxLayout()
        box.addLayout(bottom)
        for side, text in (("mine", "All mine"), ("theirs", "All theirs")):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, s=side: self.choose_all(s))
            bottom.addWidget(button)
        bottom.addStretch()
        buttons = QDialogButtonBox()
        self.resolve_button = buttons.addButton(
            "Resolve", QDialogButtonBox.ButtonRole.AcceptRole
        )
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        self.list.currentItemChanged.connect(lambda *_: self._show())
        self._mark()
        self.list.setCurrentItem(self.list.topLevelItem(0))

    def _current(self) -> vcs.Conflict:
        return self.conflicts[self.list.indexOfTopLevelItem(self.list.currentItem())]

    def _show(self) -> None:
        conflict = self._current()
        for side in _SIDES:
            mine = side == "mine"
            self.who[side].setText(
                _who(conflict.mine_by if mine else conflict.theirs_by)
            )
            text = conflict.mine if mine else conflict.theirs
            fill_changes(self.tables[side], vcs.describe.changes(conflict.base, text))
        picked = self.chosen.get(conflict.path)
        self.group.setExclusive(False)
        for side, radio in self.radios.items():
            radio.setChecked(side == picked)
        self.group.setExclusive(True)

    def _mark(self) -> None:
        for i, conflict in enumerate(self.conflicts):
            side = self.chosen.get(conflict.path)
            self.list.topLevelItem(i).setText(
                2, _SIDES[side][1] if side else "not chosen"
            )
        left = len(self.conflicts) - len(self.chosen)
        self.resolve_button.setEnabled(not left)
        self.resolve_button.setToolTip(
            f"{left} file(s) without a choice" if left else ""
        )

    def choose(self, side: str) -> None:
        self.chosen[self._current().path] = side
        self._mark()
        self._show()

    def choose_all(self, side: str) -> None:
        self.chosen = {c.path: side for c in self.conflicts}
        self._mark()
        self._show()

    def choices(self) -> dict[str, str]:
        return dict(self.chosen)
