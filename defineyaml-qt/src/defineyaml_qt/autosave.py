"""Saving by itself shortly after an edit, by the web editor's rules. Never a dialog,
never a rename, never over someone else's change. Mixed into MainWindow.
"""

from __future__ import annotations

from pydantic import ValidationError
from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication

from defineyaml import tree
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml_editor import state

from .document import ChangedOnDiskError

_DEBOUNCE_MS = 900  # the web editor's


class AutosaveActions:
    def init_autosave(self) -> None:
        """Called once, after the menus exist."""
        self._touched: set = set()  # tabs edited since they were opened
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(_DEBOUNCE_MS)
        self._autosave_timer.timeout.connect(self.autosave)
        self.autosave_action = QAction("Auto&save", self, checkable=True)
        self.autosave_action.setToolTip(
            "Save about a second after each edit; a changed Name still waits for Save"
        )
        self.autosave_action.triggered.connect(self.set_autosave)
        self.tree_actions.append(self.autosave_action)
        file = next(a.menu() for a in self.menuBar().actions() if a.text() == "&File")
        after = file.actions()[file.actions().index(self.save_action) + 3]
        file.insertAction(after, self.autosave_action)  # below Save all and Reload

    def load_autosave(self) -> None:
        """Per user and tree, the same switch as the web editor's."""
        on = bool(state.get_state(self.root).get("autosave"))
        self.autosave_action.setChecked(on)

    def set_autosave(self, on: bool) -> None:
        self.autosave_action.setChecked(on)
        try:
            state.update_state(self.root, {"autosave": on})
        except OSError as exc:
            self.statusBar().showMessage(f"Autosave setting not saved: {exc}", 8000)
        if not on:
            self._autosave_timer.stop()
            return
        self._touched.update(
            e
            for e in self.editors.values()
            if e.document.dirty and (not e.document.is_new or e.undo_stack.count())
        )
        self._autosave_timer.start()

    def autosave_soon(self, editor) -> None:
        """After every edit, undo and redo."""
        self._touched.add(editor)
        if self.autosave_action.isChecked():
            self._autosave_timer.start()

    def stop_autosave(self) -> None:
        self._autosave_timer.stop()

    def autosave(self) -> None:
        if self.root is None or not self.autosave_action.isChecked():
            return
        if (
            self._job
            or self._recording
            or QApplication.activeModalWidget()
            or QApplication.activePopupWidget()
        ):
            self._autosave_timer.start()  # later
            return
        self._touched &= set(self.editors.values())
        ready = [
            e
            for e in self.editors.values()
            if e in self._touched and e.document.dirty and self._may_autosave(e)
        ]
        if not ready:
            return
        paths = {e.document.path for e in ready}
        # autosaves of another object are finished: commit them before writing on
        if self.commit_first(self.autosave_soon_again, paths):
            return
        with self.recorded(defer=True, paths=paths):
            written = [e for e in ready if self._autosave_one(e)]
        if written:
            self.statusBar().showMessage("Saved", 3000)

    def autosave_soon_again(self) -> None:
        self._autosave_timer.start()

    def _may_autosave(self, editor) -> bool:
        """Says why not in the status bar; the form shows the errors themselves."""
        document = editor.document
        if document.changed_on_disk():
            why = "changed on disk"
        elif errors := document.errors():
            why = f"has {len(errors)} validation error(s)"
        else:
            return True
        self.statusBar().showMessage(f"Not saved: {editor.display_name()} {why}", 8000)
        return False

    def _autosave_one(self, editor) -> bool:
        """Write, touching no widget of the tab: cursor, selection, an open cell editor
        and the undo stack stay as they are."""
        document = editor.document
        kind = document.kind
        new_name = self._new_name(document)
        if new_name:  # a rename rewrites other files: it waits for Save
            document.data["name"] = document.loaded["name"]
        try:
            if not document.dirty:
                return False
            listed = tree.list_items(self.root, kind)
            document.save()
        except ChangedOnDiskError:
            self.check_disk()
            return False
        except (ValidationError, ValueError, OSError, *LOAD_ERRORS) as exc:
            self.statusBar().showMessage(f"Not saved: {exc}", 8000)
            return False
        finally:
            if new_name:
                document.data["name"] = new_name
        self.refs.invalidate()
        if current := self.current():
            current.load_used_by()
        if tree.list_items(self.root, kind) != listed:
            self.sidebar.load(self.root)
        self.checks.mark_stale()
        self._retitle()
        self.watch_files()
        self._helper_dirty = document.dirty
        self.update_helper()
        return True
