"""Dialogs for linking a codelist and copying variables."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from defineyaml import tree
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml_editor import codelist_links


def _buttons(dialog: QDialog, box: QVBoxLayout, ok: str) -> QDialogButtonBox:
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText(ok)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    box.addWidget(buttons)
    return buttons


class LinkDialog(QDialog):
    """Pick a source codelist and see what this one's values would become."""

    def __init__(self, root: Path, key: str, parent=None):
        super().__init__(parent)
        self.root, self.key = root, key
        self.setWindowTitle("Link codelist")
        self.resize(640, 480)
        box = QVBoxLayout(self)
        note = QLabel(
            "The values of this codelist become the decodes of the one you pick. "
            "Its own terms are deleted."
        )
        note.setWordWrap(True)
        box.addWidget(note)
        self.source = QComboBox()
        self.source.setAccessibleName("Source codelist")
        for found in codelist_links.candidates(root, key)["candidates"]:
            hits = max(found["value_matches"], found["nci_matches"])
            match = f", {hits} match" if hits else ""
            self.source.addItem(
                f"{found['name']} ({found['term_count']} terms{match})", found["key"]
            )
        box.addWidget(self.source)
        self.rows = QTreeWidget()
        self.rows.setHeaderLabels(["Source code", "New value", "Now", "Change"])
        self.rows.setRootIsDecorated(False)
        self.rows.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        box.addWidget(self.rows, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        box.addWidget(self.summary)
        self.adopt = QCheckBox(
            "Keep my values: copy them into the source's decodes first"
        )
        box.addWidget(self.adopt)
        self.buttons = _buttons(self, box, "Link")
        self.source.currentIndexChanged.connect(lambda _: self.show_preview())
        self.show_preview()

    def source_key(self) -> str:
        return self.source.currentData()

    def show_preview(self) -> None:
        self.rows.clear()
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.adopt.hide()
        ok.setEnabled(False)
        if self.source_key() is None:
            self.summary.setText(
                "Nothing to link to: a source needs a decode on every term."
            )
            return
        try:
            preview = codelist_links.preview(self.root, self.key, self.source_key())
        except (ValueError, tree.NotFoundError, *LOAD_ERRORS) as exc:
            self.summary.setText(str(exc))
            return
        changes = {"same": "unchanged", "new": "new", "adoptable": "value differs"}
        for row in preview["rows"]:
            cells = [row["source_code"], row["value"], row["current"]]
            QTreeWidgetItem(
                self.rows,
                [*("" if c is None else str(c) for c in cells), changes[row["state"]]],
            )
        dropped = preview["dropped"]
        self.summary.setText(
            f"Dropped: {', '.join(map(str, dropped))}"
            if dropped
            else "Nothing dropped."
        )
        self.adopt.setVisible(bool(preview["adoptable"]))
        ok.setEnabled(True)


class CopyDialog(QDialog):
    """Which variables to copy from which dataset, and how."""

    def __init__(self, root: Path, target: str, existing: set[str], parent=None):
        super().__init__(parent)
        self.root, self.existing = root, existing
        self.setWindowTitle("Copy variables")
        self.resize(520, 520)
        box = QVBoxLayout(self)
        form = QFormLayout()
        box.addLayout(form)
        self.source = QComboBox()
        self.source.setAccessibleName("Source dataset")
        for item in tree.list_items(root, "datasets"):
            if item["key"] != target:
                self.source.addItem(item["label"], item["key"])
        form.addRow("From", self.source)
        self.variables = QListWidget()
        self.variables.setAccessibleName("Variables to copy")
        box.addWidget(self.variables, 1)
        self.duplicate = QCheckBox(
            "Give the copies their own methods, comments and value lists"
        )
        box.addWidget(self.duplicate)
        self.predecessor = QCheckBox("Set the origin to Predecessor")
        self.predecessor.setChecked(True)
        box.addWidget(self.predecessor)
        _buttons(self, box, "Copy")
        self.source.currentIndexChanged.connect(lambda _: self._fill())
        self._fill()

    def source_key(self) -> str:
        return self.source.currentData()

    def mode(self) -> str:
        return "duplicate" if self.duplicate.isChecked() else "share"

    def _fill(self) -> None:
        self.variables.clear()
        if self.source_key() is None:
            return
        try:
            data = tree.read_object(self.root, "datasets", self.source_key())
        except (tree.NotFoundError, *LOAD_ERRORS):
            return
        for var in data.get("variables") or []:
            name = var.get("name") if isinstance(var, dict) else None
            if not name:
                continue
            taken = name in self.existing
            item = QListWidgetItem(f"{name}  (already here)" if taken else name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setCheckState(Qt.CheckState.Unchecked)
            if taken:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.variables.addItem(item)

    def chosen(self) -> list[str]:
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for row in range(self.variables.count())
            if (item := self.variables.item(row)).checkState() == Qt.CheckState.Checked
        ]
