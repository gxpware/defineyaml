"""Findings of the last check, filterable by severity."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from defineyaml_editor.helpers import desktop_tips_for

from . import quips
from .checks import CheckResult
from .helper_strip import FACES as HELPERS
from .helper_strip import helpers_on
from .theme import theme
from .widgets import enter_activates

_ICONS = {
    "error": QStyle.StandardPixmap.SP_MessageBoxCritical,
    "warning": QStyle.StandardPixmap.SP_MessageBoxWarning,
    "info": QStyle.StandardPixmap.SP_MessageBoxInformation,
}
_FILTERS = {
    "All": ("error", "warning", "info"),
    "Errors": ("error",),
    "Warnings": ("warning",),
    "Info": ("info",),
}


class CheckPanel(QWidget):
    open_finding = Signal(object)  # checks.Finding
    changed = Signal()  # a new result, or the old one went stale

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result: CheckResult | None = None
        self.stale = False
        box = QVBoxLayout(self)
        box.setContentsMargins(4, 4, 4, 4)
        self.banner = QFrame()
        self.banner.setObjectName("verdict")
        top = QHBoxLayout(self.banner)
        top.setContentsMargins(12, 7, 12, 7)
        box.addWidget(self.banner)
        self.face = QLabel()
        self.face.setObjectName("verdictFace")
        top.addWidget(self.face)
        lines = QVBoxLayout()
        lines.setSpacing(1)
        top.addLayout(lines, 1)
        self.title = QLabel()
        self.title.setObjectName("verdictTitle")
        self.summary = QLabel("Not checked yet (F5)")
        self.summary.setWordWrap(True)
        self.tip = QLabel()
        self.tip.setWordWrap(True)
        for label in (self.title, self.summary, self.tip):
            lines.addWidget(label)
        self._verdict = ("", "")
        self.severity = QComboBox()
        self.severity.addItems(list(_FILTERS))
        self.severity.setAccessibleName("Severity filter")
        self.severity.currentTextChanged.connect(lambda _: self._fill())
        top.addWidget(self.severity)
        self.list = QTreeWidget()
        self.list.setAccessibleName("Check findings")
        self.list.setHeaderLabels(["Severity", "Rule", "Object", "Message"])
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        header = self.list.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(True)
        enter_activates(self.list)
        self.list.itemActivated.connect(self._activated)
        box.addWidget(self.list)

    def show_result(self, result: CheckResult | None) -> None:
        self.result, self.stale = result, False
        totals = self.totals()
        if totals is not None:
            self._verdict = quips.verdict(totals["errors"], totals["warnings"])
        self._fill()
        self.changed.emit()

    def mark_stale(self) -> None:
        if self.result is not None and not self.stale:
            self.stale = True
            self._summarise()
            self.changed.emit()

    def totals(self) -> dict | None:
        """What defineyaml_editor.helpers calls `check`."""
        if self.result is None:
            return None
        found = [f.severity for f in self.result.findings]
        return {
            "errors": found.count("error"),
            "warnings": found.count("warning"),
            "stale": self.stale,
            "build_error": any(f.rule == "build" for f in self.result.findings),
            "xsd_available": self.result.xsd_ran,
        }

    def _decorate(self) -> None:
        """The verdict line and helper tip: around the counts, never instead of them."""
        totals = self.totals()
        level = "none"
        if totals is not None:
            level = (
                "error"
                if totals["errors"]
                else "warning"
                if totals["warnings"]
                else "clean"
            )
        shown = theme.fun and totals is not None and not self.stale
        self.face.setText(self._verdict[0])
        self.title.setText(self._verdict[1])
        self.face.setVisible(shown)
        self.title.setVisible(shown)
        tips = desktop_tips_for({"kind": "check", "check": totals}) if totals else []
        self.tip.setVisible(
            bool(tips) and theme.fun and helpers_on() and not self.stale
        )
        if tips:
            self.tip.setText(f"{HELPERS[tips[0].who]} {tips[0].text}")
        if self.banner.property("level") != level:
            self.banner.setProperty("level", level)
            self.banner.style().unpolish(self.banner)
            self.banner.style().polish(self.banner)

    def refresh_look(self) -> None:
        self._decorate()

    def _summarise(self) -> None:
        self._decorate()
        if self.result is None:
            self.summary.setText("Not checked yet (F5)")
            return
        found = [f.severity for f in self.result.findings]
        text = (
            f"{found.count('error')} error(s), {found.count('warning')} warning(s), "
            f"{found.count('info')} info."
        )
        if not self.result.xsd_ran:
            text += " XSD validation did not run."
        if self.stale:
            text = "Out of date - edited since this check (F5). " + text
        self.summary.setText(text)

    def _fill(self) -> None:
        self.list.clear()
        self._summarise()
        if self.result is None:
            return
        wanted = _FILTERS[self.severity.currentText()]
        for finding in self.result.findings:
            if finding.severity not in wanted:
                continue
            where = f"{finding.kind}/{finding.key}" if finding.kind else ""
            if finding.variable:
                where += f" · {finding.variable}"
            item = QTreeWidgetItem(
                [
                    finding.severity,
                    finding.rule,
                    where,
                    " ".join(finding.message.split()),
                ]
            )
            if finding.severity in _ICONS:
                item.setIcon(0, self.style().standardIcon(_ICONS[finding.severity]))
            item.setToolTip(3, finding.message)
            item.setData(0, Qt.ItemDataRole.UserRole, finding)
            self.list.addTopLevelItem(item)

    def _activated(self, item: QTreeWidgetItem) -> None:
        self.open_finding.emit(item.data(0, Qt.ItemDataRole.UserRole))
