"""A list of models (variables, terms, results, ...) as a table with in-cell editing,
row operations, spreadsheet paste and a details form for the selected row.
"""

from __future__ import annotations

import copy
import csv
import io

from pydantic import BaseModel
from PySide6.QtCore import (
    QItemSelectionModel,
    QModelIndex,
    QSettings,
    Qt,
)
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from defineyaml.models import AnalysisResult, Term, ValueListEntry, Variable
from defineyaml.models.method import Expression

from .document import MISSING, FieldPath
from .forms import Form, Section
from .listmodel import CellDelegate, ListModel
from .values import display, parse, text_editable

_WIDE_COLUMNS = {
    "label": 220,
    "decode": 220,
    "description": 260,
    "origin": 190,
    "where": 160,
    "title": 220,
    "href": 220,
    "code": 360,
    "name": 110,
    "type": 80,
    "length": 70,
    "mandatory": 80,
    "codelist": 100,
    "values": 280,
    "variable": 200,
    "item": 260,
    "datasets": 260,
    "documentation": 220,
    "programming_code": 220,
}


# table / details widths where the details hold a table of their own
_SPLIT = {ValueListEntry: [560, 560], AnalysisResult: [560, 560]}


def _standard_entry(source: dict) -> str:
    name = source["name"]
    if source["template"]:
        name += "  (templated: matched by the digit pattern)"
    rows = [
        ("Standard", f"{source['standard']} / {source['unit']}"),
        ("Variable", name),
        ("Label", source["label"]),
        ("Type", source["type"]),
        ("Core", "Required / Expected" if source["mandatory"] else "Permissible"),
        ("Role", source["role"] or "- (not in this standard)"),
        ("Codelist", source["codelist"]),
    ]
    text = "\n".join(f"{label}: {value or '-'}" for label, value in rows)
    note = (source["description"] or "").replace("\\n", "\n")
    return f"{text}\n\n{note}" if note else text


class TableView(QTableView):
    def __init__(self, owner: ListEditor):
        super().__init__(owner)
        self.owner = owner

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            self.owner.paste(QApplication.clipboard().text())
        elif event.matches(QKeySequence.StandardKey.Copy):
            self.owner.copy()
        else:
            super().keyPressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.owner.go_to(self.indexAt(event.position().toPoint()))

    def commit(self) -> None:
        editor = (
            self.indexWidget(self.currentIndex())
            if self.currentIndex().isValid()
            else None
        )
        if editor is None and self.state() == QAbstractItemView.State.EditingState:
            editor = QApplication.focusWidget()
        if editor is not None and editor.parent() is self.viewport():
            self.commitData(editor)
            self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)


class ListEditor(QWidget):
    def __init__(
        self,
        context,
        model: type[BaseModel],
        *,
        main: bool,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.context, self.item_model, self.main = context, model, main
        self.path: FieldPath = ()
        self.details: Form | None = None
        self.model = ListModel(context, model, self)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        box.addLayout(bar)
        self.buttons: dict[str, QPushButton] = {}
        actions = [
            ("add", "Add", "Add a row below the current one", self.add_row),
            ("duplicate", "Duplicate", "Copy the selected rows", self.duplicate_rows),
            ("delete", "Delete", "Delete the selected rows", self.delete_rows),
            ("up", "Up", "Move the row up (changes the order)", lambda: self.move(-1)),
            ("down", "Down", "Move the row down", lambda: self.move(1)),
            (
                "paste",
                "Paste",
                "Paste cells copied from a spreadsheet, starting at the current cell",
                lambda: self.paste(QApplication.clipboard().text()),
            ),
        ]
        if main:
            actions[5:5] = [
                ("top", "Top", "Move the selected rows to the top", self.to_top),
                ("bottom", "Bottom", "Move them to the bottom", self.to_bottom),
            ]
        if main and model is Term:
            actions += [
                ("sort_code", "Sort by code", "Sort the terms", self.sort_by_code),
                (
                    "sort_decode",
                    "Sort by decode",
                    "Sort the terms",
                    self.sort_by_decode,
                ),
            ]
        if main and context.can_copy_variables(model):
            actions.append(
                (
                    "copy_from",
                    "Copy from...",
                    "Copy variables from another dataset",
                    context.copy_variables,
                )
            )
            actions.append(
                (
                    "from_standards",
                    "From standards...",
                    "Add variables from the attached standards",
                    context.add_from_standards,
                )
            )
        if not main:  # the details pane is narrow; Ctrl+V still pastes
            actions = [a for a in actions if a[0] not in ("duplicate", "paste")]
        for name, text, tip, slot in actions:
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, s=slot: s())
            bar.addWidget(button)
            self.buttons[name] = button
        if main and model is Term:
            bar.addWidget(self._rank_button())
        rename = context.row_rename_label(model) if main else ""
        if rename:
            button = QPushButton(rename)
            button.setToolTip("Rename and update every reference in the tree")
            button.clicked.connect(lambda: context.rename_row(self.current_row()))
            bar.addWidget(button)
            self.buttons["rename"] = button
        bar.addStretch()
        if main:
            self.filter = QLineEdit()
            self.filter.setPlaceholderText("Filter rows")
            self.filter.setAccessibleName("Filter rows")
            self.filter.setClearButtonEnabled(True)
            self.filter.setMaximumWidth(220)
            self.filter.textChanged.connect(self._apply_filter)
            bar.addWidget(self.filter)
        else:
            self.filter = None
        columns = QToolButton()
        columns.setObjectName("columns")
        columns.setText("Columns")
        columns.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(columns)
        columns.setMenu(menu)
        bar.addWidget(columns)

        self.note: QWidget | None = None
        self.note_action = None
        self.standard: Section | None = None
        if main and model in (Term, Variable):
            self.note = QWidget()
            row = QHBoxLayout(self.note)
            row.setContentsMargins(0, 0, 0, 0)
            self.note_text = QLabel()
            self.note_text.setWordWrap(True)
            self.note_text.setProperty("quiet", True)
            row.addWidget(self.note_text, 1)
            self.note_button = QPushButton()
            self.note_button.clicked.connect(lambda _=False: self.note_action())
            row.addWidget(self.note_button)
            self.note.hide()
            box.addWidget(self.note)

        self.view = TableView(self)
        self.view.setModel(self.model)
        self.view.setItemDelegate(CellDelegate(self))
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.view.setAccessibleName(model.__name__ + " table")
        self.view.setAlternatingRowColors(True)
        self.view.setWordWrap(False)
        self.view.setTabKeyNavigation(True)
        header = self.view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(
            lambda pos: menu.popup(header.mapToGlobal(pos))
        )
        self._columns(menu)
        self.view.selectionModel().currentRowChanged.connect(
            lambda *_: self._show_row()
        )
        self.model.modelReset.connect(self._apply_filter)

        complex_item = any(
            s.kind
            in (
                "object",
                "list",
                "one_or_many",
                "multiline",
                "code",
                "yaml",
                "where",
                "pages",
                "map",
                "map2",
            )
            for s in self.model.specs
        )
        if not (main or complex_item):
            box.addWidget(self.view)
            return
        self.details = Form(context, model, columns=1)
        holder = QWidget()
        inner = QVBoxLayout(holder)
        if main and model is Variable and context.document.kind == "datasets":
            self.standard = Section("Standard details")
            self.standard_text = QLabel()
            self.standard_text.setWordWrap(True)
            self.standard_text.setTextFormat(Qt.TextFormat.PlainText)
            self.standard_text.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            self.standard.inner.addWidget(self.standard_text)
            self.standard.hide()
            inner.addWidget(self.standard)
        inner.addWidget(self.details)
        inner.addStretch()
        if main:
            # code wants width: the expression list goes above it, not beside it
            stacked = model is Expression
            split = QSplitter(
                Qt.Orientation.Vertical if stacked else Qt.Orientation.Horizontal
            )
            sizes = [150, 420] if stacked else _SPLIT.get(model, [660, 460])
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(holder)
            scroll.setMinimumWidth(380)
            split.addWidget(self.view)
            split.addWidget(scroll)
            split.setStretchFactor(0, 0 if stacked else sizes[0])
            split.setStretchFactor(1, 1 if stacked else sizes[1])
            split.setSizes(sizes)
            split.setChildrenCollapsible(False)
            box.addWidget(split, 1)
        else:
            box.addWidget(self.view)
            box.addWidget(holder)

    def _rank_button(self) -> QPushButton:
        """One button: the toolbar of a codelist is full."""
        button = QPushButton("Rank")
        button.setToolTip("The terms' significance; not their display order")
        menu = QMenu(button)
        menu.addAction("Rank = row order", self.rank_by_row)
        menu.addAction("Clear ranks", self.clear_ranks)
        button.setMenu(menu)
        self.buttons["rank"] = button
        return button

    # -- columns -----------------------------------------------------------------
    def _columns(self, menu: QMenu) -> None:
        settings = QSettings()
        group = f"columns/{self.item_model.__name__}"
        stored = settings.value(group)
        hidden = (
            set(str(stored).split(","))
            if stored is not None
            else {s.name for s in self.model.specs if s.hidden}
        )
        for i, spec in enumerate(self.model.specs):
            self.view.setColumnHidden(i, spec.name in hidden)
            self.view.setColumnWidth(i, _WIDE_COLUMNS.get(spec.name, 100))
            action = QAction(spec.label, menu, checkable=True)
            action.setChecked(spec.name not in hidden)

            def toggle(shown: bool, column: int = i) -> None:
                self.view.setColumnHidden(column, not shown)
                QSettings().setValue(
                    group,
                    ",".join(
                        s.name
                        for n, s in enumerate(self.model.specs)
                        if self.view.isColumnHidden(n)
                    ),
                )

            action.toggled.connect(toggle)
            menu.addAction(action)

    # -- binding ------------------------------------------------------------------
    def set_path(self, path: FieldPath) -> None:
        if path != self.path:
            self.path = self.model.path = path
            self.model._rows = -1

    def refresh(self) -> None:
        row, column = self.current_row(), self.view.currentIndex().column()
        self.model.path = self.path
        self.model.refresh()
        count = self.model.rowCount()
        if count and not self.view.currentIndex().isValid():
            self.select(min(max(row, 0), count - 1), column)
        if not self.main:
            height = self.view.horizontalHeader().sizeHint().height()
            rows = max(1, min(count, 6))
            self.view.setFixedHeight(
                height + rows * self.view.verticalHeader().defaultSectionSize() + 18
            )
            self.view.setVisible(count > 0)
        for name in (
            "duplicate",
            "delete",
            "up",
            "down",
            "rename",
            "top",
            "bottom",
            "sort_code",
            "sort_decode",
            "rank",
        ):
            if name in self.buttons:
                self.buttons[name].setEnabled(count > 0)
        self._show_row()
        self.show_hints()

    def show_hints(self) -> None:
        """The standard's notes, ambers and suggestions; no value changes."""
        if self.note:
            text, action, self.note_action = self.context.list_note(self.item_model)
            self.note_text.setText(text)
            self.note_button.setText(action)
            self.note_button.setVisible(bool(action))
            self.note.setVisible(bool(text))
        self._show_standard()
        self.view.viewport().update()

    def _show_standard(self) -> None:
        if self.standard is None:
            return
        sources = self.context.standard_sources(self.current_row())
        self.standard.setVisible(bool(sources))
        if not sources:
            return
        first = sources[0]
        more = f"  +{len(sources) - 1}" if len(sources) > 1 else ""
        like = f" (≈{first['name']})" if first["template"] else ""
        self.standard.header.setText(
            f"Standard details: {first['standard']} / {first['unit']}{like}{more}"
        )
        self.standard_text.setText("\n\n".join(map(_standard_entry, sources)))

    def _show_row(self) -> None:
        self._show_standard()
        if self.details is None:
            return
        row = self.current_row()
        shown = 0 <= row < self.model.rowCount() and isinstance(
            self.model.items()[row], dict
        )
        self.details.setVisible(shown)
        if shown:
            self.details.set_path((*self.path, row))
            self.details.refresh()

    def _apply_filter(self) -> None:
        text = self.filter.text().lower() if self.filter else ""
        for row, item in enumerate(self.model.items()[: self.model.rowCount()]):
            self.view.setRowHidden(row, bool(text) and text not in str(item).lower())

    # -- selection ----------------------------------------------------------------
    def current_row(self) -> int:
        return self.view.currentIndex().row()

    def visible_columns(self) -> list[int]:
        header = self.view.horizontalHeader()
        order = [header.logicalIndex(v) for v in range(header.count())]
        return [c for c in order if not self.view.isColumnHidden(c)]

    def select(self, row: int, column: int = -1) -> None:
        if column < 0 or self.view.isColumnHidden(column):
            column = self.visible_columns()[0]
        index = self.model.index(row, column)
        if index.isValid():
            self.view.selectionModel().setCurrentIndex(
                index, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
            self.view.scrollTo(index)

    def selected_rows(self) -> list[int]:
        rows = {i.row() for i in self.view.selectionModel().selectedIndexes()}
        if not rows and self.current_row() >= 0:
            rows = {self.current_row()}
        return sorted(rows)

    # -- row operations -------------------------------------------------------------
    def _replace(self, items: list, row: int) -> None:
        self.view.commit()
        self.context.edit_list(self.path, items)
        if items:
            self.select(
                min(max(row, 0), len(items) - 1), self.view.currentIndex().column()
            )

    def add_row(self) -> None:
        self.view.commit()
        items = copy.deepcopy(self.model.items())
        row = self.current_row() + 1 if self.current_row() >= 0 else len(items)
        items.insert(row, {})
        self._replace(items, row)
        self.view.setFocus()

    def duplicate_rows(self) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        self.view.commit()
        items = copy.deepcopy(self.model.items())
        clones = [copy.deepcopy(items[r]) for r in rows]
        for clone in clones:
            if isinstance(clone, dict):
                clone.pop("oid", None)
        at = rows[-1] + 1
        items[at:at] = clones
        self._replace(items, at)

    def delete_rows(self) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        self.view.commit()
        items = [
            copy.deepcopy(v) for i, v in enumerate(self.model.items()) if i not in rows
        ]
        self._replace(items, rows[0])

    def move(self, step: int) -> None:
        row = self.current_row()
        self.view.commit()
        items = copy.deepcopy(self.model.items())
        if not (0 <= row < len(items) and 0 <= row + step < len(items)):
            return
        items[row], items[row + step] = items[row + step], items[row]
        self._replace(items, row + step)

    def _to_end(self, *, top: bool) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        self.view.commit()
        items = copy.deepcopy(self.model.items())
        moved = [items[r] for r in rows]
        rest = [v for i, v in enumerate(items) if i not in rows]
        self._replace(
            moved + rest if top else rest + moved, 0 if top else len(items) - 1
        )

    def to_top(self) -> None:
        self._to_end(top=True)

    def to_bottom(self) -> None:
        self._to_end(top=False)

    def _sort(self, key: str) -> None:
        self.view.commit()
        items = copy.deepcopy(self.model.items())

        def order(item) -> tuple:
            text = str(item.get(key, "")) if isinstance(item, dict) else ""
            return text.casefold(), text

        self._replace(sorted(items, key=order), 0)

    def sort_by_code(self) -> None:
        self._sort("code")

    def sort_by_decode(self) -> None:
        self._sort("decode")

    # -- clipboard --------------------------------------------------------------------
    def paste(self, text: str) -> None:
        """Tab-separated cells from the current cell on; rows are added as needed.
        One undo step."""
        grid = list(csv.reader(io.StringIO(text), delimiter="\t"))
        while grid and not grid[-1]:
            grid.pop()
        if not grid:
            return
        self.view.commit()
        columns = self.visible_columns()
        current = self.view.currentIndex()
        first_row = current.row() if current.isValid() else 0
        if current.isValid():
            columns = columns[columns.index(current.column()) :]
        items = copy.deepcopy(self.model.items())
        for r, cells in enumerate(grid, start=first_row):
            while r >= len(items):
                items.append({})
            if not isinstance(items[r], dict):
                continue
            entered = []
            for column, cell in zip(columns, cells):
                spec = self.model.specs[column]
                old = items[r].get(spec.name, MISSING)
                if spec.kind != "bool" and not text_editable(spec, old):
                    continue
                if cell == display(spec, old):
                    continue
                value = self.context.document.normalized(
                    (*self.path, r, spec.name),
                    parse(spec, cell),
                    spec.default,
                    spec.required,
                )
                if value is MISSING:
                    items[r].pop(spec.name, None)
                else:
                    items[r][spec.name] = value
                entered.append(spec.name)
            self._fill_pasted(items, r, entered)
        self._replace(items, first_row)

    def _fill_pasted(self, items: list, row: int, entered: list[str]) -> None:
        """A pasted term code or decode, as if typed; what else was pasted stays."""
        if self.item_model is not Term or not self.main:
            return
        ref = self.context.codelist_ct()
        key = next((k for k in ("code", "decode") if k in entered), None)
        if not ref or not key:
            return
        pasted = {k: items[row].get(k) for k in entered}
        items[row] = self.context.fill_term(items, row, ref, key)
        for name, value in pasted.items():
            if value is not None:
                items[row][name] = value

    def rank_by_row(self) -> None:
        self.view.commit()
        items = copy.deepcopy(self.model.items())
        for number, item in enumerate(items, start=1):
            if isinstance(item, dict):
                item["rank"] = number
        self._replace(items, self.current_row())

    def clear_ranks(self) -> None:
        self.view.commit()
        items = copy.deepcopy(self.model.items())
        for item in items:
            if isinstance(item, dict):
                item.pop("rank", None)
        self._replace(items, self.current_row())

    def copy(self) -> None:
        indexes = self.view.selectionModel().selectedIndexes()
        if not indexes:
            return
        columns = [
            c for c in self.visible_columns() if any(i.column() == c for i in indexes)
        ]
        out = io.StringIO()
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        for row in sorted({i.row() for i in indexes}):
            cells = []
            for column in columns:
                spec, value, _ = self.model.cell(self.model.index(row, column))
                cells.append(display(spec, value))
            writer.writerow(cells)
        QApplication.clipboard().setText(out.getvalue())

    # -- navigation -------------------------------------------------------------------
    def go_to(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        spec, value, path = self.model.cell(index)
        if spec.target and value is not MISSING:
            text = display(spec, value)
            if spec.kind == "reflist":
                text = text.split(",")[0]
            self.context.goto(spec, text, path)

    def focus_path(self, rest: FieldPath) -> None:
        if not rest or not isinstance(rest[0], int):
            self.view.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        if self.filter:
            self.filter.clear()
        names = [s.name for s in self.model.specs]
        column = names.index(rest[1]) if len(rest) > 1 and rest[1] in names else -1
        self.select(rest[0], column)
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)
        if self.details and len(rest) > 1:
            self.details.focus_path(rest[1:])
