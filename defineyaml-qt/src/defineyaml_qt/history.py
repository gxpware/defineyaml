"""Who changed what and when: one object's commits (across renames) with field-level
changes and restore, or the whole tree's commits with the files of each, from which a
deleted object is brought back.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from defineyaml import vcs

from .tasks import background
from .theme import theme
from .widgets import enter_activates

PAGE = 50
_PROBLEMS = (vcs.VcsError, ValueError, OSError)
_UNCOMMITTED = "Not committed yet"


def when(date: str) -> str:
    """ "2026-12-26 14:03" from an ISO 8601 time."""
    return date[:16].replace("T", " ")


def change_table(name: str) -> QTreeWidget:
    table = QTreeWidget()
    table.setAccessibleName(name)
    table.setHeaderLabels(["Where", "Before", "After"])
    table.setRootIsDecorated(False)
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    table.setTextElideMode(Qt.TextElideMode.ElideRight)
    header = table.header()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    return table


def fill_changes(table: QTreeWidget, changes: list[vcs.Change]) -> None:
    table.clear()
    for change in changes:
        where = change.where or "the whole file"
        old, new = change.old, change.new
        if not old and change.what == "added":
            old = "(not there)"
        if not new and change.what == "removed":
            new = "(removed)"
        if change.what == "moved":
            where += " (order)"
        item = QTreeWidgetItem([where, old, new])
        for column, text in enumerate((where, old, new)):
            item.setToolTip(column, text)
        table.addTopLevelItem(item)


class HistoryDialog(QDialog):
    def __init__(self, window, version, kind: str | None, key: str | None):
        super().__init__(window)
        self.window_, self.version = window, version
        self.kind, self.key = kind, key
        self.commits: list[vcs.Commit] = []
        self.loading = False
        about = f"{kind}/{key}" if kind else "the whole tree"
        self.setWindowTitle(f"History of {about}")
        self.resize(1040, 620)
        box = QVBoxLayout(self)
        split = QSplitter()
        box.addWidget(split, 1)

        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        self.list = QTreeWidget()
        self.list.setAccessibleName("Commits, newest first")
        self.list.setHeaderLabels(["When", "Who", "What"])
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        header = self.list.header()
        for i in (0, 1):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.list.currentItemChanged.connect(lambda *_: self._show())
        column.addWidget(self.list, 1)
        self.more_button = QPushButton("Load more")
        self.more_button.setAutoDefault(False)
        self.more_button.clicked.connect(lambda _=False: self.load())
        self.more_button.hide()
        column.addWidget(self.more_button)
        split.addWidget(left)

        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.message.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        if kind:
            column.addWidget(self.message)
        else:  # a long commit message scrolls, so the files keep their room
            scroll = QScrollArea()
            scroll.setAccessibleName("The commit message")
            scroll.setWidgetResizable(True)
            scroll.setWidget(self.message)
            column.addWidget(scroll, 1)
        self.files = QTreeWidget()
        self.files.setAccessibleName("Files of this commit")
        self.files.setHeaderLabels(["Change", "Object"])
        self.files.setRootIsDecorated(False)
        self.files.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.files.currentItemChanged.connect(lambda *_: self._file_chosen())
        enter_activates(self.files)
        self.files.itemActivated.connect(lambda *_: self._activate_file())
        self.files_note = QLabel()
        self.files_note.setTextFormat(Qt.TextFormat.PlainText)
        self.files_note.setWordWrap(True)
        self.files_note.hide()
        column.addWidget(self.files_note)
        column.addWidget(self.files, 1)
        self.files.setVisible(kind is None)
        self.changes = change_table("Changes: where, before, after")
        self.text = QPlainTextEdit()
        self.text.setAccessibleName("The whole file in this version")
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.tabs = QTabWidget()
        self.tabs.addTab(self.changes, "What changed")
        self.tabs.addTab(self.text, "Whole file")
        column.addWidget(self.tabs, 1)
        self.tabs.setVisible(kind is not None)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        split.setSizes([520, 500])

        row = QHBoxLayout()
        box.addLayout(row)
        self.restore_button = QPushButton("Restore this version...")
        self.restore_button.setAutoDefault(False)
        self.restore_button.clicked.connect(lambda _=False: self.restore())
        self.restore_button.setVisible(kind is not None)
        self.restore_button.setEnabled(False)
        row.addWidget(self.restore_button)
        row.addStretch()
        self.object_button = QPushButton("History")
        self.object_button.clicked.connect(lambda _=False: self.open_history())
        self.undelete_button = QPushButton("Restore...")
        self.undelete_button.clicked.connect(lambda _=False: self.undelete())
        for button in (self.object_button, self.undelete_button):
            button.setAutoDefault(False)
            button.setVisible(kind is None)
            button.setEnabled(False)
            row.addWidget(button)
        close = QPushButton("Close")
        close.setAutoDefault(False)  # Enter in a list must not close the window
        close.clicked.connect(lambda _=False: self.close())
        row.addWidget(close)
        self.reload()

    # -- the list -------------------------------------------------------------------
    def reload(self) -> None:
        self.commits = []
        self.list.clear()
        if self.kind:
            try:
                pending = self.version.uncommitted(self.kind, self.key)
            except (*_PROBLEMS, LookupError):
                pending = []
            if pending:
                self.list.addTopLevelItem(QTreeWidgetItem(["now", "you", _UNCOMMITTED]))
        self.load()

    def load(self) -> None:
        """The next page, off the GUI thread: svn asks the server."""
        if self.loading:
            return
        self.loading = True
        self.more_button.setEnabled(False)
        self.message.setText(self.message.text() or "Reading the history...")
        version, kind, key, skip = self.version, self.kind, self.key, len(self.commits)

        def work():
            return version.history(kind, key, limit=PAGE, skip=skip)

        background(self, work, self._loaded, self._failed)

    def _failed(self, exc: Exception) -> None:
        self.loading = False
        self.message.setText(f"No history: {exc}")

    def _loaded(self, commits: list[vcs.Commit]) -> None:
        self.loading = False
        self.commits += commits
        for commit in commits:
            item = QTreeWidgetItem([when(commit.date), commit.author, commit.message])
            item.setData(0, Qt.ItemDataRole.UserRole, commit)
            item.setToolTip(2, commit.message)
            self.list.addTopLevelItem(item)
        self.more_button.setVisible(len(commits) == PAGE)
        self.more_button.setEnabled(True)
        if self.list.currentItem() is None and self.list.topLevelItemCount():
            self.list.setCurrentItem(self.list.topLevelItem(0))
        elif not self.list.topLevelItemCount():
            joke = " A clean record. Suspicious." if theme.fun else ""
            self.message.setText(f"No commits yet.{joke}")

    # -- one commit -----------------------------------------------------------------
    def selected(self) -> vcs.Commit | None:
        item = self.list.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def _show(self) -> None:
        if self.list.currentItem() is None:
            return
        commit = self.selected()
        self.restore_button.setEnabled(commit is not None)
        if commit is None:
            self.message.setText(f"{_UNCOMMITTED}: saved on disk, in no commit.")
        else:
            head = f"{commit.message}\n{commit.author}, {when(commit.date)}, "
            body = f"\n\n{commit.body}" if commit.body else ""
            self.message.setText(f"{head}{commit.short}{body}")
        if not self.kind:
            self._read_files(commit)
            return
        try:
            if commit is None:
                changes = self.version.uncommitted(self.kind, self.key)
                file = self.version.root / self.version.object_path(self.kind, self.key)
                text = file.read_text(encoding="utf-8") if file.exists() else None
            else:
                changes = self.version.changes(commit.path, commit.rev)
                text = self.version.text(commit.path, commit.rev)
        except _PROBLEMS as exc:
            changes, text = [], None
            self.message.setText(f"Can't read this version: {exc}")
        else:
            # the body repeats the table beside it: the head is enough here
            if commit is not None:
                self.message.setText(f"{head}{commit.short}")
        fill_changes(self.changes, changes)
        self.text.setPlainText("The file is not there." if text is None else text)

    # -- the files of a commit (tree history) ------------------------------------------
    def _read_files(self, commit: vcs.Commit) -> None:
        """Off the GUI thread; an answer for a commit no longer selected is dropped."""
        self.files.clear()
        self._file_chosen()
        self._note("Reading the files...")
        version = self.version

        def current() -> bool:
            selected = self.selected()
            return selected is not None and selected.rev == commit.rev

        def done(found: list[dict]) -> None:
            if current():
                self._show_files(found)

        def failed(exc: Exception) -> None:
            if current():
                self._note(f"Can't list the files: {exc}")

        background(self, lambda: version.files(commit.rev), done, failed)

    def _note(self, text: str) -> None:
        self.files_note.setText(text)
        self.files_note.setVisible(bool(text))

    def _show_files(self, found: list[dict]) -> None:
        self.files.clear()
        for file in found:
            name = f"{file['kind']}/{file['key']}" if file["kind"] else file["path"]
            if file["old_path"]:
                name = f"{file['old_path']} → {file['path']}"
            if not file["exists"] and file["what"] != "deleted":
                name += " (no longer in the tree)"
            item = QTreeWidgetItem([file["what"], name])
            item.setData(0, Qt.ItemDataRole.UserRole, file)
            item.setToolTip(1, name)
            self.files.addTopLevelItem(item)
        self._note("" if found else "No file of the tree changed.")
        if found:
            self.files.setCurrentItem(self.files.topLevelItem(0))

    def selected_file(self) -> dict | None:
        item = self.files.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def _file_chosen(self) -> None:
        file = self.selected_file()
        object_ = file if file and file["kind"] else None
        there = bool(object_) and object_["exists"]
        gone = bool(object_) and not there and object_["what"] == "deleted"
        about = f" {object_['kind']}/{object_['key']}" if object_ else ""
        for button, usable, name in (
            (self.object_button, there, f"History of{about}"),
            (self.undelete_button, gone, f"Restore{about}"),
        ):
            button.setEnabled(usable)
            button.setAccessibleName(name)

    def _activate_file(self) -> None:
        if self.object_button.isEnabled():
            self.open_history()
        elif self.undelete_button.isEnabled():
            self.undelete()

    def open_history(self) -> None:
        file = self.selected_file()
        if file and self.object_button.isEnabled():
            self.window_._history(file["kind"], file["key"])

    def undelete(self) -> None:
        commit, file = self.selected(), self.selected_file()
        if commit and file and self.undelete_button.isEnabled():
            self.window_.restore_deleted(
                file["kind"], file["key"], file["path"], commit, self._restored
            )

    def restore(self) -> None:
        commit = self.selected()
        if commit:
            self.window_.restore_version(self.kind, self.key, commit, self._restored)

    def _restored(self) -> None:
        if isValid(self):
            self.reload()
