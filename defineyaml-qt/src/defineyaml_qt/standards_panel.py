"""Above the form of standards.yaml: what `standards_folder:` points at, as saved."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QWidget

from defineyaml_editor import standard_scaffold
from defineyaml_editor.cdisc import local_standards

from .standards_window import button, quiet


class FolderPanel(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.status = quiet()
        self.status.setAccessibleName("Standards folder")
        row.addWidget(self.status, 1)
        self.create_button = button(
            "Create this folder",
            lambda: editor.standards_requested.emit(editor, "create_folder"),
        )
        self.add_button = button(
            "Add standard from local folder...",
            lambda: editor.standards_requested.emit(editor, "add_standard"),
        )
        row.addWidget(self.create_button)
        row.addWidget(self.add_button)

    def refresh(self) -> None:
        document = self.editor.document
        if document.dirty:  # it shows the saved file
            return
        found = standard_scaffold.folder_status(document.root)
        count = 0
        if found["exists"]:
            try:
                listing = local_standards.list_files(found["resolved"])
                count = sum(len(g["files"]) for g in listing["categories"])
            except (local_standards.LocalStandardsError, OSError):
                pass
            text = f"✓ {found['resolved']} - {count} CSV file(s)"
        elif found["folder"]:
            text = f"⚠ {found['error']}"
        else:
            text = (
                "No standards folder set: nothing can be made from CSV exports. "
                "Set standards_folder and save."
            )
        self.status.setText(text)
        self.create_button.setVisible(found["creatable"])
        self.add_button.setEnabled(bool(count))
