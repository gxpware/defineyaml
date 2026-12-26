"""The dialogs behind the actions, filled in and accepted without showing them."""

from pathlib import Path

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QLineEdit

from defineyaml_qt.launcher import FormDialog

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def fill(monkeypatch):
    """fill(text_for_each_line_edit..., kind=None): accept the next form dialog once."""

    def install(*texts, kind=None):
        queue = [True]

        def run(dialog):
            if not queue:
                return QDialog.DialogCode.Rejected
            queue.pop()
            if kind:
                combo = dialog.findChild(QComboBox)
                combo.setCurrentIndex(combo.findData(kind))
            for edit, text in zip(dialog.findChildren(QLineEdit), texts):
                if text is not None:
                    edit.setText(text)
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(FormDialog, "exec", run)

    return install


def test_new_tree_dialog(window, fill, tmp_path):
    fill(str(tmp_path), "made", "My study", "P-1")
    window.new_tree_dialog()
    assert window.root == tmp_path / "made"


def test_import_dialog(window, fill, qapp, tmp_path):
    fill(str(REPO / "define-xml/examples/adam.xml"), str(tmp_path), "imp")
    window.import_dialog()
    QThreadPool.globalInstance().waitForDone()
    for _ in range(5):
        qapp.processEvents()
    assert window.root == tmp_path / "imp"
    assert window.report_dialog("x").windowTitle() == "Import report"


def test_new_object_and_rename_dialogs(window, fill):
    fill("note", None, kind="comments")
    window.new_object_dialog()
    assert window.current().document.key == "note"
    window.drop_editor(window.current())
    window.open_object("codelists", "sex")
    fill("gender", "GENDER")
    window.rename_dialog()
    assert ("codelists", "gender") in window.editors
    assert window.current().document.data["name"] == "GENDER"


def test_open_and_export_file_dialogs(window, monkeypatch, qapp, tmp_path, tree_dir):
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tree_dir))
    window.choose_folder()
    assert window.root == tree_dir
    out = tmp_path / "out.xml"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    window.export_dialog()
    QThreadPool.globalInstance().waitForDone()
    qapp.processEvents()
    assert out.is_file()
