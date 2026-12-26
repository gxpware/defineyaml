"""The table model and cell editors of a list of models (see tables.ListEditor)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QStyledItemDelegate

from .document import MISSING, FieldPath
from .schema import FieldSpec, describe
from .values import display, parse, text_editable
from .widgets import LineEdit, completer

_ROOT = QModelIndex()


class ListModel(QAbstractTableModel):
    def __init__(self, context, model: type[BaseModel], parent=None):
        super().__init__(parent)
        self.context = context
        self.specs = describe(model)
        self.path: FieldPath = ()
        self._rows = 0

    def items(self) -> list:
        value = self.context.document.get(self.path)
        return value if isinstance(value, list) else []

    def rowCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else self._rows

    def columnCount(self, parent=_ROOT) -> int:
        return 0 if parent.isValid() else len(self.specs)

    def refresh(self) -> None:
        count = len(self.items())
        if count != self._rows:
            self.beginResetModel()
            self._rows = count
            self.endResetModel()
        elif count:
            self.dataChanged.emit(
                self.index(0, 0), self.index(count - 1, len(self.specs) - 1)
            )

    def cell(self, index: QModelIndex) -> tuple[FieldSpec, Any, FieldPath]:
        spec = self.specs[index.column()]
        row = self.items()[index.row()]
        value = row.get(spec.name, MISSING) if isinstance(row, dict) else MISSING
        return spec, value, (*self.path, index.row(), spec.name)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            spec = self.specs[section]
            if role == Qt.ItemDataRole.DisplayRole:
                return spec.label
            if role == Qt.ItemDataRole.ToolTipRole:
                return spec.help or None
        elif role == Qt.ItemDataRole.DisplayRole:
            return str(section + 1)
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.items()):
            return None
        spec, value, path = self.cell(index)
        if role == Qt.ItemDataRole.CheckStateRole and spec.kind == "bool":
            effective = spec.default if value is MISSING else value
            return (
                Qt.CheckState.Checked if effective is True else Qt.CheckState.Unchecked
            )
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            if spec.kind == "bool":
                return (
                    None if value is MISSING or isinstance(value, bool) else str(value)
                )
            text = display(spec, value)
            if role == Qt.ItemDataRole.DisplayRole:
                return " ".join(text.split("\n"))
            return text
        if role not in (Qt.ItemDataRole.BackgroundRole, Qt.ItemDataRole.ToolTipRole):
            return None
        error = self.context.error_text(path, exact=False)
        caution = "" if error else self.context.caution_text(path)
        if role == Qt.ItemDataRole.BackgroundRole:
            if error:
                return QColor(220, 50, 47, 80)
            return QColor(230, 160, 0, 70) if caution else None
        return error or caution or display(spec, value) or None

    def flags(self, index):
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if not index.isValid() or index.row() >= len(self.items()):
            return flags
        spec, value, _ = self.cell(index)
        if not isinstance(self.items()[index.row()], dict):
            return flags
        if spec.kind == "bool":
            return flags | Qt.ItemFlag.ItemIsUserCheckable
        if text_editable(spec, value) and not self.context.locked(
            (*self.path, index.row(), spec.name)
        ):
            return flags | Qt.ItemFlag.ItemIsEditable
        return flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole) -> bool:
        spec, _, path = self.cell(index)
        if role == Qt.ItemDataRole.CheckStateRole and spec.kind == "bool":
            checked = Qt.CheckState(value) == Qt.CheckState.Checked
            self.context.edit(path, checked, spec, merge=False)
            return True
        if role == Qt.ItemDataRole.EditRole and isinstance(value, str):
            if self.context.edit(path, parse(spec, value), spec, merge=False):
                self.context.commit(path)
            return True
        return False


class CellDelegate(QStyledItemDelegate):
    def __init__(self, view):  # tables.ListEditor
        super().__init__(view)
        self.view = view

    def createEditor(self, parent, option, index):
        spec, _value, path = self.view.model.cell(index)
        if spec.kind == "enum" or (spec.kind == "text" and spec.choices):
            combo = QComboBox(parent)
            combo.setEditable(spec.kind != "enum")
            combo.addItems(["", *spec.choices])
            combo.setAccessibleName(spec.label)
            return combo
        edit = LineEdit(parent)
        edit.setAccessibleName(spec.label)
        names = self.view.context.suggestions(path, spec)
        if names:
            edit.setCompleter(completer(names, edit))
        return edit

    def setEditorData(self, editor, index) -> None:
        if editor.property("initial") is not None:
            return  # a refresh must not overwrite what is being typed
        text = index.data(Qt.ItemDataRole.EditRole) or ""
        if isinstance(editor, QComboBox):
            if editor.findText(text) < 0 and not editor.isEditable():
                editor.addItem(text)
            editor.setCurrentText(text)
        else:
            editor.setText(text)
        editor.setProperty("initial", text)

    def setModelData(self, editor, model, index) -> None:
        text = editor.currentText() if isinstance(editor, QComboBox) else editor.text()
        if text != editor.property("initial"):
            model.setData(index, text, Qt.ItemDataRole.EditRole)
