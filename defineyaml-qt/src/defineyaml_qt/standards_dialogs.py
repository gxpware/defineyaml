"""Creating datasets, codelists and variables from a standard's CSV. The dialogs only
choose; `standards_actions.py` writes.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from defineyaml import tree
from defineyaml_editor import standard_scaffold
from defineyaml_editor.cdisc import local_standards, standard_csv

from . import operations
from .standards_model import RowsFilter, RowsModel, fit, table
from .standards_window import button, filter_box, quiet
from .tasks import background
from .widgets import ComboBox

ERRORS = (
    ValueError,
    OSError,
    tree.NotFoundError,
    local_standards.LocalStandardsError,
    standard_csv.StandardCsvError,
)


def _standards(root: Path, kind: str) -> list[dict]:
    return [
        s for s in standard_scaffold.standards_with_files(root) if s["kind"] == kind
    ]


def _none_attached(root: Path, what: str) -> str:
    if not standard_scaffold.folder_status(root)["exists"]:
        return (
            "This tree has no standards folder. Set one in Standards and CT browser, "
            "Local folder."
        )
    return (
        f"No standard has {what} CSV attached. Add one in the standards file "
        "(Add standard from local folder)."
    )


class _Dialog(QDialog):
    enter_accepts = False  # in a dialog with a filter, Enter must not create anything

    def __init__(self, title: str, ok: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.box = QVBoxLayout(self)
        self.problem = quiet()
        self.problem.setAccessibleName("Problem")
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText(ok)
        self.ok.setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def showEvent(self, event) -> None:
        super().showEvent(event)  # the button box has just made OK the default
        if not self.enter_accepts:
            for each in self.buttons.buttons():
                each.setAutoDefault(False)
                each.setDefault(False)

    def finish(self) -> None:
        self.box.addWidget(self.problem)
        self.box.addWidget(self.buttons)


class NewDatasetDialog(_Dialog):
    """Standard, domain or structure, name. The variables are all of the standard's."""

    enter_accepts = True

    def __init__(self, root: Path, parent=None):
        super().__init__("New dataset from a standard", "Create dataset", parent)
        self.root = root
        self.ok.setMinimumWidth(150)  # the default button is bold: else cut off
        self.resize(720, 540)
        form = QFormLayout()
        self.box.addLayout(form)
        self.standard = ComboBox()
        self.standard.setAccessibleName("Standard")
        for entry in _standards(root, "ig"):
            self.standard.addItem(f"{entry['name']} ({entry['file']})", entry["name"])
        form.addRow("Standard", self.standard)
        self.unit = ComboBox()
        self.unit.setAccessibleName("Dataset or structure")
        form.addRow("Dataset / structure", self.unit)
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. AE or ADAE")
        form.addRow("Dataset name", self.name)
        self.key = QLineEdit()
        self.key.setPlaceholderText("optional: defaults from the name")
        form.addRow("File name", self.key)
        self.variables = RowsModel(
            ["Variable", "Label", "Type", "Codelist", "Required"], self
        )
        self.view = table(self.variables, "Variables the dataset gets")
        self.box.addWidget(self.view, 1)
        self.count = quiet()
        self.box.addWidget(self.count)
        self.finish()
        if not self.standard.count():
            self.problem.setText(_none_attached(root, "an IG"))
        self.standard.currentIndexChanged.connect(lambda _: self._units())
        self.unit.currentIndexChanged.connect(lambda _: self._unit_chosen())
        self.name.textChanged.connect(lambda _: self._enable())
        self._units()

    def _units(self) -> None:
        self.unit.blockSignals(True)
        self.unit.clear()
        if self.standard.currentData():
            try:
                units = standard_scaffold.standard_units(
                    self.root, self.standard.currentData()
                )["units"]
            except ERRORS as exc:
                self.problem.setText(str(exc))
                units = []
            for unit in units:
                self.unit.addItem(
                    f"{unit['unit']} - {unit['variable_count']} variables", unit["unit"]
                )
        self.unit.setCurrentIndex(-1)
        self.unit.blockSignals(False)
        self._unit_chosen()

    def _unit_chosen(self) -> None:
        unit = self.unit.currentData()
        variables = []
        if unit:
            try:
                variables = standard_scaffold.standard_unit_variables(
                    self.root, self.standard.currentData(), unit
                )["variables"]
            except ERRORS as exc:
                self.problem.setText(str(exc))
            # a domain names its dataset; "BASIC DATA STRUCTURE" does not
            if not self.name.text().strip() and not any(c.isspace() for c in unit):
                self.name.setText(unit)
        self.variables.set_rows(
            (
                v["name"],
                v.get("label") or "",
                v.get("type") or "",
                v.get("codelist") or "",
                "yes" if v.get("mandatory") else "",
            )
            for v in variables
        )
        fit(self.view)
        self.count.setText(f"{len(variables)} variables" if unit else "")
        self._enable()

    def _enable(self) -> None:
        self.ok.setEnabled(
            bool(
                self.standard.currentData()
                and self.unit.currentData()
                and self.name.text().strip()
            )
        )

    def chosen(self) -> tuple[str, str, str, str]:
        return (
            self.standard.currentData(),
            self.unit.currentData(),
            self.name.text().strip(),
            self.key.text().strip(),
        )


class AddVariablesDialog(_Dialog):
    """Variables of any attached IG, to add to the open dataset."""

    def __init__(self, root: Path, existing: set[str], parent=None):
        super().__init__("Add variables from standards", "Add variables", parent)
        self.resize(900, 600)
        self.root, self.existing = root, existing
        self.rows: list[dict] = []
        bar = QHBoxLayout()
        self.box.addLayout(bar)
        self.standard = ComboBox()
        self.standard.setAccessibleName("Standard")
        self.standard.addItem("All standards", "")
        self.unit = ComboBox()
        self.unit.setAccessibleName("Dataset or structure")
        bar.addWidget(self.standard, 1)
        bar.addWidget(self.unit, 2)
        self.search = filter_box("Search name, label or description")
        self.box.addWidget(self.search)
        self.model = RowsModel(
            [
                "Variable",
                "Label",
                "Standard",
                "Dataset",
                "Codelist",
                "Role",
                "Required",
                "Description",
            ],
            self,
            checkable=True,
        )
        self.proxy = RowsFilter(self.model, self)
        self.proxy.accepts = self._accepts
        self.view = table(self.proxy, "Variables of the standards")
        self.box.addWidget(self.view, 1)
        picks = QHBoxLayout()
        self.box.addLayout(picks)
        picks.addWidget(button("Select all shown", lambda: self._all(True)))
        picks.addWidget(button("Deselect shown", lambda: self._all(False)))
        self.count = quiet()
        picks.addWidget(self.count, 1)
        self.box.addWidget(quiet("Variables already in this dataset are greyed out."))
        self.finish()
        self.standard.currentIndexChanged.connect(lambda _: self._units())
        self.unit.currentIndexChanged.connect(lambda _: self._filter())
        self.search.textChanged.connect(lambda _: self._filter())
        self.model.checks_changed.connect(self._counts)
        self._units()
        self.problem.setText("Reading the standards...")
        background(self, self._read, self._fill, self._failed)

    def _read(self) -> list[dict]:
        if not _standards(self.root, "ig"):
            return []
        return standard_scaffold.search_ig_variables(self.root, limit=10**6)[
            "variables"
        ]

    def _fill(self, rows: list[dict]) -> None:
        self.rows = rows
        self.problem.setText("" if rows else _none_attached(self.root, "an IG"))
        for name in dict.fromkeys(r["standard"] for r in rows):
            self.standard.addItem(name, name)
        here = {i for i, r in enumerate(rows) if r["name"] in self.existing}
        self.model.set_rows(
            (
                (
                    r["name"],
                    r["label"],
                    r["standard"],
                    r["unit"],
                    r.get("codelist") or "",
                    r.get("role") or "",
                    "yes" if r["mandatory"] else "",
                    r.get("description") or "",
                )
                for r in rows
            ),
            disabled=here,
        )
        fit(self.view)
        self._units()

    def _failed(self, exc) -> None:
        self.problem.setText(str(exc))

    def _units(self) -> None:
        keep = self.unit.currentData()
        standard = self.standard.currentData()
        names = sorted(
            {r["unit"] for r in self.rows if not standard or r["standard"] == standard}
        )
        self.unit.blockSignals(True)
        self.unit.clear()
        self.unit.addItem("All datasets / structures", "")
        for name in names:
            self.unit.addItem(name, name)
        self.unit.setCurrentIndex(max(self.unit.findData(keep), 0))
        self.unit.blockSignals(False)
        self._filter()

    def _accepts(self, row: int) -> bool:
        found = self.rows[row]
        return (self.standard.currentData() or found["standard"]) == found[
            "standard"
        ] and (self.unit.currentData() or found["unit"]) == found["unit"]

    def _filter(self) -> None:
        self.proxy.set_text(self.search.text())
        self._counts()

    def _all(self, on: bool) -> None:
        self.model.check(self.proxy.shown(), on)

    def _counts(self) -> None:
        picked = len(self.model.checked)
        self.count.setText(f"{self.proxy.rowCount()} shown, {picked} selected")
        self.ok.setEnabled(bool(picked))
        self.ok.setText(f"Add {picked} variable(s)" if picked else "Add variables")

    def chosen(self) -> list[dict]:
        out: dict[str, dict] = {}  # one of each name, whichever standard it is from
        for row in sorted(self.model.checked):
            out.setdefault(
                self.rows[row]["name"],
                operations.variable_from_standard(self.rows[row]),
            )
        return list(out.values())


class NewCodelistDialog(_Dialog):
    """Codelists of a CT export: rename, keep some terms, link a pair. Or all the
    referenced but missing ones at once (`missing`)."""

    def __init__(self, root: Path, parent=None):
        super().__init__("New codelists from a standard", "Create codelists", parent)
        self.root = root
        self.missing = False
        self.resize(900, 680)
        # value -> {name, codes: None = all, link, terms: None = not read yet}
        self.picked: dict[str, dict] = {}
        self.current = ""
        self.tree_names = [
            str(i.get("name") or i["label"]) for i in tree.list_items(root, "codelists")
        ]

        self.missing_button = button("", self._add_missing)
        self.unresolved = quiet()
        self.box.addWidget(self.missing_button)
        self.box.addWidget(self.unresolved)
        self.missing_button.hide()
        self.unresolved.hide()

        form = QFormLayout()
        self.box.addLayout(form)
        self.standard = ComboBox()
        self.standard.setAccessibleName("CT standard")
        form.addRow("CT standard", self.standard)

        self.model = RowsModel(
            ["Value", "Name", "Terms", "Extensible"], self, checkable=True
        )
        self.proxy = RowsFilter(self.model, self)
        self.search = filter_box(
            "Filter codelists by value or name", self.proxy.set_text
        )
        self.view = table(self.proxy, "Codelists of the standard")
        self.box.addWidget(self.search)

        self.chosen_list = QListWidget()
        self.chosen_list.setAccessibleName("Chosen codelists")
        self.chosen_list.currentRowChanged.connect(self._show_chosen)
        self.name = QLineEdit()
        self.name.setAccessibleName("Name of the new codelist")
        self.name.textEdited.connect(self._renamed)
        self.link = QCheckBox()
        self.link.toggled.connect(self._link_toggled)
        self.terms = RowsModel(["Code", "Decode"], self, checkable=True)
        self.term_view = table(self.terms, "Terms to keep")
        self.terms.checks_changed.connect(self._terms_checked)
        self.kept = quiet()
        self.all_button = button("All", lambda: self._all_terms(True))
        self.none_button = button("None", lambda: self._all_terms(False))

        config = QWidget()
        column = QVBoxLayout(config)
        column.setContentsMargins(0, 0, 0, 0)
        name_row = QHBoxLayout()
        label = QLabel("Na&me")
        label.setBuddy(self.name)
        name_row.addWidget(label)
        name_row.addWidget(self.name, 1)
        column.addLayout(name_row)
        column.addWidget(self.link)
        counts = QHBoxLayout()
        counts.addWidget(self.kept, 1)
        counts.addWidget(self.all_button)
        counts.addWidget(self.none_button)
        column.addLayout(counts)
        column.addWidget(self.term_view, 1)
        self.config = config
        lower = QSplitter()
        lower.setChildrenCollapsible(False)
        lower.addWidget(self.chosen_list)
        lower.addWidget(config)
        lower.setSizes([220, 640])
        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.addWidget(self.view)
        split.addWidget(lower)
        split.setSizes([260, 270])
        self.box.addWidget(split, 1)
        self.finish()
        self.values: list[str] = []
        self.standard.currentIndexChanged.connect(lambda _: self._load())
        self.model.checks_changed.connect(self._checked)
        self._checked()
        # reading full CT files takes a second or two: show the dialog meanwhile
        self.problem.setText("Reading the CT files...")
        background(self, self._read_tree, self._tree_read, self._failed)

    def _read_tree(self) -> tuple[list[dict], list[dict]]:
        return (
            _standards(self.root, "ct"),
            standard_scaffold.missing_referenced_codelists(self.root)["missing"],
        )

    def _tree_read(self, found) -> None:
        entries, missing = found
        self.problem.setText("" if entries else _none_attached(self.root, "a CT"))
        self._show_missing(missing)
        for entry in entries:
            self.standard.addItem(entry["name"], entry)

    def _failed(self, exc) -> None:
        self.problem.setText(str(exc))

    def _show_missing(self, missing: list[dict]) -> None:
        usable = [m for m in missing if m["standard"]]
        other = [m["ref"] for m in missing if not m["standard"]]
        if usable:
            self.missing_button.setText(
                f"Add {len(usable)} referenced but missing codelist(s)"
            )
            self.missing_button.setToolTip(", ".join(m["ref"] for m in usable))
            self.missing_button.show()
        if other:
            self.unresolved.setText(
                f"Referenced, missing and not in any attached CT: {', '.join(other)}"
            )
            self.unresolved.show()

    def _add_missing(self) -> None:
        self.missing = True
        self.accept()

    def _load(self) -> None:
        entry = self.standard.currentData()
        self._show([])
        if not entry:
            return

        def read() -> list[dict]:
            return standard_csv.list_codelists(
                standard_scaffold.resolve_folder(self.root),
                entry["file"],
                limit=10**6,
                cache_root=self.root,
            )

        def done(codelists) -> None:
            if entry == self.standard.currentData():
                self._show(codelists)

        background(self, read, done, self._failed)

    def _show(self, codelists: list[dict]) -> None:
        self.picked.clear()
        self.values = [c["value"] for c in codelists]
        self.model.set_rows(
            (
                c["value"],
                c["label"],
                str(c["term_count"]),
                "yes" if c["extensible"] else "",
            )
            for c in codelists
        )
        fit(self.view)
        self._checked()

    def _checked(self) -> None:
        values = [self.values[i] for i in sorted(self.model.checked)]
        for value in list(self.picked):
            if value not in values:
                del self.picked[value]
        for value in values:
            self.picked.setdefault(
                value, {"name": value, "codes": None, "link": True, "terms": None}
            )
        previous = self.current
        self.chosen_list.blockSignals(True)
        self.chosen_list.clear()
        for value in self.picked:
            item = QListWidgetItem(value)
            item.setData(Qt.ItemDataRole.UserRole, value)
            self.chosen_list.addItem(item)
        self.chosen_list.blockSignals(False)
        new = [v for v in self.picked if v != previous]
        keep = previous if previous in self.picked else (new[-1] if new else "")
        row = list(self.picked).index(keep) if keep else -1
        self.chosen_list.setCurrentRow(row)
        self._show_chosen(row)
        count = len(self.picked)
        self.ok.setEnabled(bool(count))
        self.ok.setText(f"Create {count} codelist(s)" if count else "Create codelists")

    def _partner(self, value: str) -> str:
        others = [e["name"] for v, e in self.picked.items() if v != value]
        return operations.paired_source(
            self.picked[value]["name"], others + self.tree_names
        )

    def _show_chosen(self, row: int) -> None:
        item = self.chosen_list.item(row)
        self.current = item.data(Qt.ItemDataRole.UserRole) if item else ""
        self.config.setEnabled(bool(item))
        if not item:
            self.name.clear()
            self.link.hide()
            self.terms.set_rows([])
            self.kept.setText("Tick codelists above to rename them or pick terms.")
            return
        entry = self.picked[self.current]
        if entry["terms"] is None:
            try:
                entry["terms"] = standard_scaffold.ct_codelist_terms(
                    self.root, self.standard.currentData()["name"], self.current
                )["terms"]
            except ERRORS as exc:
                self.problem.setText(str(exc))
                entry["terms"] = []
        self.name.setText(entry["name"])
        codes = entry["codes"]
        self.terms.set_rows(
            ((t["code"], t.get("decode") or "") for t in entry["terms"]),
            checked=(
                i
                for i, t in enumerate(entry["terms"])
                if codes is None or t["code"] in codes
            ),
        )
        fit(self.term_view)
        self._show_link()

    def _show_link(self) -> None:
        entry = self.picked[self.current]
        partner = self._partner(self.current)
        self.link.blockSignals(True)
        self.link.setVisible(bool(partner))
        self.link.setText(
            f"Link to {partner}: the values are its decodes, kept in one place"
        )
        self.link.setChecked(entry["link"])
        self.link.blockSignals(False)
        linked = bool(partner) and entry["link"]
        for widget in (self.term_view, self.all_button, self.none_button):
            widget.setEnabled(not linked)
        kept = len(self.terms.checked)
        self.kept.setText(
            f"Terms follow {partner}."
            if linked
            else f"{kept} of {len(entry['terms'])} terms kept"
        )

    def _renamed(self, text: str) -> None:
        if self.current:
            self.picked[self.current]["name"] = text
            self._show_link()

    def _link_toggled(self, on: bool) -> None:
        self.picked[self.current]["link"] = on
        self._show_link()

    def _all_terms(self, on: bool) -> None:
        self.terms.check(range(len(self.terms.rows)), on)

    def _terms_checked(self) -> None:
        if not self.current:
            return
        entry = self.picked[self.current]
        terms = entry["terms"]
        checked = self.terms.checked
        entry["codes"] = (
            None if len(checked) == len(terms) else {terms[i]["code"] for i in checked}
        )
        self._show_link()

    def standard_name(self) -> str:
        return self.standard.currentData()["name"]

    def items(self) -> list[dict]:
        """What `standard_scaffold.create_codelists` takes."""
        out = []
        for value, entry in self.picked.items():
            item = {"value": value, "name": entry["name"].strip() or value}
            partner = self._partner(value)
            if partner and entry["link"]:
                item["link_to"] = partner
            elif entry["codes"] is not None:
                item["codes"] = [
                    t["code"] for t in entry["terms"] if t["code"] in entry["codes"]
                ]
            out.append(item)
        return out

    def accept(self) -> None:
        empty = [v for v, e in self.picked.items() if e["codes"] == set()]
        if empty and not self.missing:
            # no terms kept would read as "all terms" further down
            self.problem.setText(f"No terms kept: {', '.join(empty)}")
            return
        super().accept()


class StandardFileDialog(_Dialog):
    """A file of the standards folder, to add as a standards.yaml entry."""

    def __init__(self, folder: str, parent=None):
        super().__init__("Add standard from local folder", "Add", parent)
        self.resize(520, 130)
        self.files: list[dict] = []
        self.file = ComboBox()
        self.file.setAccessibleName("File of the standards folder")
        try:
            listing = local_standards.list_files(folder)["categories"]
        except ERRORS as exc:
            self.problem.setText(str(exc))
            listing = []
        for group in listing:
            for file in group["files"]:
                self.files.append(file)
                self.file.addItem(file["path"])
        form = QFormLayout()
        self.box.addLayout(form)
        form.addRow("File", self.file)
        self.finish()
        self.ok.setEnabled(bool(self.files))
        if not self.files and not self.problem.text():
            self.problem.setText("No CSV files in the standards folder.")

    def entry(self) -> dict:
        return operations.standard_entry(self.files[self.file.currentIndex()])
