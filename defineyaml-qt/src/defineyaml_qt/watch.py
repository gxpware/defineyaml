"""Notice when an open file changes on disk. Only a banner: edits are never touched
without being asked. Mixed into MainWindow.
"""

from __future__ import annotations

from PySide6.QtCore import QFileSystemWatcher, QTimer


class WatchActions:
    def init_watcher(self) -> None:
        self.watcher = QFileSystemWatcher(self)
        self._watch_timer = QTimer(self)
        self._watch_timer.setSingleShot(True)
        self._watch_timer.setInterval(150)  # editors write in several steps
        self._watch_timer.timeout.connect(self.check_disk)
        self.watcher.fileChanged.connect(lambda _: self._watch_timer.start())
        self.watcher.directoryChanged.connect(lambda _: self._watch_timer.start())

    def watch_files(self) -> None:
        """Watch the open files and their folders (a file replaced by renaming over
        it drops out of the watcher)."""
        wanted = set()
        for editor in self.editors.values():
            path = editor.document.path
            wanted.update(str(p) for p in (path, path.parent) if p.exists())
        watched = {*self.watcher.files(), *self.watcher.directories()}
        if watched - wanted:
            self.watcher.removePaths(list(watched - wanted))
        if wanted - watched:
            self.watcher.addPaths(list(wanted - watched))

    def check_disk(self) -> None:
        for editor in self.editors.values():
            document = editor.document
            if document.is_new or not document.changed_on_disk():
                editor.banner.hide()
                continue
            name = document.path.relative_to(document.root).as_posix()
            exists = document.path.exists()
            editor.banner.show_change(
                f"{name} changed on disk."
                if exists
                else f"{name} was deleted or moved. Your copy is the only one here.",
                reloadable=exists,
            )
        self.watch_files()

    def reload_from_banner(self, editor) -> None:
        editor.commit_pending()
        if editor.document.dirty and not self.confirm(
            "Reload", "Discard your changes and read the file again?"
        ):
            return
        if self.reload_editor(editor):
            editor.banner.hide()
            self.tree_changed()
