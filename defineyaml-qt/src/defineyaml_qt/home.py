"""The overview of an open tree: what's in it, and how bad it is."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QGridLayout, QScrollArea, QVBoxLayout, QWidget

from defineyaml import tree
from defineyaml_ui import usages
from defineyaml_ui.setup_tree import tree_label

from . import quips
from .cards import Card, Hero, section
from .theme import theme

FACES = {
    "study": "🧪",
    "standards": "📜",
    "documents": "📄",
    "datasets": "📦",
    "codelists": "🏷️",
    "methods": "⚗️",
    "comments": "💬",
    "whereclauses": "🔍",
    "valuelists": "🧩",
    "analysis_results": "📊",
}
_NOTES = {
    "study": "Name, protocol, the paperwork",
    "standards": "Whose rules we're breaking",
    "documents": "PDFs nobody will read",
    "datasets": "Where the numbers are buried",
    "codelists": "Approved words only",
    "methods": "How the sausage is made",
    "comments": "Excuses, but official",
    "whereclauses": "It depends. On what? On these",
    "valuelists": "Variables within variables. Inception",
    "analysis_results": "What it was all for",
}
_COLUMNS = 4


@cache
def _drawn(face: str) -> QIcon:
    """An emoji as an icon, in the system's emoji font."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    font = QFont()
    font.setPixelSize(24)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, face)
    painter.end()
    return QIcon(pixmap)


def face_icon(kind: str) -> QIcon:
    return _drawn(FACES[kind]) if theme.fun else QIcon()


class Home(QScrollArea):
    open_kind = Signal(str)
    check_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setAccessibleName("Overview")
        body = QWidget()
        self.setWidget(body)
        box = QVBoxLayout(body)
        box.setContentsMargins(28, 24, 28, 24)
        box.setSpacing(14)
        self.hero = Hero("🦝", "")
        box.addWidget(self.hero)
        self.heading = section("")
        box.addWidget(self.heading)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        box.addLayout(self.grid)
        box.addStretch()
        self.cards: dict[str, Card] = {}
        self.counts: dict[str, int] = {}
        self.unused = 0

    def load(self, root: Path, check: dict | None) -> None:
        info = tree_label(root)
        protocol = f" · {info['protocol']}" if info["protocol"] else ""
        self.hero.title.setText(f"{info['name']}{protocol}")
        self.hero.face.setText("🦝" if theme.fun else "")
        self.hero.line.setText(
            f"{quips.greeting()}\n{root}" if theme.fun else str(root)
        )
        self.heading.setText("THE EVIDENCE" if theme.fun else "Contents")
        while self.grid.count():
            card = self.grid.takeAt(0).widget()
            card.hide()
            card.deleteLater()
        self.cards.clear()
        self.unused = 0
        for i, spec in enumerate(tree.KIND_SPECS.values()):
            count = len(tree.list_items(root, spec.kind))
            self.counts[spec.kind] = count
            orphans = len(usages.orphan_keys(root, spec.kind)) if count else 0
            self.unused += orphans
            note = _NOTES[spec.kind] if theme.fun else ""
            if orphans:
                note = f"{orphans} unused" + (". Unloved." if theme.fun else "")
            number = "" if spec.singleton else str(count)
            card = Card(FACES[spec.kind], spec.label, note, number)
            card.clicked.connect(lambda _=False, k=spec.kind: self.open_kind.emit(k))
            self._place(i, card)
            self.cards[spec.kind] = card
        card = Card(*self._check_card(check))
        card.clicked.connect(lambda _=False: self.check_requested.emit())
        i = len(tree.KIND_SPECS)
        self.grid.addWidget(card, i // _COLUMNS, i % _COLUMNS, 1, -1)
        self.cards["check"] = card

    def _place(self, i: int, card: Card) -> None:
        self.grid.addWidget(card, i // _COLUMNS, i % _COLUMNS)

    def _check_card(self, check: dict | None) -> tuple[str, str, str, str]:
        if check is None:
            note = "Ignorance is bliss. F5 ends it." if theme.fun else "Run it with F5"
            return "🦡", "Not checked yet", note, ""
        errors, warnings = check["errors"], check["warnings"]
        note = f"{errors} error(s), {warnings} warning(s)"
        if check["stale"]:
            note += " - out of date"
        level = "🔥" * min(5, 1 + errors // 5) if errors else "🩹" if warnings else "✨"
        return level, "Last check", note, ""
