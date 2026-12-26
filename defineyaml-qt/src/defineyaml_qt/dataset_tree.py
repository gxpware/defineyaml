"""The object tree with datasets that can be dragged into order (or moved with
move_dataset). Nothing is reordered here: the new order is asked for, and the list
is rebuilt from disk.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem

_ROLE = Qt.ItemDataRole.UserRole  # sidebar.py: (kind, key)
_NAME = Qt.ItemDataRole.UserRole + 1


class DatasetTree(QTreeWidget):
    order_requested = Signal(list)  # dataset names

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)

    def mark(self, child: QTreeWidgetItem, kind: str, item: dict) -> None:
        """Remember the object's name; only datasets can be picked up."""
        child.setData(0, _NAME, item.get("name"))
        flags = child.flags() & ~Qt.ItemFlag.ItemIsDropEnabled
        if kind != "datasets":
            flags &= ~Qt.ItemFlag.ItemIsDragEnabled
        child.setFlags(flags)

    def dropEvent(self, event) -> None:
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        source = self.currentItem()
        target = self.itemAt(event.position().toPoint())
        if source is None or target is None or source.parent() is None:
            return
        parent = source.parent()
        kind, key = source.data(0, _ROLE)
        if kind != "datasets":
            return
        if target is parent:
            self.move_dataset(key, 0)
        elif target.parent() is parent:
            # where the line was drawn: above or below the row under the mouse
            below = QAbstractItemView.DropIndicatorPosition.BelowItem
            index = parent.indexOfChild(target) + (
                self.dropIndicatorPosition() == below
            )
            # counted without the one being moved
            self.move_dataset(key, index - (parent.indexOfChild(source) < index))

    def move_dataset(self, key: str, index: int) -> None:
        """Ask for `key` to be at `index` among the datasets."""
        for i in range(self.topLevelItemCount()):
            top = self.topLevelItem(i)
            if top.data(0, _ROLE)[0] != "datasets":
                continue
            rows = [top.child(j) for j in range(top.childCount())]
            keys = [row.data(0, _ROLE)[1] for row in rows]
            if key not in keys or not 0 <= index < len(keys):
                return
            names = [row.data(0, _NAME) for row in rows]
            old = keys.index(key)
            names.insert(index, names.pop(old))
            if old != index:
                self.order_requested.emit([n for n in names if n])
