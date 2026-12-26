"""Editors for the values that are more than one line of text: where conditions,
page references and text maps. Like widgets.py, they emit only on user input.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any, get_args

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from defineyaml.models.whereclause import Comparator
from defineyaml_editor.where_values import clause_preview, comparator_note

from .document import MISSING, same
from .schema import FieldSpec
from .values import describe_where, parse_ref, ref_text
from .widgets import (
    EDITORS,
    ComboBox,
    FieldEditor,
    LineEdit,
    MultilineEditor,
    RefEditor,
    TextEdit,
    caution_label,
    completer,
    error_label,
)

COMPARATORS = get_args(Comparator)


def _button(text: str, tip: str, slot: Callable[[], None], bar: QHBoxLayout):
    button = QPushButton(text)
    button.setToolTip(tip)
    button.clicked.connect(lambda _=False: slot())
    bar.addWidget(button)
    return button


def _table(headers: list[str], name: str) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setAccessibleName(name)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.verticalHeader().setVisible(False)
    return table


def _fit_rows(table: QTableWidget, least: int = 2, most: int = 6) -> None:
    rows = max(least, min(table.rowCount(), most))
    table.setFixedHeight(
        table.horizontalHeader().sizeHint().height()
        + rows * table.verticalHeader().defaultSectionSize()
        + 2 * table.frameWidth()
        + 2
    )


class CodeEditor(MultilineEditor):
    """Program code: monospace, roomy, Tab moves on."""

    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.edit.setFont(font)
        self.edit.setLineWrapMode(TextEdit.LineWrapMode.NoWrap)
        self.edit.set_lines(10, 24)
        self.edit.setPlaceholderText("Program code")


# -- conditions -----------------------------------------------------------------


class _ConditionDelegate(QStyledItemDelegate):
    def __init__(self, owner: ConditionsTable):
        super().__init__(owner)
        self.owner = owner

    def createEditor(self, parent, option, index):
        if index.column() == 1:
            combo = QComboBox(parent)
            combo.addItems(["", *COMPARATORS])
            combo.setAccessibleName("Comparator")
            combo.activated.connect(lambda _: self.commitData.emit(combo))
            return combo
        edit = LineEdit(parent)
        edit.setAccessibleName("Variable")
        edit.setCompleter(completer(self.owner.variable_names(), edit))
        return edit

    def setEditorData(self, editor, index) -> None:
        text = index.data(Qt.ItemDataRole.EditRole) or ""
        if isinstance(editor, QComboBox):
            editor.setCurrentText(text)
        else:
            editor.setText(text)

    def setModelData(self, editor, model, index) -> None:
        text = editor.currentText() if isinstance(editor, QComboBox) else editor.text()
        model.setData(index, text, Qt.ItemDataRole.EditRole)


class ConditionsTable(QWidget):
    """The range checks of a where clause: variable, comparator, values. All of them
    must hold (AND)."""

    edited = Signal(object)  # list of rows

    def __init__(self, parent: QWidget | None = None, *, rows: tuple = (2, 6)):
        super().__init__(parent)
        self.height_in_rows = rows  # least, most
        self.rows: list = []
        self.variable_names: Callable[[], list[str]] = list
        # variable -> ([(code, decode)], note, data type)
        self.suggest: Callable[[str], tuple[list, str, str]] = lambda _: ([], "", "")
        self._filling = False
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        box.addLayout(bar)
        self.add = _button("Add", "Add a condition; all must hold", self.add_row, bar)
        self.remove = _button("Remove", "Remove the condition", self.remove_row, bar)
        self.up = _button("Up", "Move the condition up", lambda: self.move(-1), bar)
        self.down = _button(
            "Down", "Move the condition down", lambda: self.move(1), bar
        )
        bar.addStretch()
        self.table = _table(["Variable", "Comparator", "Values"], "Conditions")
        self.table.setColumnWidth(0, 150)
        self.table.setColumnWidth(1, 90)
        self.table.setItemDelegate(_ConditionDelegate(self))
        self.table.itemChanged.connect(self._cell_changed)
        self.table.currentCellChanged.connect(lambda *_: self._show_values())
        box.addWidget(self.table)
        self.readback = QLabel()
        self.readback.setWordWrap(True)
        self.readback.setTextFormat(Qt.TextFormat.PlainText)
        self.readback.setAccessibleName("The clause in words")
        box.addWidget(self.readback)

        self.panel = QWidget()
        inner = QVBoxLayout(self.panel)
        inner.setContentsMargins(0, 0, 0, 0)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setProperty("quiet", True)
        inner.addWidget(self.note)
        self.values = QListWidget()
        self.values.setAccessibleName("Values of the condition")
        self.values.setFixedHeight(88)
        self.values.itemChanged.connect(self._value_changed)
        inner.addWidget(self.values)
        self.off_list = caution_label()
        inner.addWidget(self.off_list)
        row = QHBoxLayout()
        inner.addLayout(row)
        self.value = ComboBox()
        self.value.setEditable(True)
        self.value.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.value.setAccessibleName("New value")
        self.value.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.value.setMinimumContentsLength(8)
        self.value.lineEdit().returnPressed.connect(self.add_value)
        row.addWidget(self.value, 1)
        self.add_button = _button(
            "Add value", "Add it to the list", self.add_value, row
        )
        _button("Remove", "Remove the selected value", self.remove_value, row)
        box.addWidget(self.panel)
        self._fill()

    # -- state -------------------------------------------------------------------
    def show_rows(self, rows: list, *, force: bool = False) -> None:
        if force or not same(rows, self.rows):
            self.rows = copy.deepcopy(rows)
            self._fill()

    def current_row(self) -> int:
        return self.table.currentRow()

    def _fill(self) -> None:
        row = self.current_row()
        self._filling = True
        self.table.setRowCount(len(self.rows))
        for i, item in enumerate(self.rows):
            item = item if isinstance(item, dict) else {}
            values = item.get("values")
            texts = [
                ref_text(item.get("variable")),
                str(item.get("comparator", "")),
                "; ".join(map(str, values)) if isinstance(values, list) else "",
            ]
            for column, text in enumerate(texts):
                cell = QTableWidgetItem(text)
                if column == 2:
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    cell.setToolTip("Edit the values below the table")
                self.table.setItem(i, column, cell)
        self._filling = False
        _fit_rows(self.table, *self.height_in_rows)
        if self.rows:
            self.table.setCurrentCell(min(max(row, 0), len(self.rows) - 1), 0)
        for button in (self.remove, self.up, self.down):
            button.setEnabled(bool(self.rows))
        self._show_values()

    def _show_values(self) -> None:
        if self._filling:
            return
        row = self.current_row()
        shown = 0 <= row < len(self.rows) and isinstance(self.rows[row], dict)
        self.panel.setVisible(shown)
        if not shown:
            return
        item = self.rows[row]
        values = item.get("values")
        self._filling = True
        self.values.clear()
        for value in values if isinstance(values, list) else []:
            entry = QListWidgetItem(str(value))
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsEditable)
            self.values.addItem(entry)
        self._filling = False
        self.show_notes()

    def show_notes(self) -> None:
        """The clause in words, and the current row's suggestions and notes."""
        self.readback.setText(
            clause_preview(
                [
                    {**r, "variable": ref_text(r.get("variable"))}
                    for r in self.rows
                    if isinstance(r, dict)
                ],
                lambda v: {str(c): d for c, d in self.suggest(v)[0]},
            )
        )
        row = self.current_row()
        if not (0 <= row < len(self.rows) and isinstance(self.rows[row], dict)):
            return
        item = self.rows[row]
        values = item.get("values")
        terms, note, type_ = self.suggest(ref_text(item.get("variable")))
        self._filling = True
        typed = self.value.currentText()
        self.value.clear()
        for code, decode in terms:
            self.value.addItem(f"{code}  ({decode})" if decode else str(code), code)
        self.value.setCurrentIndex(-1)
        self.value.setEditText(typed)
        if not terms and not note:
            note = "No codelist to suggest values from."
        codes = {str(code) for code, _ in terms}
        off = (
            [str(v) for v in values if str(v) not in codes]
            if terms and isinstance(values, list)
            else []
        )
        self.note.setText(note or f"{len(terms)} value(s) suggested by the codelist.")
        cautions = [comparator_note(item.get("comparator"), type_, terms)]
        if off:
            cautions.append(
                f"Not in the codelist: {', '.join(off)} (codes are case-sensitive)."
            )
        self.off_list.setText("\n".join(filter(None, cautions)))
        self.off_list.setVisible(any(cautions))
        self._filling = False

    def _emit(self) -> None:
        self.edited.emit(copy.deepcopy(self.rows))

    # -- edits --------------------------------------------------------------------
    def _cell_changed(self, cell: QTableWidgetItem) -> None:
        if self._filling:
            return
        row, column = cell.row(), cell.column()
        if column > 1 or not isinstance(self.rows[row], dict):
            return
        key = ("variable", "comparator")[column]
        value = parse_ref(cell.text()) if column == 0 else cell.text() or None
        if same(value, self.rows[row].get(key)):
            return
        if value is None:
            self.rows[row].pop(key, None)
        else:
            self.rows[row][key] = value
        self._emit()
        self._show_values()

    def add_row(self) -> None:
        row = self.current_row() + 1 if self.current_row() >= 0 else len(self.rows)
        self.rows.insert(row, {"comparator": "EQ"})
        self._fill()
        self.table.setCurrentCell(row, 0)
        self._emit()

    def remove_row(self) -> None:
        row = self.current_row()
        if 0 <= row < len(self.rows):
            del self.rows[row]
            self._fill()
            self._emit()

    def move(self, step: int) -> None:
        row = self.current_row()
        if not (0 <= row < len(self.rows) and 0 <= row + step < len(self.rows)):
            return
        self.rows[row], self.rows[row + step] = self.rows[row + step], self.rows[row]
        self._fill()
        self.table.setCurrentCell(row + step, 0)
        self._emit()

    def _set_values(self, values: list) -> None:
        row = self.current_row()
        if not (0 <= row < len(self.rows) and isinstance(self.rows[row], dict)):
            return
        if values:
            self.rows[row]["values"] = values
        else:
            self.rows[row].pop("values", None)
        self._fill()
        self._emit()

    def _current_values(self) -> list:
        row = self.current_row()
        if not (0 <= row < len(self.rows) and isinstance(self.rows[row], dict)):
            return []
        values = self.rows[row].get("values")
        return list(values) if isinstance(values, list) else []

    def add_value(self) -> None:
        text = self.value.currentText()
        index = self.value.findText(text)
        if index >= 0 and self.value.itemData(index) is not None:
            text = str(self.value.itemData(index))  # a suggestion: its code
        if not text or self.current_row() < 0:
            return
        self.value.clearEditText()
        self._set_values([*self._current_values(), text])

    def remove_value(self) -> None:
        index = self.values.currentRow()
        values = self._current_values()
        if 0 <= index < len(values):
            del values[index]
            self._set_values(values)

    def _value_changed(self, item: QListWidgetItem) -> None:
        if self._filling:
            return
        values = self._current_values()
        values[self.values.row(item)] = item.text()
        self._set_values(values)


def conditions_accept(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(row, dict)
        and set(row) <= {"variable", "comparator", "values"}
        and isinstance(row.get("values", []), list)
        and not any(isinstance(v, (dict, list)) for v in row.get("values", []))
        and not isinstance(row.get("comparator", ""), (dict, list))
        for row in value
    )


class ConditionsEditor(QWidget):
    """The conditions of a where clause object, as its main list."""

    def __init__(self, context, parent: QWidget | None = None):
        super().__init__(parent)
        self.context = context
        self.path: tuple = ()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.table = ConditionsTable(rows=(4, 14))
        self.table.edited.connect(lambda rows: self.context.edit_list(self.path, rows))
        bind_conditions(self.table, context, lambda: "")
        box.addWidget(self.table)
        box.addStretch()

    def set_path(self, path: tuple) -> None:
        self.path = path

    def refresh(self) -> None:
        value = self.context.document.get(self.path)
        self.table.show_rows(value if isinstance(value, list) else [])

    def focus_path(self, rest: tuple) -> None:
        if rest and isinstance(rest[0], int) and rest[0] < len(self.table.rows):
            column = {"comparator": 1, "values": 2}.get(rest[1] if rest[1:] else "", 0)
            self.table.table.setCurrentCell(rest[0], column)
        self.table.table.setFocus(Qt.FocusReason.OtherFocusReason)


def _is_ref(value: Any) -> bool:
    return isinstance(value, str) or (isinstance(value, dict) and set(value) == {"oid"})


def _branch_accepts(value: Any) -> bool:
    return _is_ref(value) or conditions_accept(value)


def bind_conditions(table: ConditionsTable, context, dataset: Callable[[], str]):
    """Completion and value suggestions of `table`, from the tree."""

    def names() -> list[str]:
        own = context.refs.names("variables", dataset=dataset())
        return [*own, *context.refs.names("items")]

    table.variable_names = names
    table.suggest = lambda variable: context.value_suggestions(variable, dataset())


# -- where ----------------------------------------------------------------------

_NONE, _REF, _INLINE, _ANY = range(4)


class WhereEditor(FieldEditor):
    """`where:` - nothing, a named where clause, inline conditions or alternatives.
    As a branch of `any:` there is no "nothing" and no nesting."""

    def __init__(
        self, spec: FieldSpec, parent: QWidget | None = None, *, branch: bool = False
    ):
        super().__init__(spec, parent)
        self.branch = branch
        self.dataset: Callable[[], str] = lambda: ""
        self.context = None
        column = QVBoxLayout()
        self.box.addLayout(column)
        self.mode = ComboBox()
        self.mode.setAccessibleName(f"{spec.label}: form")
        modes = [("None", _NONE), ("Named where clause", _REF), ("Conditions", _INLINE)]
        if "any" in spec.choices:
            modes.append(("Any of (OR)", _ANY))
        if spec.name == "any":
            modes = [("None", _NONE), ("Any of (OR)", _ANY)]
        if branch:
            modes = modes[1:3]
        for text, data in modes:
            self.mode.addItem(text, data)
        self.mode.activated.connect(lambda _: self._choose(self.mode.currentData()))
        column.addWidget(self.mode)
        self.focus_on(self.mode)
        self.pages = QStackedWidget()
        column.addWidget(self.pages)

        ref_spec = FieldSpec(spec.name, spec.label, "ref", target="whereclauses")
        self.ref = RefEditor(ref_spec)
        self.ref.edited.connect(self._emit)
        self.ref.go_to.connect(self.go_to)
        self.conditions = ConditionsTable()
        self.conditions.edited.connect(self._emit)
        self.pages.addWidget(QWidget())
        self.pages.addWidget(self.ref)
        self.pages.addWidget(self.conditions)
        self.sub: WhereEditor | None = None
        if not branch and any(data == _ANY for _, data in modes):
            self._build_any(spec)
        self._set_mode(modes[0][1])

    def _build_any(self, spec: FieldSpec) -> None:
        holder = QWidget()
        inner = QVBoxLayout(holder)
        inner.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        inner.addLayout(bar)
        self.add_branch = _button(
            "Add alternative (OR)", "Another way to match (OR)", self._add_branch, bar
        )
        self.drop_branch = _button(
            "Remove", "Remove the selected one", self._drop_branch, bar
        )
        bar.addStretch()
        self.branches = QListWidget()
        self.branches.setAccessibleName("Alternatives (OR)")
        self.branches.setFixedHeight(72)
        self.branches.currentRowChanged.connect(lambda _: self._show_branch())
        inner.addWidget(self.branches)
        self.sub = WhereEditor(
            FieldSpec(spec.name, "Alternative", "where"), branch=True
        )
        self.sub.edited.connect(self._branch_edited)
        self.sub.go_to.connect(self.go_to)
        inner.addWidget(self.sub)
        self.pages.addWidget(holder)
        self._alternatives: list = []

    # -- binding --------------------------------------------------------------------
    def bind(self, context, path: tuple) -> None:
        moved = getattr(self, "path", None) != path
        self.path, self.context = path, context
        if moved:
            self._set_mode(self.mode.itemData(0))
            self.conditions.show_rows([], force=True)
        dataset = lambda: context.dataset_of(path)
        self.dataset = dataset
        bind_conditions(self.conditions, context, dataset)
        if self.sub:
            self.sub.bind(context, (*path, "any"))

    def set_names(self, names: list[str]) -> None:
        self.ref.set_names(names)
        if self.sub:
            self.sub.set_names(names)

    def accepts(self, value: Any) -> bool:
        if value is MISSING or value is None:
            return True
        if self.spec.name == "any":
            return isinstance(value, list) and all(map(_branch_accepts, value))
        if _branch_accepts(value):
            return True
        return (
            not self.branch
            and isinstance(value, dict)
            and set(value) == {"any"}
            and isinstance(value["any"], list)
            and all(map(_branch_accepts, value["any"]))
        )

    def _mode_of(self, value: Any) -> int | None:
        if value is MISSING or value is None:
            return None
        if self.branch and value == []:
            return None  # an alternative not filled in yet, in either form
        if self.spec.name == "any" or (isinstance(value, dict) and "any" in value):
            return _ANY
        return _INLINE if isinstance(value, list) else _REF

    def _set_mode(self, mode: int) -> None:
        self.mode.setCurrentIndex(self.mode.findData(mode))
        self.pages.setCurrentIndex(mode)
        ignored, fits = QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        for i in range(self.pages.count()):
            self.pages.widget(i).setSizePolicy(fits, fits if i == mode else ignored)
        self.pages.adjustSize()
        self.pages.setVisible(mode != _NONE)

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        mode = self._mode_of(value)
        if mode is None:
            # an emptied form stays open; the key is what goes
            mode = self.mode.currentData()
        else:
            self._set_mode(mode)
        empty = value is MISSING or value is None or value == []
        self.ref.show_value(value if mode == _REF and not empty else MISSING)
        self.conditions.show_rows(value if mode == _INLINE and not empty else [])
        if self.sub:
            if mode == _ANY and not empty:
                alternatives = value if isinstance(value, list) else value["any"]
            else:
                alternatives = []
            self._show_alternatives(alternatives)

    # -- edits --------------------------------------------------------------------------
    def _emit(self, value: Any) -> None:
        self.value = value
        self.edited.emit(value)

    def _choose(self, mode: int) -> None:
        old = self.value
        self._set_mode(mode)
        new: Any = None
        has = old is not MISSING and old is not None
        if mode == _ANY:
            alternatives = [copy.deepcopy(old)] if has else []
            new = self._wrap(alternatives)
        elif mode in (_REF, _INLINE) and isinstance(old, dict) and "any" in old:
            first = old["any"][0] if old["any"] else None
            if (mode == _REF) == _is_ref(first) and first is not None:
                new = copy.deepcopy(first)
        self._emit(new)
        self.show_value(MISSING if new is None else new)

    def _wrap(self, alternatives: list) -> Any:
        if not alternatives:
            return None
        return alternatives if self.spec.name == "any" else {"any": alternatives}

    def _show_alternatives(self, alternatives: list) -> None:
        row = self.branches.currentRow()
        self._alternatives = copy.deepcopy(alternatives)
        self.branches.blockSignals(True)
        self.branches.clear()
        for i, branch in enumerate(alternatives):
            self.branches.addItem(f"{i + 1}.  {describe_where(branch)}")
        if alternatives:
            self.branches.setCurrentRow(min(max(row, 0), len(alternatives) - 1))
        self.branches.blockSignals(False)
        self.drop_branch.setEnabled(bool(alternatives))
        self._show_branch()

    def _show_branch(self) -> None:
        row = self.branches.currentRow()
        shown = 0 <= row < len(self._alternatives)
        self.sub.setVisible(shown)
        if shown:
            self.sub.show_value(self._alternatives[row])

    def _add_branch(self) -> None:
        alternatives = [*self._alternatives, []]
        self._emit(self._wrap(alternatives))
        self._show_alternatives(alternatives)
        self.branches.setCurrentRow(len(alternatives) - 1)

    def _drop_branch(self) -> None:
        row = self.branches.currentRow()
        if 0 <= row < len(self._alternatives):
            alternatives = copy.deepcopy(self._alternatives)
            del alternatives[row]
            self._emit(self._wrap(alternatives))
            self._show_alternatives(alternatives)

    def _branch_edited(self, value: Any) -> None:
        row = self.branches.currentRow()
        if 0 <= row < len(self._alternatives):
            self._alternatives[row] = [] if value is None else value
            self.branches.item(row).setText(
                f"{row + 1}.  {describe_where(self._alternatives[row])}"
            )
            self._emit(self._wrap(copy.deepcopy(self._alternatives)))


# -- pages -----------------------------------------------------------------------

_NO_PAGES, _NUMBERS, _NAMES, _RANGE = range(4)


class PagesEditor(FieldEditor):
    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        self._shown: Any = None
        self.mode = ComboBox()
        self.mode.addItems(
            ["None", "Page numbers", "Named destinations", "First to last"]
        )
        self.mode.setAccessibleName(f"{spec.label}: form")
        self.mode.activated.connect(lambda _: self._choose(self.mode.currentIndex()))
        self.box.addWidget(self.mode)
        self.list = LineEdit()
        self.list.setAccessibleName(spec.label)
        self.list.textEdited.connect(lambda _: self._typed())
        self.first, self.last = LineEdit(), LineEdit()
        self.first.setAccessibleName("First page")
        self.last.setAccessibleName("Last page")
        self.first.setPlaceholderText("first")
        self.last.setPlaceholderText("last")
        for edit in (self.first, self.last):
            edit.textEdited.connect(lambda _: self._typed())
        self.box.addWidget(self.list, 1)
        self.box.addWidget(self.first)
        self.box.addWidget(self.last)
        self.box.addStretch()
        self.focus_on(self.mode)
        self._set_mode(_NO_PAGES)

    def bind(self, context, path: tuple) -> None:
        if getattr(self, "path", None) != path:
            self.path = path
            self._set_mode(_NO_PAGES)
            self._shown = None

    def accepts(self, value: Any) -> bool:
        if value is MISSING or value is None:
            return True
        if isinstance(value, list):
            return all(
                isinstance(v, int)
                or (isinstance(v, str) and v == v.strip() and v and "," not in v)
                for v in value
            )
        return isinstance(value, dict) and set(value) <= {"first", "last"}

    def _set_mode(self, mode: int) -> None:
        self.mode.setCurrentIndex(mode)
        self.list.setVisible(mode in (_NUMBERS, _NAMES))
        self.first.setVisible(mode == _RANGE)
        self.last.setVisible(mode == _RANGE)
        self.list.setPlaceholderText(
            "4, 5, 12" if mode == _NUMBERS else "section2.1, appendix.a"
        )

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        empty = value is MISSING or value is None
        if not empty and same(value, self._shown):
            return
        self._shown = None if empty else copy.deepcopy(value)
        if isinstance(value, dict):
            self._set_mode(_RANGE)
            self.first.setText(str(value.get("first", "")))
            self.last.setText(str(value.get("last", "")))
            return
        if isinstance(value, list):
            numbers = all(isinstance(v, int) for v in value)
            if not (self.mode.currentIndex() == _NAMES and not numbers):
                self._set_mode(_NUMBERS if numbers else _NAMES)
        self.list.setText("" if empty else ", ".join(map(str, value)))
        self.first.clear()
        self.last.clear()

    def _choose(self, mode: int) -> None:
        self._set_mode(mode)
        self.list.clear()
        self.first.clear()
        self.last.clear()
        self._send(None)

    def _typed(self) -> None:
        mode = self.mode.currentIndex()
        if mode == _RANGE:
            value = {
                key: _number(edit.text())
                for key, edit in (("first", self.first), ("last", self.last))
                if edit.text().strip()
            }
        else:
            parts = [p.strip() for p in self.list.text().split(",")]
            if mode == _NUMBERS:
                value = [_number(p) for part in parts for p in part.split()]
            else:
                value = [p for p in parts if p]
        self._send(value or None)

    def _send(self, value: Any) -> None:
        self._shown = copy.deepcopy(value)
        self.value = value
        self.edited.emit(value)


def _number(text: str) -> Any:
    """What was typed as a page: a number, or the text for validation to reject."""
    try:
        return int(text.strip())
    except ValueError:
        return text.strip()


# -- maps ------------------------------------------------------------------------------


class _KeyDelegate(QStyledItemDelegate):
    """The keys the map may have, as a drop-down."""

    def __init__(self, keys: tuple[str, ...], parent: QWidget):
        super().__init__(parent)
        self.keys = keys

    def createEditor(self, parent, option, index):
        combo = QComboBox(parent)
        combo.addItems(self.keys)
        combo.activated.connect(lambda _: self.commitData.emit(combo))
        return combo

    def setEditorData(self, editor, index) -> None:
        editor.setCurrentText(index.data(Qt.ItemDataRole.EditRole) or "")

    def setModelData(self, editor, model, index) -> None:
        model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)


class MapEditor(FieldEditor):
    """A dict of texts (key, text), or of dicts of texts (field, language, text)."""

    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        self.deep = spec.kind == "map2"
        column = QVBoxLayout()
        self.box.addLayout(column)
        bar = QHBoxLayout()
        column.addLayout(bar)
        self.add = _button("Add entry", "Add a row", self.add_row, bar)
        self.drop = _button(
            "Remove entry", "Remove the selected row", self.remove_row, bar
        )
        bar.addStretch()
        headers = ["Field", "Language", "Text"] if self.deep else ["Key", "Text"]
        self.table = _table(headers, spec.label)
        if spec.choices:
            self.table.setItemDelegateForColumn(
                0, _KeyDelegate(spec.choices, self.table)
            )
        self.table.itemChanged.connect(lambda _: self._changed())
        column.addWidget(self.table)
        self.problem = error_label()
        column.addWidget(self.problem)
        self.focus_on(self.add)
        self._filling = False
        self._fit()

    def _fit(self) -> None:
        """No rows, no table: most objects have nothing here."""
        _fit_rows(self.table, 1)
        some = self.table.rowCount() > 0
        self.table.setVisible(some)
        self.drop.setVisible(some)

    def accepts(self, value: Any) -> bool:
        if value is MISSING or value is None:
            return True
        if not isinstance(value, dict):
            return False
        if not self.deep:
            return all(isinstance(v, str) for v in value.values())
        return all(
            isinstance(v, dict) and all(isinstance(t, str) for t in v.values())
            for v in value.values()
        )

    def bind(self, context, path: tuple) -> None:
        if getattr(self, "path", None) != path:
            self.path = path
            self._fill([])

    def _rows(self) -> list[list[str]]:
        return [
            [
                item.text() if (item := self.table.item(r, c)) else ""
                for c in range(self.table.columnCount())
            ]
            for r in range(self.table.rowCount())
        ]

    def _assemble(self) -> tuple[dict, str]:
        """The dict the complete rows stand for, and what is wrong with them."""
        out: dict = {}
        for row in self._rows():
            *keys, text = row
            if not all(k.strip() for k in keys):
                continue
            node = out
            for key in keys[:-1]:
                node = node.setdefault(key.strip(), {})
            if keys[-1].strip() in node:
                return out, f"{' / '.join(keys)} appears twice; not applied"
            node[keys[-1].strip()] = text
        return out, ""

    def _fill(self, rows: list[list[str]]) -> None:
        self._filling = True
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(text))
        self._filling = False
        self.problem.hide()
        self._fit()

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        data = {} if value is MISSING or value is None else value
        if same(self._assemble()[0], data):
            return
        if self.deep:
            rows = [[f, la, t] for f, texts in data.items() for la, t in texts.items()]
        else:
            rows = [[k, t] for k, t in data.items()]
        self._fill(rows)

    def _changed(self) -> None:
        if self._filling:
            return
        value, problem = self._assemble()
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        if not problem:
            self.value = value or None
            self.edited.emit(self.value)

    def add_row(self) -> None:
        row = self.table.rowCount()
        self._filling = True
        self.table.insertRow(row)
        for c in range(self.table.columnCount()):
            first = self.spec.choices[0] if self.spec.choices and c == 0 else ""
            self.table.setItem(row, c, QTableWidgetItem(first))
        self._filling = False
        self._fit()
        self.table.setCurrentCell(row, 1 if self.spec.choices else 0)

    def remove_row(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            row = self.table.rowCount() - 1
        if row >= 0:
            self.table.removeRow(row)
            self._fit()
            self._changed()


EDITORS.update(
    code=CodeEditor,
    where=WhereEditor,
    pages=PagesEditor,
    map=MapEditor,
    map2=MapEditor,
)
