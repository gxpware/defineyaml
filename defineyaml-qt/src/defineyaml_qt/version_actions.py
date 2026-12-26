"""Version control in the window: the menu and status button, one commit per action,
synchronising in the background and rereading what it changed. Mixed into MainWindow;
the logic is defineyaml_editor.versioning.
"""

from __future__ import annotations

from contextlib import contextmanager

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QPoint,
    Qt,
    QThreadPool,
    QTimer,
)
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QToolButton

from defineyaml import vcs
from defineyaml_editor.versioning import Versioning

from .conflicts import ConflictDialog
from .history import HistoryDialog
from .tasks import background
from .theme import theme
from .version_settings import SettingsDialog

_CLOSE_WAIT_MS = 10_000
_PROBLEMS = (vcs.VcsError, ValueError, OSError)
_STATES = {
    "diverged": "diverged",
    "conflicts": "conflicts",
    "offline": "offline",
    "error": "sync failed",
    "no-remote": "no remote",
}


class _HalfDoneError(Exception):
    """A step failed inside a bigger action: commit none of it."""


def status_line(status: dict, fun: bool) -> str:
    """ "main · ↑2 ↓1 · 3 uncommitted"."""
    parts = [status["branch"] or status["system"]]
    counts = [f"↑{status['ahead']}"] if status["ahead"] else []
    if status["behind"]:
        counts.append(f"↓{status['behind']}")
    if counts:
        parts.append(" ".join(counts))
    pending = len(status["pending"])
    parts.append(f"{pending} uncommitted" if pending else "all committed")
    return ("🌿 " if fun else "") + " · ".join(parts)


class VersionActions:
    def init_versioning(self) -> None:
        """Called once, after the menus exist."""
        self.versioning: Versioning | None = None
        self.vcs_status: dict | None = None
        self.vcs_problem: tuple[str, str] = ("", "")  # (state, message)
        self.vcs_conflicts: list[vcs.Conflict] = []
        self._job = ""  # the background commit or sync now running
        self._recording = False
        self._broken = False
        self._quiet = False  # closing: no dialogs from a job that ends now
        self._queued: list = []  # tabs to save once the job is over
        self._again = False
        self._polling = self._poll_again = False
        self._shown_errors: set[str] = set()
        self.history_dialogs: list[HistoryDialog] = []

        # a child of the menu bar, like the others: the Ctrl+P palette looks there
        self.vcs_menu = QMenu("Version &control", self.menuBar())
        view = next(a for a in self.menuBar().actions() if a.text() == "&View")
        self.menuBar().insertMenu(view, self.vcs_menu)

        def add(text, slot, shortcut=None) -> QAction:
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(lambda _=False: slot())
            self.tree_actions.append(action)
            self.vcs_menu.addAction(action)
            return action

        self.sync_action = add("&Sync now (pull and push)", self.sync_now)
        self.commit_action = add("&Commit now", self.commit_now)
        self.resolve_action = add("&Resolve conflicts...", self.resolve_conflicts)
        self.vcs_menu.addSeparator()
        self.history_action = add(
            "&History of this object...", self.object_history, "Ctrl+Shift+H"
        )
        self.tree_history_action = add("History of the &tree...", self.tree_history)
        self.vcs_menu.addSeparator()
        self.settings_action = add("Se&ttings...", self.version_settings)

        self.vcs_button = QToolButton()
        self.vcs_button.setObjectName("vcs")
        # not setMenu: its little arrow would sit on top of the text
        self.vcs_button.clicked.connect(lambda _=False: self.open_vcs_menu())
        self.vcs_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.statusBar().addPermanentWidget(self.vcs_button)
        self.home.version_requested.connect(self.tree_history)

        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(self._auto_sync)
        theme.changed.connect(self._restyle_version)
        self._show_version()

    def _restyle_version(self, *_) -> None:
        self._show_version()

    def open_vcs_menu(self) -> None:
        """Above the status button."""
        corner = self.vcs_button.rect().topRight()
        size = self.vcs_menu.sizeHint()
        where = self.vcs_button.mapToGlobal(corner)
        self.vcs_menu.popup(where - QPoint(size.width(), size.height()))

    # -- the open tree ----------------------------------------------------------------
    def open_versioning(self) -> None:
        self.versioning = Versioning(self.root)
        self._show_version()
        self.refresh_vcs_status()
        self._sync_timer.start(0)

    def close_versioning(self) -> None:
        """Leaving the tree or quitting."""
        self._sync_timer.stop()
        for dialog in self.history_dialogs:
            dialog.close()
        self.history_dialogs.clear()
        if self.versioning is not None:
            result = self.versioning.close()
            if result.error:
                self._commit_failed(result.error)
        self.versioning = self.vcs_status = None
        self.vcs_problem, self.vcs_conflicts = ("", ""), []
        self._queued, self._again = [], False
        self._shown_errors.clear()
        self._show_version()

    def vcs_settle(self) -> None:
        """Wait, but not for ever, for a running commit or sync before closing."""
        if not self._job:
            return
        self.statusBar().showMessage(f"Waiting for {self._job}...")
        self._quiet = True
        try:
            QThreadPool.globalInstance().waitForDone(_CLOSE_WAIT_MS)
            QCoreApplication.processEvents()  # deliver its result, and queued saves
        finally:
            self._quiet = False

    # -- what is shown ----------------------------------------------------------------
    def refresh_vcs_status(self) -> None:
        """Ask in the background; after actions, syncs and when the window is back."""
        version = self.versioning
        if version is None or self._job:
            return
        if self._polling:
            self._poll_again = True
            return
        self._polling = True

        def done(info) -> None:
            self._polling = False
            if version is self.versioning:
                self.vcs_status = info["status"] if info else None
                self._show_version()
            if self._poll_again:
                self._poll_again = False
                self.refresh_vcs_status()

        background(self, version.info, done, lambda _: done(None))

    def _show_version(self) -> None:
        version, status = self.versioning, self.vcs_status
        available = version is not None and version.backend is not None
        for action in (
            self.sync_action,
            self.commit_action,
            self.history_action,
            self.tree_history_action,
        ):
            action.setVisible(available)
        self.resolve_action.setVisible(available and bool(self.vcs_conflicts))
        self.vcs_button.setVisible(status is not None)
        self.home.set_version(status)
        if status is None:
            return
        state, message = self.vcs_problem
        text = status_line(status, theme.fun)
        if self._job:
            text += f" · {self._job}..."
        elif state:
            text += f" · ⚠ {_STATES.get(state, state)}"
        self.vcs_button.setText(text)
        tip = [f"{status['system']}, commits as {status['user']}"]
        tip += [status["remote"]] if status["remote"] else []
        tip += [message] if message else []
        self.vcs_button.setToolTip("\n".join(tip))
        self.vcs_button.setAccessibleName(
            f"Version control: branch {status['branch']}, {status['ahead']} ahead, "
            f"{status['behind'] or 0} behind, {len(status['pending'])} uncommitted"
            + (f", {message}" if message and state else "")
        )
        level = "warning" if state else ""
        if self.vcs_button.property("level") != level:
            self.vcs_button.setProperty("level", level)
            self.vcs_button.style().unpolish(self.vcs_button)
            self.vcs_button.style().polish(self.vcs_button)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.refresh_vcs_status()

    def show_note(self, title: str, text: str) -> None:
        """Tests replace this."""
        QMessageBox.information(self, title, text)

    # -- recording ----------------------------------------------------------------------
    @contextmanager
    def recorded(self, action: str | None = None):
        """Around anything that writes the tree: one commit per action. Nested uses
        belong to the outer action."""
        version = self.versioning
        if version is None:
            yield
            return
        if self._recording:
            try:
                yield
            except BaseException:
                self._broken = True
                raise
            return
        self._recording, self._broken = True, False
        try:
            with version.recording(action) as record:
                yield
                if self._broken:
                    raise _HalfDoneError
        except _HalfDoneError:
            self.statusBar().showMessage(
                "Not committed: part of the action failed", 8000
            )
        finally:
            self._recording = False
        self._committed(record.result)

    def _committed(self, result: vcs.RecordResult) -> None:
        if result.error:
            self._commit_failed(result.error)
        elif result.committed:
            commit = result.committed
            said = self.statusBar().currentMessage()
            note = f"committed {commit.short}: {commit.message}"
            self.statusBar().showMessage(f"{said} · {note}" if said else note, 8000)
            self.vcs_problem = ("", "") if not self.vcs_conflicts else self.vcs_problem
            self._sync_timer.start(0)
        self.refresh_vcs_status()

    def _commit_failed(self, error: str) -> None:
        self.vcs_problem = ("error", f"not committed: {error}")
        self.statusBar().showMessage(f"Saved, but not committed: {error}", 15000)
        self._show_version()
        if error not in self._shown_errors:
            self._shown_errors.add(error)
            self.show_error("Saved, but not committed", error)

    def vcs_busy(self) -> bool:
        """True, and says so, while a background job owns the files."""
        if not self._job:
            return False
        self.statusBar().showMessage(
            f"Still {self._job}: try again in a moment. Nothing was changed.", 8000
        )
        return True

    def queue_save(self, editors: list) -> bool:
        """While a job runs, a save waits for it instead of freezing the window."""
        if not self._job or not any(e.document.dirty for e in editors):
            return False
        self._queued += [e for e in editors if e not in self._queued]
        self.statusBar().showMessage(
            f"Still {self._job}: saving as soon as it is done", 8000
        )
        return True

    # -- commit, synchronise --------------------------------------------------------------
    def _start_job(self, what: str, work, done) -> None:
        version = self.versioning
        self._job = what
        self.statusBar().showMessage(f"{what.capitalize()}...", 8000)
        self._show_version()

        def finish(callback, value) -> None:
            self._job = ""
            if version is self.versioning:
                callback(value)
                self._show_version()
                self.refresh_vcs_status()
            queued, self._queued = self._queued, []
            queued = [e for e in queued if e in self.editors.values()]
            if queued:
                self.save_editors(queued)
            if self._again:
                self._again = False
                self._sync_timer.start(0)

        def failed(exc) -> None:
            self.vcs_problem = ("error", str(exc))
            self.statusBar().showMessage(f"{what.capitalize()} failed: {exc}", 15000)
            if not self._quiet:
                self.show_error(f"{what.capitalize()} failed", str(exc))

        background(self, work, lambda v: finish(done, v), lambda e: finish(failed, e))

    def commit_now(self) -> None:
        version = self.versioning
        if version is None or self.vcs_busy():
            return

        def done(commit) -> None:
            if commit is None:
                self.statusBar().showMessage("Nothing to commit", 8000)
                return
            self.statusBar().showMessage(
                f"Committed {commit.short}: {commit.message}", 8000
            )
            self.vcs_problem = ("", "")
            self._sync_timer.start(0)

        self._start_job("committing", version.commit_pending, done)

    def sync_now(self) -> None:
        version = self.versioning
        if version is None or self.vcs_busy():
            return
        self._start_job(
            "synchronising", version.sync, lambda r: self._synced(r, manual=True)
        )

    def _auto_sync(self) -> None:
        version = self.versioning
        if version is None or version.backend is None:
            return
        if not (version.settings["auto_pull"] or version.settings["auto_push"]):
            return
        if self._job:
            self._again = True
        elif self._recording or QApplication.activeModalWidget():
            # never while a save is running, nor behind an open question
            self._sync_timer.start(200)
        else:
            self._start_job(
                "synchronising",
                lambda: version.sync(automatic=True),
                lambda r: self._synced(r, manual=False),
            )

    def _synced(self, result: vcs.SyncResult | None, *, manual: bool) -> None:
        if result is None:
            return
        self.reread(result.changed)
        self.vcs_conflicts = list(result.conflicts)
        bad = result.state in _STATES
        self.vcs_problem = (result.state, result.message) if bad else ("", "")
        self.statusBar().showMessage(result.message, 15000 if bad else 6000)
        if not manual or self._quiet:
            return  # an automatic sync marks the status and stays out of the way
        if result.state == "conflicts":
            QTimer.singleShot(0, self.resolve_conflicts)
        elif bad:
            self.show_note("Not synchronised", result.message)

    def resolve_conflicts(self, choices: dict[str, str] | None = None) -> None:
        version = self.versioning
        if version is None or not self.vcs_conflicts or self.vcs_busy():
            return
        dialog = ConflictDialog(self.vcs_conflicts, choices or {}, self)
        if not self.run_dialog(dialog):
            return
        chosen = dialog.choices()

        def done(result) -> None:
            self.reread(result.changed)
            self.vcs_conflicts = list(result.conflicts)
            bad = result.state in _STATES
            self.vcs_problem = (result.state, result.message) if bad else ("", "")
            self.statusBar().showMessage(result.message, 15000 if bad else 6000)
            if result.state == "conflicts" and not self._quiet:
                QTimer.singleShot(0, lambda: self.resolve_conflicts(chosen))
            elif bad and not self._quiet:
                self.show_note("Not synchronised", result.message)

        self._start_job("resolving", lambda: version.resolve(chosen), done)

    def reread(self, changed: list[str]) -> None:
        """A pull or a restore rewrote these files: tabs without unsaved edits read
        them again; the others get the "changed on disk" banner, never replaced."""
        if not changed or self.root is None:
            return
        files = set(changed)
        for editor in list(self.editors.values()):
            document = editor.document
            if document.is_new:
                continue
            if document.path.relative_to(document.root).as_posix() not in files:
                continue
            editor.commit_pending()
            if not document.dirty:
                self.reload_editor(editor)
        self.tree_changed()
        self.refresh_home()
        self.update_helper()

    # -- history, restore, settings ----------------------------------------------------
    def object_history(self) -> None:
        selected = self._selection()
        if selected is None:
            self.statusBar().showMessage("Open or select an object first", 6000)
            return
        self._history(*selected)

    def tree_history(self) -> None:
        self._history(None, None)

    def _history(self, kind: str | None, key: str | None) -> None:
        if self.versioning is None or self.versioning.backend is None:
            return
        self.history_dialogs = [d for d in self.history_dialogs if d.isVisible()]
        dialog = HistoryDialog(self, self.versioning, kind, key)
        self.history_dialogs.append(dialog)
        dialog.show()

    def restore_version(self, kind: str, key: str, commit: vcs.Commit) -> bool:
        version = self.versioning
        if version is None or self.vcs_busy():
            return False
        editor = self.editors.get((kind, key))
        if editor:
            editor.commit_pending()
            if editor.document.dirty:
                self.show_error(
                    "Not restored",
                    f"{kind}/{key} has unsaved edits. Save or discard them first.",
                )
                return False
        if not self.confirm(
            "Restore this version",
            f"Replace {kind}/{key} with the version of {commit.date[:10]} by "
            f"{commit.author} ({commit.short})?",
        ):
            return False
        try:
            result = version.restore(kind, key, commit.path, commit.rev)
        except _PROBLEMS as exc:
            self.show_error("Not restored", str(exc))
            return False
        self.statusBar().showMessage(f"Restored {kind}/{key}", 8000)
        self.reread([version.object_path(kind, key)])
        self._committed(result)
        return True

    def version_settings(self) -> None:
        version = self.versioning
        if version is None or self.vcs_busy():
            return
        dialog = SettingsDialog(version.info(), self)
        if not self.run_dialog(dialog) or not dialog.available:
            return
        try:
            version.update_settings(dialog.values())
        except _PROBLEMS as exc:
            self.show_error("Not changed", str(exc))
            return
        if version.recorder.last_result.error:
            self._commit_failed(version.recorder.last_result.error)
        self.refresh_vcs_status()
        self._sync_timer.start(0)
