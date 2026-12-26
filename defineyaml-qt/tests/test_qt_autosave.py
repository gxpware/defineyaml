"""Autosave in the desktop editor, by the web editor's rules."""

from __future__ import annotations

import shutil
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit
from test_qt_versioning import (
    METHOD,
    PATH,
    accept,
    clean,
    log,
    open_tree,
    put,
    repo,  # noqa: F401 - fixture
    set_text,
    versioned,  # noqa: F401 - fixture
    wait,
)

from defineyaml import tree
from defineyaml_editor import state
from defineyaml_qt.version_settings import SettingsDialog

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")


def until(qapp, condition, seconds=5.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "never happened"
        qapp.processEvents()
        time.sleep(0.005)


def switch_on(window) -> None:
    window._autosave_timer.setInterval(30)
    window.set_autosave(True)


def saved(window, qapp) -> None:
    """Until the autosave that is due has run."""
    until(qapp, lambda: not window._autosave_timer.isActive())


@pytest.fixture
def auto(window):
    switch_on(window)
    return window


def test_off_by_default_and_remembered_like_the_web_editor(window, qapp, tree_dir):
    assert not window.autosave_action.isChecked()
    file = next(a.menu() for a in window.menuBar().actions() if a.text() == "&File")
    assert window.autosave_action in file.actions()
    window._autosave_timer.setInterval(30)
    set_text(window, *METHOD, "not by itself")
    QTest.qWait(100)
    assert "not by itself" not in (tree_dir / PATH).read_text()

    window.autosave_action.trigger()  # what is unsaved is saved at once
    assert state.get_state(tree_dir)["autosave"] is True
    saved(window, qapp)
    assert "not by itself" in (tree_dir / PATH).read_text()

    window.close_tree()
    window.autosave_action.setChecked(False)
    window.open_tree(tree_dir)
    assert window.autosave_action.isChecked()


def test_the_settings_dialog_has_the_switch(window, qapp, tree_dir):
    def fill(dialog):
        assert isinstance(dialog, SettingsDialog)
        dialog.autosave.setChecked(True)

    accept(window, fill)
    window.version_settings()  # also without version control
    assert window.autosave_action.isChecked()
    assert state.get_state(tree_dir)["autosave"] is True


def test_typing_is_saved_and_cursor_selection_and_undo_stay(auto, qapp, tree_dir):
    window = auto
    window.activateWindow()
    qapp.processEvents()
    editor = window.open_object(*METHOD)
    editor.focus_path(("description",))
    field = QApplication.focusWidget()
    assert isinstance(field, QLineEdit) or hasattr(field, "textCursor")
    field.selectAll()
    QTest.keyClicks(field, "abcd")
    assert "abcd" not in (tree_dir / PATH).read_text()  # debounced
    QTest.keyClick(field, Qt.Key.Key_Left)
    QTest.keyClick(field, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)

    def where():
        if isinstance(field, QLineEdit):
            return field.cursorPosition(), field.selectedText()
        cursor = field.textCursor()
        return cursor.position(), cursor.selectedText()

    before, steps = where(), editor.undo_stack.count()
    saved(window, qapp)
    assert "abcd" in (tree_dir / PATH).read_text()
    assert window.statusBar().currentMessage() == "Saved"
    assert not editor.document.dirty and not window.isWindowModified()
    assert QApplication.focusWidget() is field
    assert where() == before
    assert editor.undo_stack.count() == steps

    QTest.keyClick(field, Qt.Key.Key_End)
    QTest.keyClicks(field, "e")  # merged into the same undo step, still noticed
    saved(window, qapp)
    assert "abcde" in (tree_dir / PATH).read_text()
    editor.undo_stack.undo()
    saved(window, qapp)
    assert "abcd" not in (tree_dir / PATH).read_text()


def test_an_open_cell_editor_stays_open(auto, qapp, tree_dir):
    window = auto
    editor = window.open_object("datasets", "dm")
    view = editor.listing.view
    put(editor, "label", "by autosave")
    column = [s.name for s in editor.listing.model.specs].index("label")
    index = editor.listing.model.index(0, column)
    view.edit(index)
    cell = view.findChild(QLineEdit)
    cell.setText("half typed")
    saved(window, qapp)
    assert "by autosave" in (tree_dir / "datasets/dm.yaml").read_text()
    assert "half typed" not in (tree_dir / "datasets/dm.yaml").read_text()
    assert view.findChild(QLineEdit) is cell and cell.text() == "half typed"


def test_invalid_changed_or_behind_a_dialog_is_not_saved(auto, qapp, tree_dir):
    window = auto
    original = (tree_dir / PATH).read_text()
    editor = set_text(window, *METHOD, "nonsense", field="type")
    saved(window, qapp)
    assert (tree_dir / PATH).read_text() == original
    assert "validation error" in window.statusBar().currentMessage()
    assert editor.error_list.count()
    editor.undo_stack.undo()

    dialog = QDialog(window)
    dialog.setModal(True)
    dialog.show()
    put(editor, "description", "after the dialog")
    QTest.qWait(150)
    assert (tree_dir / PATH).read_text() == original
    dialog.close()
    until(qapp, lambda: not editor.document.dirty)

    theirs = (tree_dir / PATH).read_text().replace("after the dialog", "theirs")
    (tree_dir / PATH).write_text(theirs)
    put(editor, "description", "mine")
    saved(window, qapp)
    assert (tree_dir / PATH).read_text() == theirs
    assert editor.document.dirty
    until(qapp, lambda: editor.banner.isVisible())
    assert not window.asked


def test_a_changed_name_waits_for_save(auto, qapp, tree_dir):
    window = auto
    editor = set_text(window, "datasets", "dm", "DEMO", field="name")
    put(editor, "label", "with a new name")
    saved(window, qapp)
    on_disk = tree.read_object(tree_dir, "datasets", "dm")
    assert on_disk["label"] == "with a new name" and on_disk["name"] == "DM"
    assert editor.document.data["name"] == "DEMO" and editor.document.dirty
    assert not window.asked
    window.answers["confirm"] = [True]
    window.save_current()
    assert window.asked[-1][0] == "confirm"
    renamed = window.current().document
    assert renamed.data["name"] == "DEMO" and not renamed.dirty


def test_a_new_object_is_saved_only_once_edited(auto, qapp, tree_dir):
    window = auto
    window.new_object("comments", "note")
    new = window.current()
    set_text(window, *METHOD, "something else")
    saved(window, qapp)
    assert not (tree_dir / "comments/note.yaml").exists()
    put(new, "description", "now")
    saved(window, qapp)
    assert "now" in (tree_dir / "comments/note.yaml").read_text()
    assert window.sidebar.selected() is not None


# -- autosaves and version control ----------------------------------------------------


def autosave(window, qapp, kind, key, text):
    set_text(window, kind, key, text)
    saved(window, qapp)
    wait(window, qapp)


@needs_git
def test_autosaves_are_one_commit_until_save(versioned, qapp, repo):  # noqa: F811
    window = versioned
    switch_on(window)
    autosave(window, qapp, *METHOD, "one")
    autosave(window, qapp, *METHOD, "two")
    assert log(repo) == ["start"] and "two" in (repo / PATH).read_text()
    window.save_current()  # nothing new to write: it commits what waits
    wait(window, qapp)
    assert log(repo) == ["Edit method labaval: description", "start"]
    clean(repo)


@needs_git
def test_another_object_or_action_commits_the_autosaves(versioned, qapp, repo):  # noqa: F811
    window = versioned
    switch_on(window)
    autosave(window, qapp, *METHOD, "one")
    set_text(window, "comments", "studyid_com", "elsewhere")
    until(qapp, lambda: len(log(repo)) == 2)
    wait(window, qapp)
    saved(window, qapp)
    wait(window, qapp)
    assert log(repo)[0] == "Edit method labaval: description"
    assert "elsewhere" in (repo / "comments/studyid_com.yaml").read_text()

    window.new_object("comments", "gone")
    put(window.current(), "description", "x")
    saved(window, qapp)
    wait(window, qapp)
    autosave(window, qapp, *METHOD, "two")
    window.open_object("comments", "gone")
    window.answers["confirm"] = [True]
    window.delete_current()
    wait(window, qapp)
    assert log(repo)[:2] == ["Delete comment gone", "Edit method labaval: description"]
    clean(repo)


@needs_git
def test_saving_another_object_commits_the_autosaves_first(versioned, qapp, repo):  # noqa: F811
    window = versioned
    switch_on(window)
    autosave(window, qapp, *METHOD, "one")
    window._autosave_timer.setInterval(60_000)
    editor = set_text(window, "comments", "studyid_com", "by hand")
    window.save_current()
    wait(window, qapp)
    assert not editor.document.dirty
    assert log(repo)[:2] == [
        "Edit comment studyid_com: description",
        "Edit method labaval: description",
    ]
    clean(repo)


@needs_git
def test_autosaves_are_committed_after_a_quiet_minute(versioned, qapp, repo):  # noqa: F811
    window = versioned
    switch_on(window)
    assert window._idle_timer.interval() == 60_000
    window._idle_timer.setInterval(100)
    autosave(window, qapp, *METHOD, "idle")
    until(qapp, lambda: len(log(repo)) == 2)
    wait(window, qapp)
    clean(repo)


@needs_git
@pytest.mark.parametrize("leave", ["close_tree", "close"])
def test_leaving_commits_the_autosaves(qapp, repo, leave):  # noqa: F811
    window = open_tree(qapp, repo, auto_commit=True)
    switch_on(window)
    autosave(window, qapp, *METHOD, "parting")
    assert log(repo) == ["start"]
    getattr(window, leave)()
    assert log(repo)[0] == "Edit method labaval: description"
    clean(repo)
    window.close()


@needs_git
def test_waiting_autosaves_are_committed_before_a_restore(versioned, qapp, repo):  # noqa: F811
    window = versioned
    switch_on(window)
    window.open_object("comments", "studyid_com")
    window.answers["confirm"] = [True]
    window.delete_current()
    wait(window, qapp)
    window.tree_history()
    wait(window, qapp)
    dialog = window.history_dialogs[-1]
    autosave(window, qapp, *METHOD, "waiting")
    assert window._waiting
    window.answers["confirm"] = [True]
    dialog.undelete()
    wait(window, qapp)
    assert [c.message for c in dialog.commits[:3]] == [
        "Restore deleted comments/studyid_com",
        "Edit method labaval: description",
        "Delete comment studyid_com",
    ]


@needs_git
def test_a_restore_without_automatic_commits(versioned, qapp, repo):  # noqa: F811
    window = versioned
    window.open_object("comments", "studyid_com")
    window.answers["confirm"] = [True]
    window.delete_current()
    wait(window, qapp)
    window.versioning.update_settings({"auto_commit": False})
    window.tree_history()
    wait(window, qapp)
    dialog = window.history_dialogs[-1]
    before = [c.rev for c in dialog.commits]
    window.answers["confirm"] = [True]
    dialog.undelete()
    wait(window, qapp)
    assert (repo / "comments/studyid_com.yaml").is_file()
    assert ("comments", "studyid_com") in window.editors
    assert [c.rev for c in dialog.commits] == before
