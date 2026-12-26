"""A read-only table over plain rows, with a filter and optional check boxes. Item
widgets would be too slow: a CT file has tens of thousands of rows.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView

_ROOT = QModelIndex()
MAX_COLUMN = 340


class RowsModel(QAbstractTableModel):
    checks_changed = Signal()

    def __init__(self, headers: Sequence[str], parent=None, *, checkable=False):
        super().__init__(parent)
        self.headers = list(headers)
        self.checkable = checkable
        self.rows: list[Sequence[str]] = []
        self.hay: list[str] = []
        self.checked: set[int] = set()
        self.disabled: set[int] = set()

    def set_rows(self, rows, headers=None, *, checked=(), disabled=()) -> None:
        self.beginResetModel()
        if headers is not None:
            self.headers = list(headers)
        self.rows = list(rows)
        self.hay = ["\n".join(row).lower() for row in self.rows]
        self.checked, self.disabled = set(checked), set(disabled)
        self.endResetModel()

    def rowCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.DisplayRole
        ):
            return self.headers[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row, column = index.row(), index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return " ".join(self.rows[row][column].split())
        if role == Qt.ItemDataRole.ToolTipRole:
            return self.rows[row][column] or None
        if role == Qt.ItemDataRole.CheckStateRole and self.checkable and not column:
            on = row in self.checked
            return Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        return None

    def flags(self, index):
        if index.row() in self.disabled:
            return Qt.ItemFlag.NoItemFlags
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.checkable and not index.column():
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole) -> bool:
        if role != Qt.ItemDataRole.CheckStateRole or index.row() in self.disabled:
            return False
        self.check([index.row()], Qt.CheckState(value) == Qt.CheckState.Checked)
        return True

    def check(self, rows, on: bool) -> None:
        rows = set(rows) - self.disabled
        if on:
            self.checked |= rows
        else:
            self.checked -= rows
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, 0))
        self.checks_changed.emit()


class RowsFilter(QSortFilterProxyModel):
    """Rows holding the text in any cell and passing `accepts(row)`. With `ranked`,
    a row whose column 0 or 2 is the text comes first, then one starting with it."""

    def __init__(self, model: RowsModel, parent=None, *, ranked=False):
        super().__init__(parent)
        self.needle = ""
        self.accepts: Callable[[int], bool] | None = None
        self.ranked = ranked
        self.setSourceModel(model)

    def set_text(self, text: str) -> None:
        self.needle = text.strip().lower()
        self.refilter()

    def refilter(self) -> None:
        self.beginFilterChange()
        self.endFilterChange()
        if self.ranked:
            self.sort(-1)
            if self.needle:
                self.sort(0)

    def filterAcceptsRow(self, row, parent) -> bool:
        if self.needle and self.needle not in self.sourceModel().hay[row]:
            return False
        return self.accepts is None or self.accepts(row)

    def lessThan(self, left, right) -> bool:
        return self._rank(left.row()) < self._rank(right.row())

    def _rank(self, row: int) -> tuple[int, int]:
        cells = self.sourceModel().rows[row]
        first = cells[0].lower()
        if self.needle in (first, cells[2].lower()):
            return 0, row
        return (1 if first.startswith(self.needle) else 2), row

    def shown(self) -> list[int]:
        """Source rows that pass, in view order."""
        return [
            self.mapToSource(self.index(i, 0)).row() for i in range(self.rowCount())
        ]


def table(model, name: str) -> QTableView:
    view = QTableView()
    view.setModel(model)
    view.setAccessibleName(name)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.setTabKeyNavigation(False)  # Tab leaves a long table
    view.setWordWrap(False)
    view.verticalHeader().hide()
    view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    view.horizontalHeader().setStretchLastSection(True)
    view.horizontalHeader().setResizeContentsPrecision(100)
    return view


def fit(view: QTableView) -> None:
    """Column widths from the first rows, none so wide that it hides the next."""
    header = view.horizontalHeader()
    header.setStretchLastSection(False)  # else it keeps a width from before
    view.resizeColumnsToContents()
    for column in range(view.model().columnCount()):
        if view.columnWidth(column) > MAX_COLUMN:
            view.setColumnWidth(column, MAX_COLUMN)
    model = getattr(view.model(), "sourceModel", view.model)()
    if view.model().columnCount() and model.checkable:  # room for the box
        view.setColumnWidth(0, view.columnWidth(0) + 24)
    header.setStretchLastSection(True)
