"""What an object's tab says about the object itself: the findings of the last check
and what references it.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QLabel,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from defineyaml import tree
from defineyaml_editor import usages

from .refs import Target
from .tasks import background
from .widgets import enter_activates

_ROWS = 4  # seen at once; more scroll, or start collapsed


def _fit(view: QListWidget) -> None:
    if view.count():
        rows = min(view.count(), _ROWS)
        view.setFixedHeight(rows * view.sizeHintForRow(0) + 6)


def _list(name: str) -> QListWidget:
    view = QListWidget()
    view.setAccessibleName(name)
    view.setTextElideMode(Qt.TextElideMode.ElideRight)
    return view


def _on_use(view: QListWidget, signal) -> None:
    def use(item):
        signal.emit(item.data(Qt.ItemDataRole.UserRole))

    view.itemClicked.connect(use)
    enter_activates(view)
    view.itemActivated.connect(use)


def _add(view: QListWidget, text: str, data) -> None:
    item = QListWidgetItem(" ".join(text.split()))
    item.setToolTip(text)
    item.setData(Qt.ItemDataRole.UserRole, data)
    view.addItem(item)


class Problems(QWidget):
    """This object's findings of the last check."""

    chosen = Signal(object)  # checks.Finding

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel()
        self.title.setProperty("quiet", True)
        box.addWidget(self.title)
        self.list = _list("Problems from the last check")
        _on_use(self.list, self.chosen)
        box.addWidget(self.list)
        self.hide()

    def show_findings(self, findings: list, stale: bool) -> None:
        order = {"error": 0, "warning": 1, "info": 2}
        self.list.clear()
        for f in sorted(findings, key=lambda f: order.get(f.severity, 3)):
            _add(self.list, f"{f.severity} · {f.rule} {f.message}", f)
        self.title.setText(
            "Problems from the last check"
            + (" - out of date, edited since (F5)" if stale else "")
        )
        _fit(self.list)
        self.setVisible(bool(findings))


class UsedBy(QWidget):
    """What references the object; hidden while there is nothing to say."""

    chosen = Signal(object)  # refs.Target

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.title = QToolButton()
        self.title.setCheckable(True)
        self.title.setAutoRaise(True)
        self.title.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.title.clicked.connect(self._open)
        box.addWidget(self.title)
        self.note = QLabel(
            "Unused - nothing else in the tree references this (best effort: a literal "
            "{oid: ...} reference is not detected)."
        )
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.setProperty("quiet", True)
        box.addWidget(self.note)
        self.list = _list("Used by")
        _on_use(self.list, self.chosen)
        box.addWidget(self.list)
        self._asked = None
        self.hide()

    def load(self, root: Path, kind: str, key: str, generation: int) -> None:
        """Scan the tree off the GUI thread, unless this generation was asked already."""
        asked = (kind, key, generation)
        if asked == self._asked:
            return
        self._asked = asked

        def done(found: dict) -> None:
            if asked == self._asked:
                self.show_usages(found)

        # a hint: a file that can't be read is reported by its own tab
        background(
            self, lambda: usages.usages_for(root, kind, key), done, lambda _: None
        )

    def show_usages(self, found: dict) -> None:
        used = found["used_by"]
        self.list.clear()
        rows: dict[str, Target] = {}  # the first of places that read the same
        for u in used:
            place = f" · {u['row']}" if u["row"] else ""
            kind = tree.KIND_SPECS[u["kind"]].label
            rows.setdefault(
                f"{kind}: {u['label']}{place} ({u['field']})",
                Target(u["kind"], u["key"], u["path"]),
            )
        for text, target in rows.items():
            _add(self.list, text, target)
        names = list(dict.fromkeys(u["label"] for u in used))
        preview = ", ".join(" ".join(n.split()) for n in names[:4])
        self.title.setText(
            f"Used by {len(names)} object{'s' if len(names) != 1 else ''}: {preview}"
            + (", ..." if len(names) > 4 else "")
        )
        _fit(self.list)
        self.title.setChecked(len(rows) <= _ROWS)
        self._open(self.title.isChecked())
        self.title.setVisible(bool(used))
        self.note.setVisible(found["orphan"])
        self.setVisible(bool(used) or found["orphan"])

    def _open(self, opened: bool) -> None:
        arrow = Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow
        self.title.setArrowType(arrow)
        self.list.setVisible(opened and self.list.count() > 0)
