"""One open object: a tab with its form, its main list, its errors and its undo stack."""

from __future__ import annotations

import copy
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from defineyaml import tree
from defineyaml.models import (
    DocumentsFile,
    StandardsFile,
    Variable,
    derive_linked_terms,
    parse_codelist,
)

from .document import Document, FieldPath, same
from .forms import Form
from .refs import RefIndex
from .schema import MAIN_LIST, FieldSpec, describe
from .tables import ListEditor


class SetValue(QUndoCommand):
    """Set (or remove) the value at one path; typing into one field is one step."""

    def __init__(self, editor: ObjectEditor, path: FieldPath, new: Any, merge: int):
        super().__init__(f"edit {path[-1]}")
        self.editor, self.path = editor, path
        self.old = copy.deepcopy(editor.document.get(path))
        self.new = copy.deepcopy(new)
        self.merge = merge

    def id(self) -> int:
        return self.merge

    def mergeWith(self, other: QUndoCommand) -> bool:
        if not isinstance(other, SetValue) or other.path != self.path:
            return False
        self.new = other.new
        self.setObsolete(same(self.new, self.old))
        return True

    def redo(self) -> None:
        self.editor.apply(self.path, self.new)

    def undo(self) -> None:
        self.editor.apply(self.path, self.old)


class ObjectEditor(QWidget):
    changed = Signal()
    goto_requested = Signal(object)  # refs.Target
    message = Signal(str)
    rename_row_requested = Signal(object, int)  # editor, row

    def __init__(self, document: Document, refs: RefIndex, parent=None):
        super().__init__(parent)
        self.document, self.refs = document, refs
        self.undo_stack = QUndoStack(self)
        self._errors: list[tuple[FieldPath, str]] = []
        self._session = 1
        self.form: Form | None = None
        self.listing: ListEditor | None = None
        box = QVBoxLayout(self)
        title = QLabel(f"{document.path.relative_to(document.root).as_posix()}")
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(title)
        self.error_list = QListWidget()
        self.error_list.setAccessibleName("Validation errors")
        self.error_list.itemActivated.connect(self._go_to_error)
        self.error_list.itemClicked.connect(self._go_to_error)
        box.addWidget(self.error_list)
        self.body = QVBoxLayout()
        box.addLayout(self.body, 1)
        self._build()
        QApplication.instance().focusChanged.connect(self._new_session)

    def _new_session(self, *_) -> None:
        self._session = self._session % 100000 + 1

    @property
    def model_class(self):
        return tree.model_class(self.document.kind, self.document.data)

    def _build(self) -> None:
        while self.body.count():
            widget = self.body.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        model = self.model_class
        self._built_for = model
        main = MAIN_LIST.get(model)
        linked = isinstance(self.document.data.get("linked_to"), str)
        if main and not isinstance(self.document.data.get(main, []), list):
            main = None  # wrong shape: the form offers it as YAML
        skip = (main,) if main else ()
        self.form = Form(self, model, columns=3 if main else 2, skip=skip)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form)
        self.listing = None
        self.linked_view = None
        if linked:
            main = None
            self.linked_view = QListWidget()
            self.linked_view.setAccessibleName("Terms derived from the linked codelist")
        if main:
            item_model = next(s.model for s in describe(model) if s.name == main)
            self.listing = ListEditor(self, item_model, main=True)
            self.listing.set_path((main,))
        second = self.listing or self.linked_view
        self.split = None
        if second is None:
            self.body.addWidget(scroll)
        else:
            split = QSplitter(Qt.Orientation.Vertical)
            split.setChildrenCollapsible(False)
            split.addWidget(scroll)
            split.addWidget(second)
            split.setStretchFactor(1, 1)
            self.body.addWidget(split)
            self.split = split
            self._sized = False
        self.refresh()
        if self.split and self.isVisible():
            QTimer.singleShot(0, self._size_split)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.split and not self._sized:
            # after the first layout, when the form knows its height
            QTimer.singleShot(0, self._size_split)

    def _size_split(self) -> None:
        if not self.split:
            return
        self._sized = True
        wanted = self.form.sizeHint().height() + 8
        total = self.split.height()
        top = min(wanted, total * 9 // 20)
        self.split.widget(0).setMinimumHeight(min(wanted, 160))
        self.split.setSizes([top, total - top])

    def refresh(self) -> None:
        self._errors = self.document.errors()
        if self.model_class is not self._built_for:
            self._build()
            return
        self.form.refresh()
        if self.listing:
            self.listing.refresh()
        if self.linked_view is not None:
            self._show_linked_terms()
        self.error_list.clear()
        for path, message in self._errors:
            item = QListWidgetItem(
                f"{_path_text(path)}: {message}" if path else message
            )
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.error_list.addItem(item)
        self.error_list.setVisible(bool(self._errors))
        if self._errors:
            line = self.error_list.sizeHintForRow(0)
            self.error_list.setFixedHeight(min(len(self._errors), 4) * line + 6)

    def _show_linked_terms(self) -> None:
        self.linked_view.clear()
        name = self.document.data.get("linked_to")
        target = self.refs.resolve("codelists", str(name))
        try:
            source = parse_codelist(
                tree.read_object(self.document.root, "codelists", target.key)
            )
            terms = derive_linked_terms(source)
        except (AttributeError, ValueError, OSError, tree.NotFoundError):
            self.linked_view.addItem(
                f"Terms of {name!r} can't be shown (read-only list)"
            )
            return
        self.linked_view.addItem(f"Read-only: terms come from the decodes of {name}")
        self.linked_view.addItems([t.code for t in terms])

    # -- edits ----------------------------------------------------------------------
    def edit(self, path: FieldPath, value: Any, spec: FieldSpec, merge=True) -> None:
        new = self.document.normalized(path, value, spec.default, spec.required)
        if same(new, self.document.get(path)):
            return
        session = self._session if merge and spec.kind != "bool" else -1
        self.undo_stack.push(SetValue(self, path, new, session))

    def edit_list(self, path: FieldPath, items: list) -> None:
        required = path == (MAIN_LIST.get(self.model_class),)
        new = self.document.normalized(path, items, [], required)
        if not same(new, self.document.get(path)):
            self.undo_stack.push(SetValue(self, path, new, -1))

    def apply(self, path: FieldPath, value: Any) -> None:
        self.document.set(path, value)
        self.refresh()
        self.changed.emit()

    def commit_pending(self) -> None:
        from .tables import TableView

        for view in self.findChildren(TableView):
            view.commit()

    def reset(self) -> None:
        """After the document was reloaded: nothing left to undo."""
        self.undo_stack.clear()
        self._build()
        self.changed.emit()

    # -- what forms and tables ask ------------------------------------------------------
    def error_text(self, path: FieldPath, *, exact: bool) -> str:
        n = len(path)
        return "\n".join(
            m for p, m in self._errors if (p == path if exact else p[:n] == path)
        )

    def dataset_of(self, path: FieldPath) -> str:
        """The dataset name a bare variable or value list name at `path` belongs to."""
        for depth in range(len(path) - 1, -1, -1):
            node = self.document.get(path[:depth]) if depth else self.document.data
            if isinstance(node, dict) and isinstance(node.get("dataset"), str):
                return node["dataset"]
        if self.document.kind == "datasets":
            return str(self.document.data.get("name") or "")
        return ""

    def goto(self, spec: FieldSpec, text: str, path: FieldPath) -> None:
        target = self.refs.resolve(spec.target, text, dataset=self.dataset_of(path))
        if target is None:
            self.message.emit(f"Nothing named {text!r} in this tree")
        else:
            self.goto_requested.emit(target)

    def row_rename_label(self, model) -> str:
        if self.document.kind == "datasets" and model is Variable:
            return "Rename variable..."
        if self.model_class in (StandardsFile, DocumentsFile):
            return "Rename entry..."
        return ""

    def rename_row(self, row: int) -> None:
        if row >= 0:
            self.rename_row_requested.emit(self, row)

    # -- navigation -------------------------------------------------------------------
    def focus_path(self, path: FieldPath) -> None:
        if not path:
            return
        if self.listing and path[0] == self.listing.path[0]:
            self.listing.focus_path(path[1:])
        else:
            self.form.focus_path(path)

    def select_variable(self, name: str) -> None:
        if not self.listing or self.document.kind != "datasets":
            return
        for row, var in enumerate(self.listing.model.items()):
            if isinstance(var, dict) and var.get("name") == name:
                self.focus_path(("variables", row, "name"))

    def _go_to_error(self, item: QListWidgetItem) -> None:
        self.focus_path(item.data(Qt.ItemDataRole.UserRole))

    def display_name(self) -> str:
        name = self.document.data.get("name")
        if self.document.kind in ("datasets", "codelists") and name:
            return str(name)
        return self.document.key


def _path_text(path: FieldPath) -> str:
    out = ""
    for part in path:
        out += f"[{part + 1}]" if isinstance(part, int) else f".{part}" if out else part
    return out
