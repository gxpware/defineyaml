"""The Standards & CT browser: NCI EVS terminology and the tree's folder of CDISC CSV
exports (defineyaml-ui/LOCALCT.md). Reading is the web editor's `cdisc` package; only
"Save to standards folder", "Create this folder" and "Change folder" write anything,
through the main window.

The network is used only by "List releases" and "Download", off the GUI thread.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from defineyaml_editor import standard_scaffold
from defineyaml_editor.cdisc import csv_db, local_standards, nci_evs

from .standards_model import RowsFilter, RowsModel, fit, table
from .tasks import background
from .theme import theme
from .widgets import ComboBox, enter_activates

SEARCH_LIMIT = 500


def button(text: str, slot, tip: str = "") -> QPushButton:
    out = QPushButton(text)
    out.setAutoDefault(False)  # Enter in a filter must not press it
    out.clicked.connect(lambda _=False: slot())
    out.setToolTip(tip)
    return out


def filter_box(name: str, slot=None) -> QLineEdit:
    edit = QLineEdit()
    edit.setPlaceholderText(name)
    edit.setAccessibleName(name)
    edit.setClearButtonEnabled(True)
    if slot:
        edit.textChanged.connect(slot)
    return edit


def quiet(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setProperty("quiet", True)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _column(*items) -> QWidget:
    widget = QWidget()
    box = QVBoxLayout(widget)
    box.setContentsMargins(0, 0, 0, 0)
    for item in items:
        box.addWidget(item, 1 if isinstance(item, (QSplitter, QTreeWidget)) else 0)
    return widget


class CtTab(QWidget):
    """NCI EVS releases: what is on disk, and on request what there is to download."""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.listed: dict[str, list[dict]] = {}  # standard -> releases at NCI EVS
        self.codelists: list[dict] = []
        self.terms_cache: dict[tuple, dict] = {}
        self.loaded: tuple | None = None  # (standard, version) in the list
        self._job = 0  # only the latest answer is shown

        box = QVBoxLayout(self)
        bar = QHBoxLayout()
        box.addLayout(bar)
        self.standard = ComboBox()
        self.standard.addItems(list(nci_evs.STANDARDS))
        self.standard.setAccessibleName("Terminology standard")
        self.standard.activated.connect(lambda _: self._standard_changed())
        bar.addWidget(self.standard)
        self.release = ComboBox()
        self.release.setAccessibleName("Release")
        self.release.setMinimumWidth(230)
        self.release.activated.connect(lambda _: self._picked())
        bar.addWidget(self.release)
        self.list_button = button(
            "List releases", self.list_releases, "Ask NCI EVS what there is"
        )
        bar.addWidget(self.list_button)
        self.download_button = button(
            "Download", self.download, "Fetch once from NCI EVS; then cached"
        )
        bar.addWidget(self.download_button)
        bar.addStretch(1)
        self.save_button = button("Save to standards folder", self.save_to_folder)
        bar.addWidget(self.save_button)
        self.status = quiet()
        self.status.setAccessibleName("Terminology status")
        box.addWidget(self.status)

        self.model = RowsModel(["Value", "Name", "C-code", "Ext."], self)
        self.proxy = RowsFilter(self.model, self, ranked=True)
        self.filter = filter_box("Filter by value, name or C-code", self._filter)
        self.filter.returnPressed.connect(self._open_first)
        self.view = table(self.proxy, "Codelists")
        self.view.selectionModel().currentRowChanged.connect(self._codelist_chosen)
        self.count = quiet()

        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.heading.setWordWrap(True)
        self.heading.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.terms = RowsModel(
            ["Code", "Preferred term", "Synonyms", "C-code", "Definition"], self
        )
        self.term_proxy = RowsFilter(self.terms, self)
        self.term_filter = filter_box("Filter terms", self._filter_terms)
        self.term_view = table(self.term_proxy, "Terms")
        self.term_view.selectionModel().currentRowChanged.connect(self._term_chosen)
        self.term_count = quiet()
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName("Selected term")
        self.detail.setTabChangesFocus(True)
        self.detail.setMaximumHeight(110)

        split = QSplitter()
        split.setChildrenCollapsible(False)
        left = QSplitter(Qt.Orientation.Vertical)
        left.addWidget(self.view)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.term_view)
        split.addWidget(_column(self.filter, left, self.count))
        split.addWidget(
            _column(self.heading, self.term_filter, right, self.term_count, self.detail)
        )
        split.setSizes([430, 620])
        box.addWidget(split, 1)

    # -- releases -----------------------------------------------------------------
    def refresh(self) -> None:
        """What is on disk, and whether there is a folder to save into. No network."""
        version = self.release.currentData()
        self._fill_releases(version)
        if self.release.currentData() and self.loaded != self._current():
            self.load()
        self._update()

    def _current(self) -> tuple[str, str | None]:
        return self.standard.currentText(), self.release.currentData()

    def _fill_releases(self, keep: str | None = None) -> None:
        standard = self.standard.currentText()
        local = nci_evs.downloaded_versions(standard)
        self.release.clear()
        for version in local:
            self.release.addItem(f"{version}  (on disk)", version)
        for entry in self.listed.get(standard, []):
            if entry["version"] not in local:
                size = entry.get("size")
                text = f"  ·  {size / 1e6:.1f} MB" if size else ""
                self.release.addItem(entry["version"] + text, entry["version"])
        found = self.release.findData(keep)
        self.release.setCurrentIndex(max(found, 0))

    def _standard_changed(self) -> None:
        self.filter.clear()
        self._job += 1
        self._fill_releases()
        self._show_codelists([])
        self.loaded = None
        self.status.clear()
        if self._on_disk():
            self.load()
        self._update()

    def _on_disk(self) -> bool:
        standard, version = self._current()
        return version in nci_evs.downloaded_versions(standard)

    def _picked(self) -> None:
        self._job += 1
        self.status.clear()
        if self._on_disk():
            self.load()
        else:
            self._show_codelists([])
            self.loaded = None
            self.status.setText("Not on disk yet. Press Download to fetch it.")
        self._update()

    def _update(self) -> None:
        on_disk = self._on_disk()
        self.download_button.setEnabled(
            bool(self.release.currentData()) and not on_disk
        )
        folder = standard_scaffold.folder_status(self.window_.root)
        self.save_button.setEnabled(on_disk and folder["exists"])
        self.save_button.setToolTip(
            f"Write it as a CT CSV into {folder['resolved']}"
            if folder["exists"]
            else "No standards folder for this tree"
        )
        if not self.release.count():
            self.status.setText("Nothing on disk. Press List releases to see NCI EVS.")

    def _run(self, work, done) -> None:
        self._job += 1
        job = self._job

        def answer(result) -> None:
            if job == self._job:
                done(result)

        def failed(exc) -> None:
            self.list_button.setEnabled(True)
            self._update()
            if job == self._job:
                self.status.setText(str(exc))  # after _update: the error stays

        background(self, work, answer, failed)

    def list_releases(self) -> None:
        standard = self.standard.currentText()
        self.status.setText(f"Listing {standard} releases...")
        self.list_button.setEnabled(False)

        def done(releases) -> None:
            self.list_button.setEnabled(True)
            self.listed[standard] = releases
            self._fill_releases(self.release.currentData())
            self.status.setText(
                f"{len(releases)} {standard} releases at NCI EVS; "
                f"newest {releases[0]['version']}."
                if releases
                else f"NCI EVS lists no {standard} releases."
            )
            self._update()

        self._run(lambda: nci_evs.list_available_versions(standard, force=True), done)

    def download(self) -> None:
        standard, version = self._current()
        self.status.setText(f"Downloading {standard} {version}...")
        self.download_button.setEnabled(False)

        def done(_) -> None:
            self._fill_releases(version)
            self.load()
            self._update()

        self._run(lambda: nci_evs.ensure_downloaded(standard, version), done)

    def load(self) -> None:
        standard, version = self._current()
        self.status.setText(f"Loading {standard} {version}...")

        def done(codelists) -> None:
            self.loaded = (standard, version)
            self._show_codelists(codelists)
            self.status.setText(f"{standard} {version}")

        self._run(lambda: nci_evs.list_codelists(standard, version), done)

    # -- codelists and terms ----------------------------------------------------------
    def _show_codelists(self, codelists: list[dict]) -> None:
        self.codelists = codelists
        self.model.set_rows(
            (
                c.get("submission_value") or "",
                c.get("name") or "",
                c.get("nci_code") or "",
                "yes" if c.get("extensible") else "",
            )
            for c in codelists
        )
        self.proxy.refilter()
        fit(self.view)
        self.view.setColumnWidth(1, min(self.view.columnWidth(1), 200))
        self._show_terms(None)
        self._counts()

    def _counts(self) -> None:
        total, shown = self.model.rowCount(), self.proxy.rowCount()
        self.count.setText(
            f"{shown} of {total} codelists" if shown != total else f"{total} codelists"
        )
        total, shown = self.terms.rowCount(), self.term_proxy.rowCount()
        self.term_count.setText(
            f"{shown} of {total} terms" if shown != total else f"{total} terms"
        )

    def _filter(self, text: str) -> None:
        self.proxy.set_text(text)
        self._counts()

    def _filter_terms(self, text: str) -> None:
        self.term_proxy.set_text(text)
        self._counts()

    def _open_first(self) -> None:
        if self.proxy.rowCount():
            self.view.selectRow(0)
            self.view.setFocus()

    def _codelist_chosen(self, current, _previous) -> None:
        if not current.isValid() or self.loaded is None:
            return
        standard, version = self.loaded
        codelist = self.codelists[self.proxy.mapToSource(current).row()]
        key = (standard, version, codelist["oid"])
        if key in self.terms_cache:
            self._job += 1
            self._show_terms(self.terms_cache[key], codelist)
            return
        self._show_terms(None)
        self.heading.setText("Loading terms...")

        def done(result) -> None:
            self.terms_cache[key] = result
            self._show_terms(result, codelist)
            self.status.setText(f"{standard} {version}")

        self._run(
            lambda: nci_evs.get_codelist_terms(standard, version, codelist["oid"]),
            done,
        )

    def _show_terms(self, result: dict | None, codelist: dict | None = None) -> None:
        terms = result["terms"] if result else []
        self.terms.set_rows(
            (
                t.get("code") or "",
                t.get("decode") or t.get("preferred_term") or "",
                t.get("synonym") or "",
                t.get("nci_code") or "",
                t.get("definition") or "",
            )
            for t in terms
        )
        fit(self.term_view)
        self.detail.clear()
        if result:
            facts = [
                codelist.get("nci_code"),
                "Extensible" if result.get("extensible") else "Not extensible",
                codelist.get("data_type"),
            ]
            self.heading.setText(
                f"{codelist.get('submission_value') or codelist['oid']}  -  "
                f"{result.get('name') or ''}\n" + "  ·  ".join(f for f in facts if f)
            )
        else:
            self.heading.setText("Pick a codelist." if self.codelists else "")
        self._counts()

    def _term_chosen(self, current, _previous) -> None:
        if current.isValid():
            row = self.terms.rows[self.term_proxy.mapToSource(current).row()]
            self.detail.setPlainText(_fields(self.terms.headers, row))

    # -- writing --------------------------------------------------------------------
    def save_to_folder(self) -> None:
        if self.window_.run_after(self.save_to_folder):
            return
        if self.loaded is None or self.window_.vcs_busy():
            return
        result = self.window_.save_ct_to_folder(*self.loaded)
        if result:
            verb = "Overwrote" if result["existed"] else "Saved"
            self.status.setText(f"{verb} {result['path']} in the standards folder.")


def _fields(headers, row) -> str:
    return "\n".join(f"{h}: {v}" for h, v in zip(headers, row) if v)


class FolderTab(QWidget):
    """The CSV exports in the tree's standards_folder."""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.folder: dict = {}
        self.path = ""  # the open file
        self.hits: list[dict] = []  # search results, when they are on show
        self._job = 0

        box = QVBoxLayout(self)
        bar = QHBoxLayout()
        box.addLayout(bar)
        self.status = quiet()
        self.status.setAccessibleName("Standards folder")
        bar.addWidget(self.status, 1)
        self.create_button = button("Create this folder", self.create_folder)
        self.change_button = button("Change folder...", self.change_folder)
        bar.addWidget(self.create_button)
        bar.addWidget(self.change_button)
        self.search = filter_box("Search every CSV, then press Enter")
        self.search.returnPressed.connect(self.run_search)
        self.search.textChanged.connect(self._search_cleared)
        box.addWidget(self.search)

        self.file_filter = filter_box("Filter files", self._filter_files)
        self.files = QTreeWidget()
        self.files.setHeaderHidden(True)
        self.files.setAccessibleName("Files")
        self.files.currentItemChanged.connect(self._file_chosen)

        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.heading.setWordWrap(True)
        self.raw_button = button(
            "Open CSV", self.open_raw, "In the program for CSV files"
        )
        head = QHBoxLayout()
        head.addWidget(self.heading, 1)
        head.addWidget(self.raw_button)
        self.model = RowsModel([], self)
        self.proxy = RowsFilter(self.model, self)
        self.row_filter = filter_box("Filter rows (any column)")
        # a long file: not on every letter
        self.pause = QTimer(self)
        self.pause.setSingleShot(True)
        self.pause.setInterval(150)
        self.pause.timeout.connect(self.filter_rows)
        self.row_filter.textChanged.connect(lambda _: self.pause.start())
        self.view = table(self.proxy, "Rows")
        self.view.selectionModel().currentRowChanged.connect(self._row_chosen)
        enter_activates(self.view)
        self.view.activated.connect(self._row_activated)
        self.count = quiet()
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName("Selected row")
        self.detail.setTabChangesFocus(True)

        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(head)
        column.addWidget(self.row_filter)
        rows = QSplitter(Qt.Orientation.Vertical)
        rows.setChildrenCollapsible(False)
        rows.addWidget(self.view)
        rows.addWidget(self.detail)
        rows.setSizes([380, 130])
        column.addWidget(rows, 1)
        column.addWidget(self.count)
        split = QSplitter()
        split.setChildrenCollapsible(False)
        split.addWidget(_column(self.file_filter, self.files))
        split.addWidget(right)
        split.setSizes([290, 760])
        box.addWidget(split, 1)

    # -- the folder -------------------------------------------------------------------
    def refresh(self) -> None:
        root = self.window_.root
        self.folder = standard_scaffold.folder_status(root)
        exists = self.folder["exists"]
        if exists:
            self.status.setText(self.folder["resolved"])
        elif self.folder["folder"]:
            self.status.setText(f"⚠ {self.folder['error']}")
        else:
            self.status.setText(
                "No standards folder set. Choose the folder of CDISC CSV exports "
                "for this tree (standards_folder in standards.yaml)."
            )
        self.create_button.setVisible(self.folder["creatable"])
        for widget in (self.search, self.file_filter, self.row_filter):
            widget.setEnabled(exists)
        self._list_files()

    def _list_files(self) -> None:
        self.files.blockSignals(True)
        self.files.clear()
        groups = []
        if self.folder["exists"]:
            try:
                groups = local_standards.list_files(self.folder["resolved"])[
                    "categories"
                ]
            except (local_standards.LocalStandardsError, OSError) as exc:
                self.status.setText(str(exc))
        current = None
        for group in groups:
            top = QTreeWidgetItem(self.files, [group["category"] or "(top level)"])
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            for file in group["files"]:
                item = QTreeWidgetItem(top, [Path(file["name"]).stem])
                item.setData(0, Qt.ItemDataRole.UserRole, file["path"])
                item.setToolTip(0, f"{file['path']}\n{(file['size'] or 0) // 1024} KB")
                if file["path"] == self.path:
                    current = item
        self.files.expandAll()
        if current:
            self.files.setCurrentItem(current)
        self.files.blockSignals(False)
        self._filter_files(self.file_filter.text())
        if current is None:
            self.path = ""
            total = sum(len(g["files"]) for g in groups)
            self._show([], [])
            self.heading.setText(
                f"{total} CSV files. Pick one, or search them all above."
                if total
                else ("No CSV files in this folder yet." + _joke())
                if self.folder["exists"]
                else ""
            )
        self.raw_button.setEnabled(bool(self.path))

    def _filter_files(self, text: str) -> None:
        needle = text.strip().lower()
        for i in range(self.files.topLevelItemCount()):
            top = self.files.topLevelItem(i)
            shown = 0
            for j in range(top.childCount()):
                child = top.child(j)
                hit = needle in child.data(0, Qt.ItemDataRole.UserRole).lower()
                child.setHidden(not hit)
                shown += hit
            top.setHidden(not shown)

    def create_folder(self) -> None:
        if self.window_.run_after(self.create_folder):
            return
        if self.window_.create_standards_folder():
            self.refresh()

    def change_folder(self) -> None:
        start = self.folder.get("resolved") or str(self.window_.root)
        chosen = QFileDialog.getExistingDirectory(self, "Standards folder", start)
        if chosen:
            self.use_folder(chosen)

    def use_folder(self, chosen: str) -> None:
        if self.window_.run_after(lambda: self.use_folder(chosen)):
            return
        if self.window_.set_standards_folder(chosen):
            self.path = ""
            self.window().refresh()

    # -- rows ---------------------------------------------------------------------
    def _file_chosen(self, current, _previous) -> None:
        path = current.data(0, Qt.ItemDataRole.UserRole) if current else None
        if path:
            self.open_file(path)

    def open_file(self, path: str, needle: str = "") -> None:
        self.path = path
        self._job += 1
        job = self._job
        folder = self.folder["resolved"]
        self.heading.setText(f"Reading {path}...")
        self.raw_button.setEnabled(True)
        self._show([], [])

        def done(result) -> None:
            if job != self._job:
                return
            columns, rows = result
            self.heading.setText(path)
            self.row_filter.setText(needle)
            self.pause.stop()
            self.proxy.set_text(needle)
            self._show(columns, [[row[c] for c in columns] for row in rows])

        def failed(exc) -> None:
            if job == self._job:
                self.heading.setText(str(exc))

        # not csv_db: filling its cache takes seconds for a full CT file
        background(self, lambda: local_standards.rows(folder, path), done, failed)

    def _show(self, columns, rows, hits=()) -> None:
        self.hits = list(hits)
        self.model.set_rows(rows, columns)
        fit(self.view)
        self.detail.clear()
        self._counts()

    def _counts(self) -> None:
        total, shown = self.model.rowCount(), self.proxy.rowCount()
        self.count.setText(
            f"{shown} of {total} rows" if shown != total else f"{total} rows"
        )

    def filter_rows(self) -> None:
        self.pause.stop()
        self.proxy.set_text(self.row_filter.text())
        self._counts()

    def _row_chosen(self, current, _previous) -> None:
        if not current.isValid():
            return
        row = self.proxy.mapToSource(current).row()
        if self.hits:
            hit = self.hits[row]
            text = _fields(["File", *hit["row"]], [hit["file"], *hit["row"].values()])
        else:
            text = _fields(self.model.headers, self.model.rows[row])
        self.detail.setPlainText(text)

    def run_search(self) -> None:
        needle = self.search.text().strip()
        if len(needle) < 2:
            self.heading.setText("Type at least 2 characters.")
            return
        self._job += 1
        job = self._job
        root, folder = self.window_.root, self.folder["resolved"]
        self.path = ""
        self.files.setCurrentItem(None)
        self.raw_button.setEnabled(False)
        self.heading.setText(f"Searching for {needle!r}...")

        def done(result) -> None:
            if job != self._job:
                return
            matches = result["matches"]
            more = "+" if result["truncated"] else ""
            self.heading.setText(
                f"{needle!r}: {len(matches)}{more} rows in {result['files_scanned']} "
                "files searched. Enter on a row opens its file."
            )
            self.row_filter.clear()
            self.pause.stop()
            self.proxy.set_text("")
            self._show(
                ["File", "Row"],
                [
                    [m["file"], "  ·  ".join(v for v in m["row"].values() if v)]
                    for m in matches
                ],
                matches,
            )

        def failed(exc) -> None:
            if job == self._job:
                self.heading.setText(str(exc))

        background(
            self,
            lambda: csv_db.search(root, folder, needle, limit=SEARCH_LIMIT),
            done,
            failed,
        )

    def _search_cleared(self, text: str) -> None:
        if not text and self.hits:
            self._job += 1
            self.path = ""
            self._list_files()

    def _row_activated(self, index) -> None:
        if not self.hits:
            return
        file = self.hits[self.proxy.mapToSource(index).row()]["file"]
        needle = self.search.text().strip()
        for i in range(self.files.topLevelItemCount()):
            top = self.files.topLevelItem(i)
            for j in range(top.childCount()):
                if top.child(j).data(0, Qt.ItemDataRole.UserRole) == file:
                    self.files.blockSignals(True)
                    self.files.setCurrentItem(top.child(j))
                    self.files.blockSignals(False)
        self.open_file(file, needle)

    def open_raw(self) -> None:
        try:
            target = local_standards.raw_path(self.folder["resolved"], self.path)
        except (local_standards.LocalStandardsError, OSError) as exc:
            self.heading.setText(str(exc))
            return
        self.window_.open_url(target)


def _joke() -> str:
    return " The shelves are bare. 🦝" if theme.fun else ""


class StandardsWindow(QDialog):
    """A window of its own beside the editor, for the tree that is open."""

    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Standards & CT browser")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1100, 700)
        box = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)  # document mode draws a white line
        self.ct = CtTab(window)
        self.folder = FolderTab(window)
        self.tabs.addTab(self.ct, "Controlled Terminology")
        self.tabs.addTab(self.folder, "Local folder")
        box.addWidget(self.tabs)

    def refresh(self) -> None:
        self.folder.refresh()
        self.ct.refresh()
