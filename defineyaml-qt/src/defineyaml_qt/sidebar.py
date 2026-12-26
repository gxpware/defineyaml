"""The tree of kinds and objects, with a filter."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QLineEdit,
    QMenu,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from defineyaml import tree

from .dataset_tree import DatasetTree

_ROLE = Qt.ItemDataRole.UserRole


class Sidebar(QWidget):
    open_requested = Signal(str, str)  # kind, key

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root: Path | None = None
        self.menu_actions: list = []
        box = QVBoxLayout(self)
        box.setContentsMargins(4, 4, 4, 4)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter (Ctrl+K)")
        self.filter.setAccessibleName("Filter objects")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        self.filter.returnPressed.connect(self._open_first)
        box.addWidget(self.filter)
        self.tree = DatasetTree()
        self.tree.setHeaderHidden(True)
        self.tree.setAccessibleName("Objects of the tree")
        self.tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tree.itemActivated.connect(self._activated)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        box.addWidget(self.tree)

    def load(self, root: Path) -> None:
        """(Re)read the file list, keeping what was expanded and selected."""
        expanded = {
            self.tree.topLevelItem(i).data(0, _ROLE)[0]
            for i in range(self.tree.topLevelItemCount())
            if self.tree.topLevelItem(i).isExpanded()
        }
        selected = self.selected()
        first = self.root != root
        self.root = root
        self.tree.clear()
        for spec in tree.KIND_SPECS.values():
            items = tree.list_items(root, spec.kind)
            if spec.singleton:
                node = QTreeWidgetItem(self.tree, [spec.label])
                node.setData(0, _ROLE, (spec.kind, spec.kind))
                if not items and spec.kind != "study":
                    node.setText(0, f"{spec.label} (none yet)")
                node.setDisabled(not items and spec.kind == "study")
                continue
            node = QTreeWidgetItem(self.tree, [f"{spec.label} ({len(items)})"])
            node.setData(0, _ROLE, (spec.kind, None))
            for item in items:
                label = " ".join(item["label"].split())
                child = QTreeWidgetItem(node, [label])
                child.setToolTip(0, f"{item['label']}\n{item['key']}.yaml")
                child.setData(0, _ROLE, (spec.kind, item["key"]))
                self.tree.mark(child, spec.kind, item)
            node.setExpanded(
                spec.kind in expanded or (first and spec.kind == "datasets")
            )
        if selected:
            self.select(*selected)
        self._apply_filter()

    def selected(self) -> tuple[str, str] | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        kind, key = item.data(0, _ROLE)
        return (kind, key) if key else None

    def select(self, kind: str, key: str) -> None:
        for item in self._all():
            if tuple(item.data(0, _ROLE)) == (kind, key):
                self.tree.setCurrentItem(item)
                return

    def _all(self):
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            yield top
            yield from (top.child(j) for j in range(top.childCount()))

    def _apply_filter(self) -> None:
        text = self.filter.text().strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            any_child = False
            for j in range(top.childCount()):
                child = top.child(j)
                _kind, key = child.data(0, _ROLE)
                hit = text in f"{child.text(0)} {key}".lower()
                child.setHidden(not hit)
                any_child |= hit
            hit_self = text in top.text(0).lower()
            top.setHidden(bool(text) and not (any_child or hit_self))
            if text and any_child:
                top.setExpanded(True)

    def _open_first(self) -> None:
        for item in self._all():
            kind, key = item.data(0, _ROLE)
            parent_hidden = item.parent() is not None and item.parent().isHidden()
            if key and not (item.isHidden() or parent_hidden or item.isDisabled()):
                self.tree.setCurrentItem(item)
                self.open_requested.emit(kind, key)
                return

    def _activated(self, item: QTreeWidgetItem) -> None:
        kind, key = item.data(0, _ROLE)
        if key and not item.isDisabled():
            self.open_requested.emit(kind, key)

    def _menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is not None:
            self.tree.setCurrentItem(item)
        menu = QMenu(self)
        menu.addActions(self.menu_actions)
        menu.exec(self.tree.viewport().mapToGlobal(pos))
