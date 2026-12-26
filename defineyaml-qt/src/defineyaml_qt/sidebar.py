"""The tree of kinds and objects, with a filter."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QHeaderView,
    QLineEdit,
    QMenu,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from defineyaml import tree

from .dataset_tree import DatasetTree
from .helper_strip import HelperStrip
from .home import FACES
from .theme import theme
from .widgets import enter_activates, key_text

_ROLE = Qt.ItemDataRole.UserRole


class Sidebar(QWidget):
    open_requested = Signal(str, str)  # kind, key

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root: Path | None = None
        self.menu_actions: list = []
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 4, 4, 8)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(f"Filter ({key_text('Ctrl+K')})")
        self.filter.setAccessibleName("Filter objects")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        self.filter.returnPressed.connect(self._open_first)
        box.addWidget(self.filter)
        self.tree = DatasetTree()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)  # the second: findings of the last check
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setMinimumSectionSize(0)
        self._findings: tuple = ((), False)  # findings, stale
        self.tree.setAccessibleName("Objects of the tree")
        self.tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        enter_activates(self.tree)
        self.tree.itemActivated.connect(self._activated)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.setIndentation(14)
        box.addWidget(self.tree, 1)
        self.helper = HelperStrip()
        box.addWidget(self.helper)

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
        scrolled = 0 if first else self.tree.verticalScrollBar().value()
        self.tree.clear()
        for spec in tree.KIND_SPECS.values():
            items = tree.list_items(root, spec.kind)
            label = f"{FACES[spec.kind]}  {spec.label}" if theme.fun else spec.label
            if spec.singleton:
                node = QTreeWidgetItem(self.tree, [label])
                node.setData(0, _ROLE, (spec.kind, spec.kind))
                if not items and spec.kind != "study":
                    node.setText(0, f"{label} (none yet)")
                node.setDisabled(not items and spec.kind == "study")
                continue
            node = QTreeWidgetItem(self.tree, [f"{label} ({len(items)})"])
            node.setData(0, _ROLE, (spec.kind, None))
            for item in items:
                child = QTreeWidgetItem(node, [" ".join(item["label"].split())])
                child.setToolTip(0, f"{item['label']}\n{item['key']}.yaml")
                child.setData(0, _ROLE, (spec.kind, item["key"]))
                self.tree.mark(child, spec.kind, item)
            node.setExpanded(
                spec.kind in expanded or (first and spec.kind == "datasets")
            )
        if selected:
            self.select(*selected)
        self._show_badges()
        self._apply_filter()
        if scrolled:
            self.tree.doItemsLayout()  # the scroll bar's range is set lazily
            self.tree.verticalScrollBar().setValue(scrolled)

    def set_findings(self, findings, stale: bool) -> None:
        self._findings = (findings, stale)
        self._show_badges()

    def _show_badges(self) -> None:
        """Errors and warnings per object and per kind; info doesn't badge."""
        findings, stale = self._findings
        counts: dict = {}
        for f in findings:
            if f.severity in ("error", "warning") and f.kind:
                for at in {(f.kind, f.key), (f.kind, None)}:
                    counts.setdefault(at, {"error": 0, "warning": 0})[f.severity] += 1
        colours = theme.colours
        bad = QColor(colours.bad if colours else "#b00020")
        gold = QColor(colours.gold if colours else "#8a5a00")
        for item in self._all():
            kind, key = item.data(0, _ROLE)
            found = counts.get((kind, key))
            text, tip = "", ""
            if found:
                errors, warnings = found["error"], found["warning"]
                text = str(errors + warnings)
                tip = f"{errors} errors, {warnings} warnings from the last check"
                if stale:
                    text = f"({text})"
                    tip += " - out of date, edited since"
                item.setForeground(1, QBrush(bad if errors else gold))
            font = item.font(1)
            font.setItalic(stale)
            font.setBold(not stale)
            item.setFont(1, font)
            item.setText(1, text)
            item.setToolTip(1, tip)
            item.setData(1, Qt.ItemDataRole.AccessibleDescriptionRole, tip)
        self.tree.setColumnHidden(1, not counts)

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

    def show_kind(self, kind: str) -> None:
        """Open a group, with its first object current."""
        self.filter.clear()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if top.data(0, _ROLE)[0] == kind:
                top.setExpanded(True)
                self.tree.setCurrentItem(top.child(0) or top)
                self.tree.scrollToItem(top, QTreeWidget.ScrollHint.PositionAtTop)
                self.tree.setFocus()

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
