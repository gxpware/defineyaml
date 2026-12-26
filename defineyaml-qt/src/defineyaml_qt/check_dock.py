"""Findings of the last check, filterable by severity."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .checks import CheckResult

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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result: CheckResult | None = None
        self.stale = False
        box = QVBoxLayout(self)
        box.setContentsMargins(4, 4, 4, 4)
        top = QHBoxLayout()
        box.addLayout(top)
        self.summary = QLabel("Not checked yet (F5)")
        self.summary.setWordWrap(True)
        top.addWidget(self.summary, 1)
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
        self.list.itemActivated.connect(self._activated)
        box.addWidget(self.list)

    def show_result(self, result: CheckResult | None) -> None:
        self.result, self.stale = result, False
        self._fill()

    def mark_stale(self) -> None:
        if self.result is not None and not self.stale:
            self.stale = True
            self._summarise()

    def _summarise(self) -> None:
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
