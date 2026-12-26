"""One open object: a tab with its form, its main list, its errors and its undo stack."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from defineyaml import tree
from defineyaml.models import (
    DocumentsFile,
    ExternalCodeListDef,
    RangeCheck,
    StandardsFile,
    Term,
    ValueListEntry,
    Variable,
    derive_linked_terms,
    parse_codelist,
)
from defineyaml_editor import ct_terms, standard_scaffold
from defineyaml_editor.findings import field_for_finding

from . import cautions
from .document import MISSING, Document, FieldPath, same
from .forms import Field, Form
from .hints import StandardHints
from .inputs import ConditionsEditor, ConditionsTable, conditions_accept
from .object_notes import Problems, UsedBy
from .refs import RefIndex
from .schema import MAIN_LIST, FieldSpec, describe
from .standards_panel import FolderPanel
from .tables import ListEditor
from .widgets import ComboBox, enter_activates


class SetValue(QUndoCommand):
    """Set (or remove) the value at one path; typing into one field is one step."""

    def __init__(self, editor: ObjectEditor, path: FieldPath, new: Any, merge: int):
        super().__init__(f"edit {path[-1]}")
        self.editor, self.path = editor, path
        self.old = copy.deepcopy(editor.document.get(path))
        self.new = copy.deepcopy(new)
        self.merge = merge
        # what the standard filled in after it, undone in the same step: (path, old, new),
        # not the merged command, which Qt deletes
        self.follows = False
        self.then: list[tuple[FieldPath, Any, Any]] = []

    def id(self) -> int:
        return self.merge

    def mergeWith(self, other: QUndoCommand) -> bool:
        if not isinstance(other, SetValue):
            return False
        if other.follows:
            self.then.append((other.path, other.old, other.new))
            return True
        if other.path != self.path or self.then:
            return False
        self.new = other.new
        self.setObsolete(same(self.new, self.old))
        return True

    def redo(self) -> None:
        self.editor.apply(self.path, self.new)
        for path, _, new in self.then:
            self.editor.apply(path, new)

    def undo(self) -> None:
        for path, old, _ in reversed(self.then):
            self.editor.apply(path, old)
        self.editor.apply(self.path, self.old)


class ReplaceData(QUndoCommand):
    """Swap the whole object, for changes that reshape it (codelist kind)."""

    def __init__(self, editor: ObjectEditor, text: str, new: dict):
        super().__init__(text)
        self.editor = editor
        self.old = copy.deepcopy(editor.document.data)
        self.new = copy.deepcopy(new)

    def redo(self) -> None:
        self.editor.replace(self.new)

    def undo(self) -> None:
        self.editor.replace(self.old)


class Banner(QFrame):
    """The quiet note that the file changed under the editor."""

    reload = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("banner")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        self.label = QLabel()
        self.label.setWordWrap(True)
        row.addWidget(self.label, 1)
        self.reload_button = QPushButton("Reload")
        self.reload_button.clicked.connect(lambda _=False: self.reload.emit())
        row.addWidget(self.reload_button)
        dismiss = QPushButton("Keep mine")
        dismiss.setToolTip("Hide this; Save will still ask before overwriting")
        dismiss.clicked.connect(lambda _=False: self.hide())
        row.addWidget(dismiss)
        self.hide()

    def show_change(self, message: str, *, reloadable: bool) -> None:
        self.label.setText(message)
        self.reload_button.setVisible(reloadable)
        self.show()


class ObjectEditor(QWidget):
    changed = Signal()
    reload_requested = Signal(object)  # editor
    kind_requested = Signal(object, bool)  # editor, external
    link_requested = Signal(object)
    unlink_requested = Signal(object)
    copy_requested = Signal(object)
    goto_requested = Signal(object)  # refs.Target
    message = Signal(str)
    rename_row_requested = Signal(object, int)  # editor, row
    standards_requested = Signal(object, str)  # editor, what

    def __init__(
        self,
        document: Document,
        refs: RefIndex,
        hints: StandardHints | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.document, self.refs = document, refs
        self.hints = hints or StandardHints(document.root, self)
        self._steps = 100000  # ids of edits that typing doesn't merge into
        self._variables: tuple = (None, {})
        self.undo_stack = QUndoStack(self)
        self._errors: list[tuple[FieldPath, str]] = []
        self._session = 1
        self.form: Form | None = None
        self.listing: ListEditor | None = None
        box = QVBoxLayout(self)
        title = QLabel(f"{document.path.relative_to(document.root).as_posix()}")
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        title.setProperty("quiet", True)
        box.addWidget(title)
        self.banner = Banner()
        self.banner.reload.connect(lambda: self.reload_requested.emit(self))
        box.addWidget(self.banner)
        self.error_list = QListWidget()
        self.error_list.setAccessibleName("Validation errors")
        enter_activates(self.error_list)
        self.error_list.itemActivated.connect(self._go_to_error)
        self.error_list.itemClicked.connect(self._go_to_error)
        box.addWidget(self.error_list)
        self.problems = Problems()
        self.problems.chosen.connect(self.show_problem)
        box.addWidget(self.problems)
        self.body = QVBoxLayout()
        box.addLayout(self.body, 1)
        self.used_by = UsedBy()
        self.used_by.chosen.connect(self.goto_requested)
        box.addWidget(self.used_by)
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
        if model.__name__ == "WhereClauseDef" and not conditions_accept(
            self.document.data.get("conditions", [])
        ):
            main = None
        skip = (main,) if main else ()
        self.folder_panel = None
        if self.document.kind == "standards":
            self.folder_panel = FolderPanel(self)
            self.body.addWidget(self.folder_panel)
        if self.document.kind == "codelists":
            self.body.addWidget(self._codelist_bar(model, linked))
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
            if item_model is RangeCheck:
                self.listing = ConditionsEditor(self)
            else:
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

    def _codelist_bar(self, model, linked: bool) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Content"))
        self.kind_box = ComboBox()
        self.kind_box.addItems(["Terms", "External dictionary"])
        self.kind_box.setAccessibleName("Codelist content")
        external = model is ExternalCodeListDef
        self.kind_box.setCurrentIndex(int(external))
        self.kind_box.activated.connect(
            lambda i: self.kind_requested.emit(self, bool(i))
        )
        row.addWidget(self.kind_box)
        self.link_button = QPushButton("Link...")
        self.link_button.setToolTip("Take the terms from another codelist's decodes")
        self.link_button.clicked.connect(lambda _=False: self.link_requested.emit(self))
        self.unlink_button = QPushButton("Unlink")
        self.unlink_button.setToolTip("Keep the terms and drop the link")
        self.unlink_button.clicked.connect(
            lambda _=False: self.unlink_requested.emit(self)
        )
        row.addWidget(self.link_button)
        row.addWidget(self.unlink_button)
        self.link_button.setVisible(not external and not linked)
        self.unlink_button.setVisible(linked)
        row.addStretch()
        return bar

    def switch_kind(self, external: bool) -> None:
        """Terms <-> external dictionary, as one undo step."""
        self.commit_pending()
        old, new = self.document.data, {}
        drop = ("terms", "linked_to") if external else ("external",)
        added = "external" if external else "terms"
        for key, value in old.items():
            if key not in drop:
                new[key] = value
            elif added not in new:
                new[added] = {} if external else []
        if added not in new:
            new[added] = {} if external else []
        self.undo_stack.push(ReplaceData(self, "change codelist content", new))

    def replace(self, data: dict) -> None:
        self.document.data = copy.deepcopy(data)
        self._built_for = None
        self.refresh()
        self.changed.emit()

    def can_copy_variables(self, model) -> bool:
        return self.document.kind == "datasets" and model is Variable

    def copy_variables(self) -> None:
        self.copy_requested.emit(self)

    def add_from_standards(self) -> None:
        self.standards_requested.emit(self, "variables")

    def value_suggestions(self, variable: str, dataset: str) -> tuple[list, str, str]:
        """([(code, decode)], a note, the data type) for a condition on `variable`."""
        if not variable or variable.startswith("oid:"):
            return [], "", ""
        ref = variable if "." in variable else f"{dataset}.{variable}"
        options = self.hints.values(ref, self.refs.generation)
        if options is None:
            return [], "Looking up the values...", ""
        terms = [(t["code"], t.get("decode")) for t in options["terms"]]
        return terms, options["message"] or "", options["type"] or ""

    def load_used_by(self) -> None:
        kind = self.document.kind
        if not (tree.KIND_SPECS[kind].singleton or self.document.is_new):
            self.used_by.load(
                self.document.root, kind, self.document.key, self.refs.generation
            )

    def show_problem(self, finding) -> None:
        """Go to the variable and field a finding of this object is about."""
        if finding.variable:
            names = Variable.model_fields
            field = field_for_finding(finding.rule, finding.message, names)
            self.select_variable(finding.variable, field or "name")
        else:
            field = field_for_finding(
                finding.rule, finding.message, self.model_class.model_fields
            )
            if field:
                self.focus_path((field,))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.load_used_by()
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
        self.hints.poll()
        self._errors = self.document.errors()
        if self.model_class is not self._built_for:
            self._build()
            return
        self.form.refresh()
        if self.folder_panel:
            self.folder_panel.refresh()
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
    def edit(self, path: FieldPath, value: Any, spec: FieldSpec, merge=True) -> bool:
        """True if that changed anything."""
        new = self.document.normalized(path, value, spec.default, spec.required)
        if same(new, self.document.get(path)):
            return False
        session = self._session
        if not merge or spec.kind == "bool":
            self._steps += 1
            session = self._steps
        self.undo_stack.push(SetValue(self, path, new, session))
        return True

    def edit_list(self, path: FieldPath, items: list) -> None:
        # an emptied main list stays as [] only where the file must have the key
        model = self.model_class
        required = path == (MAIN_LIST.get(model),) and any(
            s.name == path[0] and (s.required or s.name == "terms")
            for s in describe(model)
        )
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

    # -- what the standards say -------------------------------------------------------
    def show_hints(self) -> None:
        """New answers from the standards: nothing is edited."""
        for field in self.findChildren(Field):
            field.show_hints()
        if isinstance(self.listing, ListEditor):
            self.listing.show_hints()
        for table in self.findChildren(ConditionsTable):
            table.show_notes()

    def _variable_hint(self, row: int) -> dict | None:
        """What the attached IGs say about the variable in this row."""
        data = self.document.data
        rows = data.get("variables") if self.document.kind == "datasets" else None
        if not isinstance(rows, list) or not (
            0 <= row < len(rows) and isinstance(rows[row], dict)
        ):
            return None
        name = str(rows[row].get("name") or "").strip().upper()
        return self.standard_variables()["variables"].get(name) if name else None

    def standard_variables(self) -> dict:
        """standard_scaffold.hints_for this dataset as it is being edited."""
        units = self.hints.variables()
        if not units:
            return {"matched": [], "variables": {}}
        data = self.document.data
        rows = data.get("variables") if isinstance(data.get("variables"), list) else []
        key = (
            id(units),
            *(str(data.get(k)) for k in ("name", "domain", "class")),
            *(str(v.get("name")) for v in rows if isinstance(v, dict)),
        )
        if key != self._variables[0]:
            self._variables = (
                key,
                standard_scaffold.hints_for(units, {**data, "variables": rows}),
            )
        return self._variables[1]

    def standard_sources(self, row: int) -> list[dict]:
        return (self._variable_hint(row) or {}).get("sources", [])

    def codelist_ct(self) -> dict | None:
        """The standard CT of this codelist of terms."""
        data = self.document.data
        if self.document.kind != "codelists" or not isinstance(data.get("terms"), list):
            return None
        name, nci = data.get("name"), data.get("nci_code")
        if not (name or nci):
            return None
        return self.hints.codelist(str(name or ""), str(nci) if nci else None)

    def suggestions(self, path: FieldPath, spec: FieldSpec) -> list[str] | None:
        """What to offer at `path`, the standard's own first; None for nothing."""
        if not path:
            return None
        own: list[str] = []
        key = path[-1]
        if len(path) == 3 and path[0] == "variables" and key in ("codelist", "role"):
            own = list((self._variable_hint(path[1]) or {}).get(key, []))
        elif len(path) == 3 and path[0] == "terms" and key in ("code", "decode"):
            ref = self.codelist_ct()
            own = [str(t[key]) for t in ref["terms"] if t.get(key)] if ref else []
        elif path == ("external", "dictionary"):
            return self.hints.dictionaries() or []
        if spec.target:
            names = self.refs.names(spec.target, dataset=self.dataset_of(path))
            return list(dict.fromkeys([*own, *names]))
        return own if key in ("code", "decode", "role") else None

    def caution_text(self, path: FieldPath) -> str:
        if len(path) == 3 and path[0] == "variables" and path[2] == "codelist":
            hint = self._variable_hint(path[1])
            if not hint:
                return ""
            value = self.document.get(path)
            saved = self.hints.tree_codelists(self.refs.generation)
            if saved is None:  # being read
                return ""
            return standard_scaffold.codelist_mismatch(
                None if value is MISSING else value, hint, saved
            )
        return cautions.caution(self.document.kind, self.document.data, path, self.refs)

    def locked(self, path: FieldPath) -> bool:
        """The NCI code of a term the standard CT doesn't have."""
        if len(path) != 3 or path[0] != "terms" or path[2] != "nci_code":
            return False
        ref = self.codelist_ct()
        term = self.document.get(path[:2])
        code = str(term.get("code") or "") if isinstance(term, dict) else ""
        return bool(ref and code.strip() and not ct_terms.in_ct(ref, code))

    def commit(self, path: FieldPath) -> None:
        """The user finished entering the value at `path`: fill the rest of a term
        from the standard CT, as part of that undo step."""
        if len(path) != 3 or path[0] != "terms" or path[2] not in ("code", "decode"):
            return
        ref = self.codelist_ct()
        terms = self.document.get(path[:1])
        if not ref or not isinstance(terms[path[1]], dict):
            return
        filled = self.fill_term(terms, path[1], ref, path[2])
        step = self.undo_stack.index() - 1
        last = self.undo_stack.command(step) if step >= 0 else None
        if same(filled, terms[path[1]]) or not isinstance(last, SetValue):
            return
        command = SetValue(self, path[:2], filled, last.id())
        command.follows = True
        self.undo_stack.push(command)

    def fill_term(self, terms: list, row: int, ref: dict, entered: str) -> dict:
        if entered == "decode":
            return ct_terms.fill_decode(terms, row, ref)
        code = str(terms[row].get("code") or "")
        if ct_terms.clashes(terms, row, code):
            return terms[row]  # the duplicate is the error to show
        return ct_terms.fill_code(
            terms[row], ref, decode=ct_terms.with_decode(terms, row)
        )

    def list_note(self, model) -> tuple[str, str, Callable[[], None] | None]:
        """A line above the main table, with at most one button."""
        if model is Variable and self.document.kind == "datasets":
            found = self.standard_variables()
            hints = found["variables"].values()
            if not found["matched"] or not hints:
                return "", "", None
            fields = [
                f.capitalize() for f in ("codelist", "role") if any(h[f] for h in hints)
            ]
            where = ", ".join(
                f"{m['standard']} / {m['unit']}" for m in found["matched"]
            )
            what = (
                f"{' and '.join(fields)} suggest standard values."
                if fields
                else "No codelist or role values in this standard to suggest."
            )
            return f"Matches {where}. {what}", "", None
        if model is not Term:
            return "", "", None
        ref = self.codelist_ct()
        if not ref:
            return "", "", None
        text = (
            f"Standard CT: {ref['standard']} / {ref['value']} ({len(ref['terms'])} "
            f"terms{', extensible' if ref['extensible'] else ''}). A code not in it "
            "is marked Extended and gets no NCI code."
        )
        _, changed = ct_terms.align(self.document.data["terms"], ref)
        if not changed:
            return text, "", None
        return text, f"Align {changed} value(s) with the CT", self.align_terms

    def align_terms(self) -> None:
        ref = self.codelist_ct()
        if ref:
            self.commit_pending()
            terms, _ = ct_terms.align(self.document.data["terms"], ref)
            self.edit_list(("terms",), terms)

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
        if self.document.kind == "valuelists" and model is ValueListEntry:
            return "Rename value..."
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

    def select_variable(self, name: str, field: str = "name") -> None:
        if not self.listing or self.document.kind != "datasets":
            return
        for row, var in enumerate(self.listing.model.items()):
            if isinstance(var, dict) and var.get("name") == name:
                self.focus_path(("variables", row, field))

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
