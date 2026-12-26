"""The standards actions of the main window: the browser, and making objects from a
standard. Mixed into MainWindow.
"""

from __future__ import annotations

import random

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QStyle

from defineyaml_editor import standard_scaffold

from . import quips
from .effects import toast
from .standards_dialogs import (
    ERRORS,
    AddVariablesDialog,
    NewCodelistDialog,
    NewDatasetDialog,
    StandardFileDialog,
)
from .standards_window import StandardsWindow


class StandardsActions:
    def init_standards(self) -> None:
        """Called once, after the menus and toolbar exist."""
        self.standards_window: StandardsWindow | None = None
        bar = self.menuBar()
        view = next(a for a in bar.actions() if a.text() == "&View")
        menu = bar.addMenu("&Standards")
        bar.insertMenu(view, menu)
        for text, slot, shortcut in (
            ("Standards and CT &browser", self.open_standards, "Ctrl+Shift+B"),
            ("New &dataset from a standard...", self.dataset_from_standard, None),
            ("New &codelists from a standard...", self.codelists_from_standard, None),
            ("Add &variables from standards...", self.add_variables_current, None),
        ):
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(lambda _=False, s=slot: s())
            action.setEnabled(False)
            menu.addAction(action)
            self.tree_actions.append(action)
        browser = menu.actions()[0]
        browser.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
        )
        self.faces[browser] = "📚 Standards"
        browser.setIconText("Standards")
        self.toolbar.addAction(browser)

    def open_standards(self) -> None:
        if self.standards_window is None:
            self.standards_window = StandardsWindow(self)
        self.standards_window.refresh()
        self.standards_window.show()
        self.standards_window.raise_()
        self.standards_window.activateWindow()

    def close_standards(self) -> None:
        """It belongs to the open tree."""
        if self.standards_window is not None:
            self.standards_window.close()
            self.standards_window.deleteLater()
            self.standards_window = None

    # -- new objects ----------------------------------------------------------------
    def dataset_from_standard(self) -> None:
        again = self.dataset_from_standard
        if self.vcs_busy() or self.commit_first(again):
            return
        if not self._all_saved("New dataset", again):
            return
        dialog = NewDatasetDialog(self.root, self)
        if not self.run_dialog(dialog) or self.vcs_busy():
            return
        standard, unit, name, key = dialog.chosen()
        result = self._standards_write(
            f"Create dataset {name} from {standard}",
            "Not created",
            lambda: standard_scaffold.create_dataset(
                self.root, standard, unit, name, key or None
            ),
        )
        if result is None:
            return
        self.tree_changed()
        self.open_object("datasets", result["key"])
        self.statusBar().showMessage(
            f"Created dataset {result['key']} with {result['variable_count']} "
            "variables. Fill in label and structure, then review the types.",
            12000,
        )
        toast(self, random.choice(quips.SAVED))

    def codelists_from_standard(self) -> None:
        again = self.codelists_from_standard
        if self.vcs_busy() or self.commit_first(again):
            return
        if not self._all_saved("New codelists", again):
            return
        dialog = NewCodelistDialog(self.root, self)
        if not self.run_dialog(dialog) or self.vcs_busy():
            return
        if dialog.missing:
            result = self._standards_write(
                "Add missing codelists",
                "Not created",
                lambda: standard_scaffold.create_missing_codelists(self.root),
            )
        else:
            standard, items = dialog.standard_name(), dialog.items()
            result = self._standards_write(
                f"Create codelists from {standard}",
                "Not created",
                lambda: standard_scaffold.create_codelists(self.root, standard, items),
            )
        if result is None:
            return
        for editor in list(self.editors.values()):
            self.reload_editor(editor)  # a link rewrites its source
        self.tree_changed()
        if result["created"]:
            self.open_object("codelists", result["created"][0])
        self._report_codelists(result)

    def _report_codelists(self, result: dict) -> None:
        linked = result.get("linked") or []
        parts = [f"Created {len(result['created'])} codelist(s)."]
        parts += [
            f"Linked {x['key']} to {x['source']}." for x in linked if "error" not in x
        ]
        problems = [f"Skipped {s['value']}: {s['reason']}" for s in result["skipped"]]
        problems += [
            f"Not linked {x['key']}: {x['error']}" for x in linked if "error" in x
        ]
        self.statusBar().showMessage(" ".join(parts), 12000)
        if problems:
            self.show_error("Some codelists need a look", "\n".join(parts + problems))

    def add_variables_current(self) -> None:
        editor = self.current()
        if editor is None or editor.document.kind != "datasets":
            self.statusBar().showMessage("Open a dataset first", 6000)
            return
        self.add_variables(editor)

    def add_variables(self, editor) -> None:
        """An edit of the tab, not a write: review, then save."""
        editor.commit_pending()
        old = editor.document.data.get("variables") or []
        if not isinstance(old, list):
            return
        existing = {v.get("name") for v in old if isinstance(v, dict)}
        dialog = AddVariablesDialog(self.root, existing, self)
        if not self.run_dialog(dialog):
            return
        new = dialog.chosen()
        if not new:
            return
        editor.edit_list(("variables",), [*old, *new])
        self.statusBar().showMessage(
            f"Added {len(new)} variable(s). Review types and codelists, then save.",
            12000,
        )

    # -- the standards file and folder ------------------------------------------------
    def standards_request(self, editor, what: str) -> None:
        if what == "variables":
            self.add_variables(editor)
        elif what == "create_folder":
            if self.create_standards_folder():
                editor.refresh()
        elif what == "add_standard":
            self.add_standard(editor)

    def add_standard(self, editor) -> None:
        editor.commit_pending()
        found = standard_scaffold.folder_status(self.root)
        if not found["exists"]:
            return
        dialog = StandardFileDialog(found["resolved"], self)
        if not self.run_dialog(dialog):
            return
        entries = editor.document.data.get("standards") or []
        editor.edit_list(("standards",), [*entries, dialog.entry()])

    def create_standards_folder(self) -> bool:
        if self.vcs_busy():
            return False
        return (
            self._standards_write(
                "Create the standards folder",
                "Not created",
                lambda: standard_scaffold.create_folder(self.root),
            )
            is not None
        )

    def set_standards_folder(self, folder: str) -> bool:
        if self.vcs_busy() or not self._all_saved("Change the standards folder"):
            return False
        result = self._standards_write(
            "Set the standards folder",
            "Not changed",
            lambda: standard_scaffold.set_folder(self.root, folder),
        )
        if result is None:
            return False
        for editor in list(self.editors.values()):
            self.reload_editor(editor)
        self.tree_changed()
        return True

    def save_ct_to_folder(self, standard: str, version: str) -> dict | None:
        # on disk already, so no network; a second or two for SDTM
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            return self._standards_write(
                f"Save {standard} CT {version} to the standards folder",
                "Not saved",
                lambda: standard_scaffold.save_nci_evs_ct(self.root, standard, version),
            )
        finally:
            QApplication.restoreOverrideCursor()

    def _standards_write(self, action: str, failed: str, work) -> dict | None:
        """One commit; None, and says why, if it failed."""
        try:
            with self.recorded(action):
                return work()
        except (*ERRORS, *self.failures) as exc:
            self.show_error(failed, str(exc))
            return None
