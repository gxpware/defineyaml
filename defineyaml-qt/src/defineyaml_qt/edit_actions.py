"""The actions that change the shape of objects: codelist content and links, copying
variables, dataset order. Mixed into MainWindow.
"""

from __future__ import annotations

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDialog

from defineyaml import tree
from defineyaml_editor import codelist_links, copy_variables

from . import operations
from .dialogs import CopyDialog, LinkDialog
from .watch import WatchActions


class EditActions(WatchActions):
    def init_editing(self) -> None:
        """Called once, after the menus exist."""
        self.init_watcher()
        self.sidebar.tree.order_requested.connect(self.set_dataset_order)
        edit = next(a.menu() for a in self.menuBar().actions() if a.text() == "&Edit")
        edit.addSeparator()
        for text, step, shortcut in (
            ("Move dataset &up", -1, "Ctrl+Shift+Up"),
            ("Move dataset do&wn", 1, "Ctrl+Shift+Down"),
        ):
            action = QAction(text, self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(lambda _=False, s=step: self.move_dataset(s))
            edit.addAction(action)
            self.tree_actions.append(action)
            self.sidebar.menu_actions.append(action)

    def connect_editor(self, editor) -> None:
        editor.reload_requested.connect(self.reload_from_banner)
        editor.kind_requested.connect(self.change_codelist_kind)
        editor.link_requested.connect(self.link_codelist)
        editor.unlink_requested.connect(self.unlink_codelist)
        editor.copy_requested.connect(self.copy_variables_into)
        editor.standards_requested.connect(self.standards_request)
        self.watch_files()

    # -- codelists ------------------------------------------------------------------
    def change_codelist_kind(self, editor, external: bool) -> None:
        data = editor.document.data
        if external == ("external" in data):
            return
        lost = data.get("terms") or data.get("linked_to") if external else None
        if lost and not self.confirm(
            "Change content",
            "Switching to an external dictionary discards the terms (undo brings "
            "them back). Continue?",
        ):
            editor.kind_box.setCurrentIndex(0)
            return
        editor.switch_kind(external)

    def link_codelist(self, editor) -> None:
        """Writes the files (the source too, when adopting values), like a rename."""

        def again() -> None:
            self.link_codelist(editor)

        if self.vcs_busy() or self.commit_first(again):
            return
        if not self._all_saved("Link", again):
            return
        key = editor.document.key
        dialog = LinkDialog(self.root, key, self)
        if not self.run_dialog(dialog):
            return
        if self.vcs_busy():
            return
        source = dialog.source_key()
        try:
            with self.recorded(f"Link codelist {key} to {source}"):
                result = codelist_links.link(
                    self.root, key, source, dialog.adopt.isChecked()
                )
        except (*self.failures, OSError) as exc:
            self.show_error("Not linked", str(exc))
            return
        self._reread()
        self.statusBar().showMessage(
            f"Linked; {len(result['dropped'])} old term(s) dropped", 8000
        )

    def unlink_codelist(self, editor) -> None:
        def again() -> None:
            self.unlink_codelist(editor)

        if self.vcs_busy() or self.commit_first(again):
            return
        if not self._all_saved("Unlink", again):
            return
        key = editor.document.key
        try:
            with self.recorded(f"Unlink codelist {key}"):
                result = codelist_links.unlink(self.root, key)
        except (*self.failures, OSError) as exc:
            self.show_error("Not unlinked", str(exc))
            return
        self._reread()
        self.statusBar().showMessage(
            f"Unlinked; {result['terms']} term(s) are yours now", 8000
        )

    # -- variables ----------------------------------------------------------------------
    def copy_variables_into(self, editor) -> None:
        def again() -> None:
            self.copy_variables_into(editor)

        if self.vcs_busy() or self.commit_first(again):
            return
        if not self._all_saved("Copy", again):
            return
        document = editor.document
        existing = {
            v.get("name")
            for v in document.data.get("variables") or []
            if isinstance(v, dict)
        }
        dialog = CopyDialog(self.root, document.key, existing, self)
        if not self.run_dialog(dialog) or not dialog.chosen():
            return
        if self.vcs_busy():
            return
        source = dialog.source_key()
        try:
            with self.recorded(f"Copy variables from {source} to {document.key}"):
                result = copy_variables.copy_variables(
                    self.root,
                    document.key,
                    source,
                    dialog.chosen(),
                    dialog.mode(),
                    dialog.predecessor.isChecked(),
                )
        except (*self.failures, OSError) as exc:
            self.show_error("Not copied", str(exc))
            return
        self._reread()
        skipped = result["skipped"]
        self.statusBar().showMessage(
            f"Copied {len(result['copied'])} variable(s), skipped {len(skipped)}", 8000
        )

    def run_dialog(self, dialog: QDialog) -> bool:
        """Tests replace this."""
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _reread(self) -> None:
        """Files were rewritten: every open tab (all saved) is read again."""
        for editor in list(self.editors.values()):
            self.reload_editor(editor)
        self.tree_changed()

    # -- dataset order ------------------------------------------------------------------
    def set_dataset_order(self, names: list[str]) -> None:
        if self.vcs_busy() or self.commit_first(lambda: self.set_dataset_order(names)):
            return
        study = self.editors.get(("study", "study"))
        if study:
            study.commit_pending()
        try:
            with self.recorded("Reorder datasets"):
                if (
                    study
                    and study.document.dirty
                    and not (
                        self.confirm(
                            "Dataset order",
                            "The order lives in study.yaml. Save it first?",
                        )
                        and self.save_editor(study)
                    )
                ):
                    return
                operations.set_dataset_order(self.root, names)
        except (*self.failures, OSError) as exc:
            self.show_error("Order not saved", str(exc))
            return
        if study:
            self.reload_editor(study)
        self.tree_changed()

    def move_dataset(self, step: int) -> None:
        selected = self.sidebar.selected()
        if not selected or selected[0] != "datasets":
            self.statusBar().showMessage("Select a dataset in the sidebar first", 6000)
            return
        keys = [item["key"] for item in tree.list_items(self.root, "datasets")]
        index = keys.index(selected[1]) if selected[1] in keys else -1
        if index >= 0:
            self.sidebar.tree.move_dataset(selected[1], index + step)
