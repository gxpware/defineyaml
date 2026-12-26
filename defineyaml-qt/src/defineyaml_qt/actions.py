"""The tree-level actions of the main window: create, import, new object, delete,
rename, check, export and preview.
"""

from __future__ import annotations

import random
import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QPlainTextEdit,
    QVBoxLayout,
)

from defineyaml import tree
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml.scaffold import ScaffoldError

from . import checks, operations, quips
from .document import Document
from .effects import rain, toast
from .launcher import FormDialog, PathRow, default_parent
from .tasks import Task

_FAILURES = (
    ValueError,
    ScaffoldError,
    tree.NotFoundError,
    FileExistsError,
    *LOAD_ERRORS,
)


class TreeActions:
    """Mixed into MainWindow."""

    failures = _FAILURES

    # -- background work ----------------------------------------------------------
    def run_task(self, what: str, work, done, failed=None) -> None:
        def finish(callback, value) -> None:
            self.tasks.discard(task)
            QApplication.restoreOverrideCursor()
            self.statusBar().clearMessage()
            callback(value)

        task = Task(
            work,
            lambda value: finish(done, value),
            lambda exc: finish(
                failed or (lambda e: self.show_error(f"{what} failed", str(e))), exc
            ),
        )
        self.tasks.add(task)
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        self.statusBar().showMessage(f"{what}...")
        task.start()

    # -- new tree, import -----------------------------------------------------------
    def new_tree_dialog(self) -> None:
        dialog = FormDialog("New tree", self)
        parent = PathRow("Parent folder", directory=True)
        parent.edit.setText(default_parent())
        dialog.form.addRow("Parent folder", parent)
        name = dialog.line("Folder name", "define")
        study = dialog.line("Study name")
        protocol = dialog.line("Protocol name")
        while dialog.exec():
            try:
                target = operations.create_tree(
                    parent.edit.text(), name.text(), study.text(), protocol.text()
                )
            except (*_FAILURES, OSError) as exc:
                self.show_error("Not created", str(exc))
                continue
            self.open_tree(target)
            return

    def import_dialog(self) -> None:
        dialog = FormDialog("Import define.xml", self)
        source = PathRow("define.xml", directory=False)
        dialog.form.addRow("define.xml", source)
        parent = PathRow("Parent folder", directory=True)
        parent.edit.setText(default_parent())
        dialog.form.addRow("Parent folder", parent)
        name = dialog.line("Folder name", "define")
        force = dialog.check("Discard non-English text instead of failing")
        if dialog.exec():
            self.import_define(
                Path(source.edit.text()),
                parent.edit.text(),
                name.text(),
                force.isChecked(),
            )

    def import_define(self, source: Path, parent: str, name: str, force=False) -> None:
        def done(result) -> None:
            target, report = result
            self.show_report(report or "Imported with nothing to report.")
            self.open_tree(target)

        self.run_task(
            "Import", lambda: operations.import_tree(source, parent, name, force), done
        )

    def report_dialog(self, report: str) -> QDialog:
        dialog = QDialog(self)
        dialog.setWindowTitle("Import report")
        dialog.resize(760, 420)
        box = QVBoxLayout(dialog)
        text = QPlainTextEdit(report)
        text.setReadOnly(True)
        text.setAccessibleName("Import report")
        box.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(dialog.accept)
        box.addWidget(buttons)
        return dialog

    def show_report(self, report: str) -> None:
        self.report_dialog(report).exec()

    # -- new, delete, rename ------------------------------------------------------------
    def new_object_dialog(self) -> None:
        dialog = FormDialog("New object", self)
        kind = QComboBox()
        for k in operations.NEW_KINDS:
            kind.addItem(tree.KIND_SPECS[k].label, k)
        selected = self.sidebar.tree.currentItem()
        if selected is not None:
            index = kind.findData(selected.data(0, Qt.ItemDataRole.UserRole)[0])
            kind.setCurrentIndex(max(index, 0))
        dialog.form.addRow("Kind", kind)
        key = dialog.line("File name")
        key.setToolTip("Without .yaml; a / makes a subfolder")
        name = dialog.line("Name")
        name.setPlaceholderText("same as the file name")
        external = dialog.check("External dictionary (codelists)")
        while dialog.exec():
            if self.new_object(
                kind.currentData(),
                key.text(),
                name.text(),
                external=external.isChecked(),
            ):
                return

    def new_object(self, kind: str, key: str, name: str = "", *, external=False):
        key = key.strip().strip("/")
        name = name.strip() or key.rsplit("/", 1)[-1]
        if (kind, key) in self.editors:
            self.show_error("Not created", f"{kind}/{key} is already open")
            return None
        try:
            data = operations.skeleton(kind, name, external=external)
            document = Document.new(self.root, kind, key, data)
        except (*_FAILURES, OSError) as exc:
            self.show_error("Not created", str(exc))
            return None
        editor = self.add_editor(document)
        editor.changed.emit()
        return editor

    def _selection(self) -> tuple[str, str] | None:
        """The object Delete and Rename act on: the sidebar's if it has focus."""
        if self.sidebar.tree.hasFocus() and self.sidebar.selected():
            return self.sidebar.selected()
        editor = self.current()
        if editor:
            return editor.document.kind, editor.document.key
        return self.sidebar.selected()

    def delete_current(self) -> None:
        selected = self._selection()
        if selected is None:
            return
        kind, key = selected
        editor = self.editors.get(selected)
        if self.vcs_busy() or self.commit_first(self.delete_current):
            return
        if tree.KIND_SPECS[kind].singleton:
            self.show_error("Delete", f"{kind} can't be deleted, only edited.")
            return
        if editor and editor.document.is_new:
            self.drop_editor(editor)
            return
        try:
            users = operations.used_by(self.root, kind, key)
            listed = "\n".join(users[:15]) + ("\n..." if len(users) > 15 else "")
            warning = (
                f"It is used by {len(users)} reference(s):\n{listed}\n\n"
                if users
                else ""
            )
            if not self.confirm("Delete", f"{warning}Delete {kind}/{key}.yaml?"):
                return
            with self.recorded():
                operations.delete(self.root, kind, key)
        except (*_FAILURES, OSError) as exc:
            self.show_error("Not deleted", str(exc))
            return
        if editor:
            self.drop_editor(editor)
        self.tree_changed()
        toast(self, random.choice(quips.DELETED))

    def _all_saved(self, why: str, again=None) -> bool:
        """False also while the save is being committed: `again` is then called."""
        dirty = self.dirty_editors()
        if not dirty:
            return True
        if not self.confirm(
            why, f"{why} works on saved files. Save all changes first?"
        ):
            return False
        if not self.save_all():
            return False
        if again and self._job:
            self._after.append(again)
            return False
        return True

    def rename_dialog(self) -> None:
        selected = self._selection()
        if selected is None or self.vcs_busy():
            return
        if self.commit_first(self.rename_dialog):
            return
        kind, key = selected
        if tree.KIND_SPECS[kind].singleton:
            self.show_error("Rename", f"{kind} is a single file with a fixed name.")
            return
        if not self._all_saved("Rename", self.rename_dialog):
            return
        selected_name = ""
        dialog = FormDialog("Rename", self)
        new_key = dialog.line("File name", key)
        new_name = None
        if kind in ("datasets", "codelists"):
            selected_name = str(
                tree.read_object(self.root, kind, key).get("name") or ""
            )
            new_name = dialog.line("Name", selected_name)
        if dialog.exec():
            name = new_name.text() if new_name else ""
            self._rename(
                kind, key, new_key.text(), "" if name == selected_name else name
            )

    def _rename(self, kind: str, key: str, new_key: str, new_name: str) -> None:
        if self.vcs_busy():
            return
        # a new name: only is not a rename the automatic message can see
        action = None
        if new_name and new_key.strip().strip("/") in ("", key):
            action = f"Rename {kind}/{key} to {new_name}"
        try:
            with self.recorded(action):
                result = operations.rename(self.root, kind, key, new_key, new_name)
        except (*_FAILURES, OSError) as exc:
            self.show_error("Not renamed", str(exc))
            return
        editor = self.editors.pop((kind, key), None)
        if editor:
            editor.document.key = result["key"]
            self.editors[(kind, result["key"])] = editor
        self._after_rewrite(result["updated"])

    def rename_row(self, editor, row: int) -> None:
        """A variable, a value, or a documents / standards entry, with every reference."""
        document = editor.document
        field, what = {
            "datasets": ("variables", "variable"),
            "valuelists": ("entries", "value"),
        }.get(document.kind, (document.kind, document.kind[:-1]))

        def again() -> None:
            self.rename_row(editor, row)

        if self.vcs_busy() or self.commit_first(again):
            return
        if not self._all_saved("Rename", again):
            return
        rows = document.data.get(field) or []
        old = str(rows[row].get("name") or "")
        new = self.ask_text("Rename", f"New name for {old}:", old)
        if not new or new == old:
            return
        if self.vcs_busy():
            return
        where = f" in {document.key}" if what in ("variable", "value") else ""
        try:
            with self.recorded(f"Rename {what} {old} to {new}{where}"):
                if document.kind == "datasets":
                    result = operations.rename_variable(
                        self.root, document.key, old, new
                    )
                elif document.kind == "valuelists":
                    result = operations.rename_value(self.root, document.key, old, new)
                else:
                    result = operations.rename_entry(self.root, document.kind, old, new)
        except (*_FAILURES, OSError) as exc:
            self.show_error("Not renamed", str(exc))
            return
        self._after_rewrite(result["updated"])
        editor.focus_path((field, row, "name"))

    def _after_rewrite(self, updated: list[dict]) -> None:
        """A rename rewrote files: every open tab (all saved) is read again."""
        for editor in list(self.editors.values()):
            self.reload_editor(editor)
        self.tree_changed()
        self.statusBar().showMessage(
            f"Renamed; updated references in {len(updated)} file(s)", 8000
        )
        toast(self, random.choice(quips.RENAMED))

    # -- check, export, preview -----------------------------------------------------------
    def run_check(self) -> None:
        dirty = self.dirty_editors()
        if dirty:
            answer = self.ask_save_changes([e.display_name() for e in dirty])
            if answer == "cancel" or (answer == "save" and not self.save_all()):
                return
        root = self.root
        self.check_dock.show()
        self.checks.summary.setText("Checking...")

        def done(result) -> None:
            if root != self.root:
                return
            self.checks.show_result(result)
            if self.dirty_editors():
                self.checks.mark_stale()
            totals = self.checks.totals()
            if totals["errors"] >= quips.MANY_ERRORS:
                rain(self, "🔥")
            elif not totals["errors"] and not totals["warnings"]:
                rain(self, "🦝🦡🎉✨")
            self.refresh_home()
            self.update_helper()

        def failed(exc) -> None:
            self.checks.show_result(None)
            self.show_error("Check failed", str(exc))

        self.run_task("Check", lambda: checks.check_tree(root), done, failed)

    def export_dialog(self) -> None:
        if not self._all_saved("Export"):
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export define.xml",
            str(self.root.parent / "define.xml"),
            "XML (*.xml)",
        )
        if path:
            self.export(Path(path))

    def export(self, path: Path) -> None:
        root = self.root
        self.run_task(
            "Export",
            lambda: checks.export_xml(root, path),
            lambda _: self._exported(path),
        )

    def _exported(self, path: Path) -> None:
        self.statusBar().showMessage(f"Wrote {path}", 8000)
        toast(self, random.choice(quips.EXPORTED))

    def preview(self) -> None:
        if not self._all_saved("Preview"):
            return
        root = self.root

        def done(path: Path) -> None:
            self.preview_dirs.append(path.parent)
            self.open_url(path)

        self.run_task("Preview", lambda: checks.preview_html(root), done)

    def remove_previews(self) -> None:
        for directory in self.preview_dirs:
            shutil.rmtree(directory, ignore_errors=True)
        self.preview_dirs.clear()
