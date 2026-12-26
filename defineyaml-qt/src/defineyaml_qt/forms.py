"""A form generated from a pydantic model, bound to a path of the open document.

The `context` (editor.ObjectEditor) supplies the data and takes the edits:
document, refs, edit(path, value, spec), goto(spec, text, path), dataset_of(path),
error_text(path, exact).
"""

from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import inputs  # noqa: F401 - registers its editors
from .document import MISSING, FieldPath
from .schema import FieldSpec, describe
from .values import text_editable
from .widgets import (
    FieldEditor,
    LineEditor,
    MultilineEditor,
    YamlEditor,
    caution_label,
    editor_class,
    error_label,
)

_WIDE = (
    "multiline",
    "code",
    "where",
    "pages",
    "map",
    "map2",
    "strlist",
    "reflist",
    "yaml",
    "object",
    "list",
    "one_or_many",
)
_NESTED = ("object", "list", "one_or_many")


class Section(QWidget):
    """A titled block that starts closed unless it has content."""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.header = QToolButton()
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setAutoRaise(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.toggled.connect(self._toggle)
        self.body = QWidget()
        self.inner = QVBoxLayout(self.body)
        self.inner.setContentsMargins(16, 0, 0, 4)
        box.addWidget(self.header, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(self.body)
        self._toggle(False)

    def _toggle(self, opened: bool) -> None:
        self.header.setArrowType(
            Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow
        )
        self.body.setVisible(opened)

    def open(self, opened: bool = True) -> None:
        self.header.setChecked(opened)


class Field(QWidget):
    """One field of a form: the editor for the value's actual shape, plus errors."""

    def __init__(self, context, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(parent)
        self.context, self.spec = context, spec
        self.path: FieldPath = ()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(1)
        self.section: Section | None = None
        self.host = box
        if spec.kind in _NESTED:
            self.section = Section(spec.label)
            box.addWidget(self.section)
            self.host = self.section.inner
        self.editor: FieldEditor | None = None
        self.yaml: YamlEditor | None = None
        self.form: Form | None = None
        self.listing = None
        self.long: MultilineEditor | None = None
        self.actions: QWidget | None = None
        self.current: QWidget | None = None
        self.error = error_label()
        box.addWidget(self.error)
        self.caution: QLabel | None = None
        self.typed = False  # since the last commit

    def _yaml(self) -> YamlEditor:
        if self.yaml is None:
            self.yaml = self._adopt(YamlEditor(self.spec))
        return self.yaml

    def _adopt(self, editor: FieldEditor) -> FieldEditor:
        editor.edited.connect(self._edited)
        if isinstance(editor, LineEditor):
            editor.finished.connect(self._commit)
        editor.go_to.connect(lambda text: self.context.goto(self.spec, text, self.path))
        self.host.addWidget(editor)
        return editor

    def _edited(self, value: Any) -> None:
        if self.context.edit(self.path, value, self.spec):
            self.typed = True

    def _commit(self) -> None:
        if self.typed:
            self.typed = False
            self.context.commit(self.path)

    def show_hints(self) -> None:
        """Suggestions, the amber note and whether the standard locks the value; never
        the value itself."""
        if isinstance(self.current, FieldEditor):
            names = self.context.suggestions(self.path, self.spec)
            if names is not None:
                self.current.set_names(names)
            self.current.setEnabled(not self.context.locked(self.path))
        message = self.context.caution_text(self.path)
        if message and self.caution is None:
            self.caution = caution_label()
            self.layout().addWidget(self.caution)
        if self.caution is not None:
            self.caution.setText(message)
            self.caution.setVisible(bool(message))

    def _widget_for(self, value: Any) -> QWidget:
        kind, spec = self.spec.kind, self.spec
        absent = value is MISSING or value is None
        if kind == "object" and (absent or isinstance(value, dict)):
            if self.form is None:
                self.form = Form(self.context, spec.model, columns=1)
                self.host.addWidget(self.form)
            return self.form
        if kind == "list" and (absent or isinstance(value, list)):
            return self._listing()
        if kind == "one_or_many":
            if isinstance(value, list):
                return self._listing()
            if absent or isinstance(value, dict):
                if self.form is None:
                    self.form = Form(self.context, spec.model, columns=1)
                    self.host.addWidget(self.form)
                return self.form
        if kind in _NESTED:
            return self._yaml()
        if kind == "text" and isinstance(value, str) and "\n" in value:
            if self.long is None:
                self.long = self._adopt(MultilineEditor(spec))
            return self.long
        if kind in ("where", "pages", "map", "map2"):
            if self.editor is None:
                self.editor = self._adopt(editor_class(spec)(spec))
            return self.editor if self.editor.accepts(value) else self._yaml()
        # keep the widget while the user is typing a list into it
        typing = (
            kind in ("strlist", "reflist")
            and isinstance(value, list)
            and self.editor is not None
            and self.current is self.editor
        )
        if not typing and not (
            kind == "yaml" or text_editable(spec, value, separator="\n")
        ):
            if kind not in ("bool", "multiline", "code"):
                return self._yaml()
            if isinstance(value, (dict, list)):
                return self._yaml()
        if self.editor is None:
            self.editor = self._adopt(editor_class(spec)(spec))
        return self.editor

    def set_path(self, path: FieldPath) -> None:
        moved = path != self.path
        self.path = path
        if moved and self.section:
            self.section.open(self.context.document.get(path) is not MISSING)
        if moved:
            # half-typed text belongs to the row that was shown before
            self.current = None
            self.typed = False

    def refresh(self) -> None:
        value = self.context.document.get(self.path)
        widget = self._widget_for(value)
        if self.current is not widget:
            for other in (
                self.editor,
                self.long,
                self.yaml,
                self.form,
                self.listing,
            ):
                if other is not None:
                    other.setVisible(other is widget)
            self.current = widget
        if isinstance(widget, FieldEditor):
            if hasattr(widget, "bind"):
                widget.bind(self.context, self.path)
            widget.show_value(value)
        else:
            widget.set_path(self.path)
            widget.refresh()
        if self.section:
            count = f" ({len(value)})" if isinstance(value, list) else ""
            self.section.header.setText(self.spec.label + count)
            self._show_actions(value)
        exact = isinstance(widget, Form) or self.spec.kind == "list"
        message = self.context.error_text(self.path, exact=exact)
        self.error.setText(message)
        self.error.setVisible(bool(message))
        if message and self.section:
            self.section.open()
        self.show_hints()

    def _show_actions(self, value: Any) -> None:
        """Remove an optional object; turn a single item into a list."""
        removable = not self.spec.required and isinstance(value, dict)
        multiply = self.spec.kind == "one_or_many" and isinstance(value, dict)
        if not (removable or multiply):
            if self.actions is not None:
                self.actions.hide()
            return
        if self.actions is None:
            self.actions = QWidget()
            row = QHBoxLayout(self.actions)
            row.setContentsMargins(0, 0, 0, 0)
            self.remove_button = QPushButton(f"Remove {self.spec.label.lower()}")
            self.remove_button.clicked.connect(
                lambda _=False: self.context.edit(
                    self.path, MISSING, self.spec, merge=False
                )
            )
            self.another_button = QPushButton("Add another")
            self.another_button.clicked.connect(lambda _=False: self._another())
            row.addWidget(self.another_button)
            row.addWidget(self.remove_button)
            row.addStretch()
            self.host.addWidget(self.actions)
        self.another_button.setVisible(multiply)
        self.remove_button.setVisible(removable)
        self.actions.show()

    def _another(self) -> None:
        value = self.context.document.get(self.path)
        if isinstance(value, dict):
            self.context.edit_list(self.path, [copy.deepcopy(value), {}])
            self.section.open()

    def _listing(self) -> QWidget:
        if self.listing is None:
            from .tables import ListEditor

            self.listing = ListEditor(self.context, self.spec.model, main=False)
            self.host.addWidget(self.listing)
        return self.listing

    def focus_path(self, rest: FieldPath) -> None:
        if self.section:
            self.section.open()
        if self.current in (self.form, self.listing) and self.current is not None:
            self.current.focus_path(rest)
        elif self.current is not None:
            self.current.setFocus(Qt.FocusReason.OtherFocusReason)


class Form(QWidget):
    def __init__(
        self,
        context,
        model: type[BaseModel],
        *,
        path: FieldPath = (),
        columns: int = 1,
        skip: tuple[str, ...] = (),
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.context, self.model, self.path = context, model, path
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setVerticalSpacing(4)
        for c in range(columns):
            grid.setColumnStretch(2 * c + 1, 1)
        self.fields: dict[str, Field] = {}
        row = column = 0
        specs = [s for s in describe(model) if s.name not in skip]
        for spec in sorted(specs, key=lambda s: (s.advanced, s.kind in _NESTED)):
            widget = Field(context, spec)
            self.fields[spec.name] = widget
            if (spec.advanced or spec.kind in _NESTED) and column:
                row, column = row + 1, 0
            if spec.kind in _NESTED:
                grid.addWidget(widget, row, 0, 1, 2 * columns)
                row += 1
                continue
            label = QLabel(spec.label + (" *" if spec.required else ""))
            label.setToolTip(spec.help)
            label.setBuddy(widget)
            top = Qt.AlignmentFlag.AlignTop
            label.setContentsMargins(0, 4, 0, 0)
            wide = spec.kind in _WIDE
            if wide and column:
                row, column = row + 1, 0
            span = 2 * columns - 1 if wide else 1
            grid.addWidget(label, row, 2 * column, top)
            grid.addWidget(widget, row, 2 * column + 1, 1, span, top)
            column = 0 if wide else (column + 1) % columns
            if column == 0:
                row += 1
        grid.setRowStretch(row + 1, 1)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

    def set_path(self, path: FieldPath) -> None:
        self.path = path

    def refresh(self) -> None:
        for name, widget in self.fields.items():
            widget.set_path((*self.path, name))
            widget.refresh()

    def focus_path(self, rest: FieldPath) -> None:
        if rest and rest[0] in self.fields:
            self.fields[rest[0]].focus_path(rest[1:])
