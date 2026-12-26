"""Single-value editors. Each shows a value and emits `edited(value)` for what the
user typed; showing a value never emits, so an untouched field is never rewritten.
"""

from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import QEvent, QObject, QStringListModel, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .document import MISSING, parse_yaml_text, same, yaml_text
from .schema import FieldSpec
from .values import display, parse

_NO_LIMIT = 2**31 - 1
_CTRL = "Cmd" if sys.platform == "darwin" else "Ctrl"  # Qt's ControlModifier


def _leave_undo_to_tab(event: QEvent) -> bool:
    """Text widgets have their own undo; the tab's undo stack must win."""
    if event.type() == QEvent.Type.ShortcutOverride and (
        event.matches(QKeySequence.StandardKey.Undo)
        or event.matches(QKeySequence.StandardKey.Redo)
    ):
        event.ignore()
        return True
    return False


def key_text(keys: str) -> str:
    """A shortcut as this system writes it: Ctrl+K, or the Command sign on a Mac."""
    return QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText)


class _EnterActivates(QObject):
    def eventFilter(self, view, event) -> bool:
        if event.type() == QEvent.Type.KeyPress and event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            index = view.currentIndex()
            if index.isValid() and index.flags() & Qt.ItemFlag.ItemIsEnabled:
                view.activated.emit(index)
                return True
        return False


def enter_activates(view: QAbstractItemView) -> None:
    """Return activates the current row of a read-only list on macOS too, where Qt keeps
    the key for editing and does nothing."""
    view.installEventFilter(_EnterActivates(view))


class LineEdit(QLineEdit):
    ctrl_clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMaxLength(_NO_LIMIT)

    def event(self, event: QEvent) -> bool:
        return False if _leave_undo_to_tab(event) else super().event(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.ctrl_clicked.emit()


class ComboBox(QComboBox):
    """Scrolling a form past a drop-down must not change its value."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class TextEdit(QPlainTextEdit):
    def __init__(self, lines: int = 2, parent: QWidget | None = None):
        super().__init__(parent)
        self.setTabChangesFocus(True)
        self._lines, self._most = lines, 12
        self.textChanged.connect(self._fit)
        self._fit()

    def event(self, event: QEvent) -> bool:
        return False if _leave_undo_to_tab(event) else super().event(event)

    def text(self) -> str:
        # toPlainText() would turn non-breaking spaces into plain ones
        return self.document().toRawText().replace("\u2029", "\n")

    def set_lines(self, least: int, most: int) -> None:
        self._lines, self._most = least, most
        self._fit()

    def _fit(self) -> None:
        count = max(self._lines, min(self.blockCount(), self._most))
        self.setFixedHeight(
            count * self.fontMetrics().lineSpacing() + 2 * self.frameWidth() + 10
        )


def error_label() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    palette = label.palette()
    dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
    palette.setColor(
        QPalette.ColorRole.WindowText,
        Qt.GlobalColor.red if dark else Qt.GlobalColor.darkRed,
    )
    label.setPalette(palette)
    label.hide()
    return label


class _CautionLabel(QLabel):
    """Amber: worth a look, saves all the same."""

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._colour()

    def _colour(self) -> None:
        # the themes colour it in their stylesheet; this is for the plain one
        palette = QApplication.palette()
        dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
        amber = QColor("#e0a800" if dark else "#8a5a00")
        if self.palette().color(QPalette.ColorRole.WindowText) != amber:
            palette.setColor(QPalette.ColorRole.WindowText, amber)
            self.setPalette(palette)


def caution_label() -> QLabel:
    label = _CautionLabel()
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setProperty("caution", True)
    label._colour()
    label.hide()
    return label


def completer(names: list[str], parent: QWidget) -> QCompleter:
    out = QCompleter(QStringListModel(names, parent), parent)
    out.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    out.setFilterMode(Qt.MatchFlag.MatchContains)
    return out


class FieldEditor(QWidget):
    edited = Signal(object)
    go_to = Signal(str)

    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(parent)
        self.spec = spec
        self.value: Any = MISSING
        self.box = QHBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)

    def focus_on(self, widget: QWidget) -> None:
        widget.setAccessibleName(self.spec.label)
        widget.setToolTip(self.spec.help)
        self.setFocusProxy(widget)

    def show_value(self, value: Any) -> None:
        self.value = value

    def set_names(self, names: list[str]) -> None:
        """Suggestions; never changes the value shown."""


class LineEditor(FieldEditor):
    finished = Signal()  # done typing, or picked a completion

    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        self.edit = LineEdit()
        self.box.addWidget(self.edit)
        self.focus_on(self.edit)
        if isinstance(spec.default, str):
            self.edit.setPlaceholderText(spec.default)
        self.edit.textEdited.connect(self._typed)
        self.edit.editingFinished.connect(self.finished)

    def _typed(self, text: str) -> None:
        self.value = parse(self.spec, text)
        self.edited.emit(self.value)

    def _picked(self, text: str) -> None:
        self._typed(text)
        self.finished.emit()

    def set_names(self, names: list[str]) -> None:
        current = self.edit.completer()
        if current is None:
            if names:
                self.edit.setCompleter(completer(names, self.edit))
                # picking a completion sets the text without `textEdited`
                self.edit.completer().activated.connect(self._picked)
        elif current.model().stringList() != names:
            current.model().setStringList(names)

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        typed = parse(self.spec, self.edit.text())
        if typed is None:
            typed = MISSING
        if typed is MISSING and value == "":
            return
        if value is MISSING and same(typed, self.spec.default):
            return  # the default drops the key; typing may go on ("en" -> "en-GB")
        if not same(typed, value):
            self.edit.setText(display(self.spec, value))
            self.edit.setCursorPosition(0)


class RefEditor(LineEditor):
    """A reference: completion over existing names and "go to" (button, Ctrl+click)."""

    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        self.button = QPushButton("Go to")
        self.button.setAccessibleName(f"Go to {spec.label}")
        self.button.setToolTip(f"Open what this names ({_CTRL}+click in the field)")
        self.box.addWidget(self.button)
        self.button.clicked.connect(self._go)
        self.edit.ctrl_clicked.connect(self._go)
        self.edit.textChanged.connect(lambda t: self.button.setEnabled(bool(t)))
        self.button.setEnabled(False)

    def _go(self) -> None:
        if self.edit.text():
            self.go_to.emit(self.edit.text().strip())


class MultilineEditor(FieldEditor):
    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        self.edit = TextEdit()
        self.box.addWidget(self.edit)
        self.focus_on(self.edit)
        self.edit.textChanged.connect(self._typed)

    def _typed(self) -> None:
        self.value = self.edit.text() or None
        self.edited.emit(self.value)

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        text = "" if value is MISSING or value is None else str(value)
        if self.edit.text() != text:
            self.edit.blockSignals(True)
            self.edit.setPlainText(text)
            self.edit.blockSignals(False)
            self.edit._fit()


class LinesEditor(MultilineEditor):
    """A list of names, one per line."""

    def _typed(self) -> None:
        self.value = parse(self.spec, self.edit.text(), separator="\n")
        self.edited.emit(self.value)

    def show_value(self, value: Any) -> None:
        self.value = value
        items = [] if value is MISSING or value is None else value
        if parse(self.spec, self.edit.text(), separator="\n") == items:
            return
        self.edit.blockSignals(True)
        self.edit.setPlainText(display(self.spec, value, separator="\n"))
        self.edit.blockSignals(False)
        self.edit._fit()


class BoolEditor(FieldEditor):
    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        self.check = QCheckBox()
        self.box.addWidget(self.check)
        self.box.addStretch()
        self.focus_on(self.check)
        self.check.clicked.connect(self._clicked)

    def _clicked(self, checked: bool) -> None:
        self.value = checked
        self.edited.emit(checked)

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        effective = self.spec.default if value is MISSING else value
        self.check.setChecked(effective is True)


class ChoiceEditor(FieldEditor):
    """A closed list (enum) or an editable one (suggested terminology)."""

    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        self.combo = ComboBox()
        self.combo.setEditable(spec.kind != "enum")
        self.combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo.setMinimumContentsLength(14)
        self.combo.addItems(["", *spec.choices])
        self.box.addWidget(self.combo)
        self.focus_on(self.combo)
        if self.combo.isEditable():
            self.combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            self.combo.editTextChanged.connect(self._chosen)
        else:
            self.combo.activated.connect(
                lambda _: self._chosen(self.combo.currentText())
            )

    def set_names(self, names: list[str]) -> None:
        if not self.combo.isEditable():
            return
        items = ["", *(names or self.spec.choices)]
        if [self.combo.itemText(i) for i in range(self.combo.count())] == items:
            return
        text = self.combo.currentText()
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItems(items)
        self.combo.setEditText(text)
        self.combo.blockSignals(False)

    def _chosen(self, text: str) -> None:
        self.value = text or None
        self.edited.emit(self.value)

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        if value is MISSING or value is None:
            default = self.spec.default
            value = default if isinstance(default, str) else ""
        text = str(value)
        if self.combo.currentText() == text:
            return
        self.combo.blockSignals(True)
        if self.combo.findText(text) < 0 and not self.combo.isEditable():
            self.combo.addItem(text)  # an off-list value already in the file
        if self.combo.isEditable():
            self.combo.setEditText(text)
        else:
            self.combo.setCurrentText(text)
        self.combo.blockSignals(False)


class YamlEditor(FieldEditor):
    """Anything without a widget of its own, as YAML text."""

    def __init__(self, spec: FieldSpec, parent: QWidget | None = None):
        super().__init__(spec, parent)
        column = QVBoxLayout()
        self.box.addLayout(column)
        self.edit = TextEdit(lines=2)
        self.edit.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.edit.setPlaceholderText("YAML")
        self.problem = error_label()
        column.addWidget(self.edit)
        column.addWidget(self.problem)
        self.focus_on(self.edit)
        self.edit.textChanged.connect(self._typed)

    def _typed(self) -> None:
        try:
            value = parse_yaml_text(self.edit.text())
        except ValueError as exc:
            self.problem.setText(f"Not valid YAML, not applied: {exc}")
            self.problem.show()
            return
        self.problem.hide()
        self.value = value
        self.edited.emit(value)

    def show_value(self, value: Any) -> None:
        super().show_value(value)
        try:
            unchanged = same(parse_yaml_text(self.edit.text()), value)
        except ValueError:
            unchanged = False  # undo or reload replaces half-typed text
        if value is MISSING and not self.edit.text().strip():
            unchanged = True
        if not unchanged:
            self.edit.blockSignals(True)
            self.edit.setPlainText(yaml_text(value))
            self.edit.blockSignals(False)
            self.edit._fit()
            self.problem.hide()


EDITORS: dict[str, type[FieldEditor]] = {
    "text": LineEditor,
    "int": LineEditor,
    "number": LineEditor,
    "multiline": MultilineEditor,
    "strlist": LinesEditor,
    "reflist": LinesEditor,
    "bool": BoolEditor,
    "enum": ChoiceEditor,
    "ref": RefEditor,
    "yaml": YamlEditor,
}


def editor_class(spec: FieldSpec) -> type[FieldEditor]:
    """EDITORS also holds what inputs.py registers."""
    if spec.kind == "text" and spec.choices:
        return ChoiceEditor
    return EDITORS[spec.kind]
