"""Version control in the desktop editor, on real git repositories and no network."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLabel, QWidget
from qt_window import Window

from defineyaml import vcs
from defineyaml_editor.versioning import Versioning, save_settings
from defineyaml_qt import tasks, version_actions
from defineyaml_qt.conflicts import ConflictDialog
from defineyaml_qt.editor import SetValue
from defineyaml_qt.history import HistoryDialog
from defineyaml_qt.theme import MANAGER, theme
from defineyaml_qt.version_settings import SettingsDialog

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
METHOD = ("methods", "labaval")


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def init(root: Path) -> None:
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "start")


def log(root: Path) -> list[str]:
    return git(root, "log", "--format=%s").splitlines()


def wait(window, qapp) -> None:
    """Until no commit, sync or status call is under way or waiting."""
    for _ in range(500):
        qapp.processEvents()
        QThreadPool.globalInstance().waitForDone()
        qapp.processEvents()
        busy = window._job or window._polling or window._sync_timer.isActive()
        if not (busy or tasks.RUNNING):
            return
        time.sleep(0.01)
    raise AssertionError("background work never finished")


def open_tree(qapp, root: Path, **settings) -> Window:
    if settings:
        save_settings(root, settings)
    window = Window()
    window.show()
    assert window.open_tree(root)
    wait(window, qapp)
    return window


@pytest.fixture
def repo(tree_dir) -> Path:
    init(tree_dir)
    return tree_dir


@pytest.fixture
def versioned(qapp, repo):
    window = open_tree(qapp, repo, auto_commit=True)
    yield window
    wait(window, qapp)
    for editor in list(window.editors.values()):
        window.drop_editor(editor)
    window.close()


def put(editor, field, value):
    """An undoable edit, as typing in the field makes it."""
    editor.undo_stack.push(SetValue(editor, (field,), value, -1))
    return editor


def set_text(window, kind, key, value, field="description"):
    return put(window.open_object(kind, key), field, value)


def accept(window, fill=None):
    """The next dialogs are filled by `fill` and accepted."""

    def run(dialog):
        if fill:
            fill(dialog)
        return True

    window.run_dialog = run


def clean(root: Path) -> None:
    left = git(root, "status", "--porcelain", "--untracked-files=all")
    assert not left, left


def test_nothing_is_shown_without_version_control(window, qapp):
    wait(window, qapp)
    assert not window.vcs_button.isVisible()
    assert not window.sync_action.isVisible()
    assert not window.history_action.isVisible()
    assert "version" not in window.home.cards
    assert window.settings_action.isEnabled()
    window.open_palette()
    offered = " ".join(e.text for e in window.palette_box.entries)
    assert "Sync now" not in offered and "Settings" in offered
    window.palette_box.hide()
    dialog = SettingsDialog(window.versioning.info())
    assert not dialog.available and not dialog.switches
    said = " ".join(label.text() for label in dialog.findChildren(QLabel))
    assert "not under git or svn" in said
    set_text(window, *METHOD, "plain")
    window.save_current()
    assert not window.asked


def test_a_missing_git_is_not_an_error(qapp, repo, monkeypatch):
    monkeypatch.setenv("PATH", str(repo))
    window = open_tree(qapp, repo, auto_commit=True, auto_pull=True)
    assert not window.vcs_button.isVisible()
    assert window.versioning.info()["reason"] == "git is not installed"
    set_text(window, *METHOD, "plain")
    window.save_current()
    wait(window, qapp)
    assert not window.asked
    window.close()


def test_status_card_and_menu(versioned, qapp):
    window = versioned
    assert window.vcs_button.isVisible()
    assert window.vcs_button.text().endswith("main · all committed")
    assert window.vcs_button.accessibleName().startswith("Version control: branch main")
    assert window.home.cards["version"].note.text().startswith("Everything committed")
    window.home.cards["version"].click()
    assert window.history_dialogs[-1].kind is None
    window.open_palette()
    offered = [e.text for e in window.palette_box.entries]
    assert "⚡  Sync now (pull and push)" in offered
    window.palette_box.hide()
    theme.use(MANAGER)
    qapp.processEvents()
    assert window.vcs_button.text() == "main · all committed"


def test_every_action_is_one_commit_and_leaves_nothing_behind(versioned, qapp, repo):
    window = versioned

    def one(expected: str, act) -> None:
        before = len(log(repo))
        act()
        wait(window, qapp)
        assert len(log(repo)) == before + 1, (expected, log(repo)[:3])
        assert expected in log(repo)[0]
        clean(repo)

    def new():
        window.new_object("comments", "note")
        put(window.current(), "description", "n")
        window.save_current()

    one("Add comment note", new)
    set_text(window, *METHOD, "one")
    one("Edit method labaval: description", window.save_current)
    set_text(window, *METHOD, "two")
    set_text(window, "comments", "note", "m")
    one("Edit comment note, method labaval", window.save_all)

    window.open_object("comments", "note")
    window.answers["confirm"] = [True]
    one("Delete comment note", window.delete_current)

    one("Rename codelist sex", lambda: window._rename("codelists", "sex", "g", ""))
    one(
        "Rename codelists/g to GENDER",
        lambda: window._rename("codelists", "g", "g", "GENDER"),
    )

    def rename_through_save():
        set_text(window, "codelists", "g", "SEXES", field="name")
        window.answers["confirm"] = [True]
        window.save_current()

    one("codelist g", rename_through_save)

    editor = window.open_object("datasets", "dm")
    name = editor.document.data["variables"][2]["name"]
    window.answers["text"] = ["RENAMED"]
    one(
        f"Rename variable {name} to RENAMED in dm",
        lambda: window.rename_row(editor, 2),
    )

    values = window.open_object("valuelists", "adlb__aval")
    name = values.document.data["entries"][0]["name"]
    window.answers["text"] = ["ALANINE"]
    one(
        f"Rename value {name} to ALANINE in adlb__aval",
        lambda: window.rename_row(values, 0),
    )

    documents = window.open_object("documents", "documents")
    old = documents.document.data["documents"][0]["name"]
    window.answers["text"] = ["Another"]
    one(f"Rename document {old} to Another", lambda: window.rename_row(documents, 0))

    names = [d.data(0, 256)[1] for d in _datasets(window)]
    one(
        "Reorder datasets",
        lambda: window.set_dataset_order(list(reversed(names))),
    )

    def link(dialog):
        dialog.source.setCurrentIndex(dialog.source.findData("g"))

    window.new_object("codelists", "flag")
    put(window.current(), "name", "FLAG")
    put(window.current(), "type", "text")
    put(window.current(), "terms", [{"code": "Female"}, {"code": "Male"}])
    one("Add codelist flag", window.save_current)
    accept(window, link)
    flag = window.current()
    one("Link codelist flag to g", lambda: window.link_codelist(flag))
    one("Unlink codelist flag", lambda: window.unlink_codelist(flag))

    def copy(dialog):
        dialog.source.setCurrentIndex(dialog.source.findData("adsl"))
        item = dialog.variables.item(dialog.variables.count() - 1)
        item.setCheckState(version_actions.Qt.CheckState.Checked)

    accept(window, copy)
    dm = window.open_object("datasets", "dm")
    one("Copy variables from adsl to dm", lambda: window.copy_variables_into(dm))


def _datasets(window):
    tree = window.sidebar.tree
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        if top.data(0, 256)[0] == "datasets":
            return [top.child(j) for j in range(top.childCount())]
    return []


def test_off_by_default_then_commit_now(qapp, repo):
    window = open_tree(qapp, repo)
    set_text(window, *METHOD, "one")
    window.save_current()
    wait(window, qapp)
    assert log(repo) == ["start"]
    assert window.vcs_button.text().endswith("1 uncommitted")
    window.commit_now()
    wait(window, qapp)
    assert log(repo)[0] == "Edit method labaval: description"
    window.commit_now()
    wait(window, qapp)
    assert window.statusBar().currentMessage() == "Nothing to commit"
    window.close()


def test_a_failing_hook_keeps_the_save_and_says_so_once(versioned, qapp, repo):
    window = versioned
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'not today' >&2\nexit 1\n", newline="\n")
    hook.chmod(0o755)
    window.answers["error"] = [None]
    for text in ("one", "two"):
        editor = set_text(window, *METHOD, text)
        window.save_current()
        wait(window, qapp)
        assert not editor.document.dirty
    errors = [t for k, t in window.asked if k == "error"]
    assert len(errors) == 1 and "not today" in errors[0]
    assert "⚠" in window.vcs_button.text()
    assert "two" in (repo / PATH).read_text()


def test_settings_dialog_saves_the_choices(versioned, qapp):
    window = versioned

    def fill(dialog):
        dialog.switches["auto_push"].setChecked(True)
        dialog.choices["merge"]["merge"].setChecked(True)
        dialog.choices["conflicts"]["theirs"].setChecked(True)

    accept(window, fill)
    window.version_settings()
    wait(window, qapp)
    assert window.versioning.settings == {
        "auto_commit": True,
        "auto_pull": False,
        "auto_push": True,
        "merge": "merge",
        "conflicts": "theirs",
    }


def test_svn_settings_offer_no_push_and_no_merge(qapp):
    info = {
        "available": True,
        "reason": "",
        "settings": {
            "auto_commit": False,
            "auto_pull": False,
            "auto_push": False,
            "merge": "ff",
            "conflicts": "ask",
        },
        "status": {"system": "svn", "branch": "trunk", "remote": "", "user": "a"},
    }
    dialog = SettingsDialog(info)
    assert set(dialog.switches) == {"auto_commit", "auto_pull"}
    assert set(dialog.choices) == {"conflicts"}
    assert (
        "goes to the server" in dialog.switches["auto_commit"].accessibleDescription()
    )


def test_history_changes_full_file_and_restore(versioned, qapp, repo):
    window = versioned
    original = (repo / PATH).read_text()
    editor = set_text(window, *METHOD, "new words")
    window.save_current()
    wait(window, qapp)
    window.object_history()
    dialog = window.history_dialogs[-1]
    wait(window, qapp)
    assert [c.message for c in dialog.commits] == [
        "Edit method labaval: description",
        "start",
    ]
    assert dialog.changes.topLevelItem(0).text(0) == "description"
    assert dialog.changes.topLevelItem(0).text(2) == "new words"
    dialog.list.setCurrentItem(dialog.list.topLevelItem(1))
    assert dialog.text.toPlainText() == original

    put(editor, "description", "unsaved")
    window.answers["error"] = [None]
    dialog.restore()
    assert "unsaved edits" in window.asked[-1][1]
    editor.undo_stack.undo()

    window.answers["confirm"] = [False]
    dialog.restore()
    assert "new words" in (repo / PATH).read_text()
    dialog.list.setCurrentItem(dialog.list.topLevelItem(1))
    window.answers["confirm"] = [True]
    dialog.restore()
    wait(window, qapp)
    assert (repo / PATH).read_text() == original
    assert log(repo)[0].startswith("Restore methods/labaval to ")
    assert editor.document.data["description"] != "new words"
    assert not editor.banner.isVisible()
    assert len(dialog.commits) == 3
    clean(repo)


def test_history_shows_uncommitted_pages_and_the_tree(qapp, repo, monkeypatch):
    monkeypatch.setattr("defineyaml_qt.history.PAGE", 1)
    window = open_tree(qapp, repo)
    (repo / "comments" / "extra.yaml").write_text("description: x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "second")
    set_text(window, *METHOD, "one")
    window.save_current()
    window.object_history()
    dialog = window.history_dialogs[-1]
    wait(window, qapp)
    assert dialog.list.topLevelItem(0).text(2) == "Not committed yet"
    assert not dialog.restore_button.isEnabled()
    assert dialog.changes.topLevelItem(0).text(2) == "one"
    assert dialog.more_button.isVisible()
    window.tree_history()
    whole = window.history_dialogs[-1]
    wait(window, qapp)
    whole.load()
    wait(window, qapp)
    assert [c.message for c in whole.commits] == ["second", "start"]
    assert not whole.restore_button.isVisible()
    for editor_ in list(window.editors.values()):
        window.drop_editor(editor_)
    window.close()
    assert not whole.isVisible()


# -- synchronising ------------------------------------------------------------------


@pytest.fixture
def pair(tmp_path, repo):
    """(bare remote, my tree, a colleague's tree)."""
    bare = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "fetch", "-q", "origin")
    git(repo, "branch", "-q", "--set-upstream-to=origin/main")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(bare), str(other))
    return bare, repo, other


def theirs(other: Path, path: str, old: str, new: str, *, push=True) -> None:
    file = other / path
    text = file.read_text()
    assert old in text
    file.write_text(text.replace(old, new))
    git(other, "commit", "-qam", f"colleague: {new}")
    if push:
        git(other, "push", "-q")


def description(root: Path, path: str) -> str:
    lines = (root / path).read_text().splitlines()
    return next(line for line in lines if line.startswith("description:"))


PATH = "methods/labaval.yaml"


def test_pull_rereads_clean_tabs_and_protects_dirty_ones(qapp, pair):
    _, mine, other = pair
    window = open_tree(qapp, mine)
    clean_tab = window.open_object(*METHOD)
    dirty_tab = set_text(window, "comments", "studyid_com", "my words")
    other_path = "comments/studyid_com.yaml"
    for path in (PATH, other_path):
        theirs(other, path, description(other, path), "description: their words")
    window.sync_now()
    wait(window, qapp)
    assert clean_tab.document.data["description"] == "their words"
    assert not clean_tab.banner.isVisible()
    assert dirty_tab.document.data["description"] == "my words"
    window.open_object("comments", "studyid_com")
    assert dirty_tab.banner.isVisible()
    window.answers["conflict"] = ["cancel"]
    window.save_current()
    assert "their words" in (mine / other_path).read_text()
    for editor in list(window.editors.values()):
        window.drop_editor(editor)
    window.close()


def test_saving_pushes_and_opening_pulls(qapp, pair):
    bare, mine, other = pair
    theirs(other, PATH, description(other, PATH), "description: from afar")
    window = open_tree(qapp, mine, auto_commit=True, auto_pull=True, auto_push=True)
    assert "from afar" in (mine / PATH).read_text()
    set_text(window, *METHOD, "pushed")
    window.save_current()
    wait(window, qapp)
    assert log(bare)[0] == "Edit method labaval: description"
    assert not window.asked
    window.close()


def diverge(pair):
    _, mine, other = pair
    line = description(mine, PATH)
    theirs(other, PATH, line, "description: theirs")
    (mine / PATH).write_text(
        (mine / PATH).read_text().replace(line, "description: mine")
    )
    git(mine, "commit", "-qam", "my change")


@pytest.mark.parametrize("side", ["mine", "theirs"])
def test_conflicts_are_chosen_file_by_file(qapp, pair, side):
    _, mine, _ = pair
    diverge(pair)
    window = open_tree(qapp, mine, merge="merge")
    head = git(mine, "rev-parse", "HEAD")
    seen = []

    def cancel(dialog):
        seen.append(dialog)
        return False

    window.run_dialog = cancel
    window.sync_now()
    wait(window, qapp)
    (dialog,) = seen
    assert not dialog.resolve_button.isEnabled()
    assert dialog.tables["mine"].topLevelItem(0).text(2) == "mine"
    assert dialog.tables["theirs"].topLevelItem(0).text(2) == "theirs"
    assert "colleague" in dialog.who["theirs"].text()
    assert git(mine, "rev-parse", "HEAD") == head
    assert window.resolve_action.isVisible()

    def choose(dialog):
        dialog.radios[side].click()
        assert dialog.resolve_button.isEnabled()

    accept(window, choose)
    window.resolve_conflicts()
    wait(window, qapp)
    assert f"description: {side}" in (mine / PATH).read_text()
    assert not window.resolve_action.isVisible()
    window.close()


def test_conflict_dialog_keeps_earlier_choices(qapp):
    conflicts = [
        vcs.Conflict(p, "a: 1", "a: 2", "a: 3", None, None, "both changed")
        for p in ("x.yaml", "y.yaml")
    ]
    dialog = ConflictDialog(conflicts, {"x.yaml": "mine", "gone.yaml": "theirs"})
    assert dialog.choices() == {"x.yaml": "mine"}
    assert not dialog.resolve_button.isEnabled()
    dialog.choose_all("theirs")
    assert dialog.choices() == {"x.yaml": "theirs", "y.yaml": "theirs"}
    assert dialog.resolve_button.isEnabled()
    assert dialog.result() != QDialog.DialogCode.Accepted


def test_an_automatic_sync_that_fails_marks_the_status_only(qapp, pair):
    _, mine, _ = pair
    diverge(pair)
    window = open_tree(qapp, mine, auto_pull=True)
    assert "⚠ diverged" in window.vcs_button.text()
    assert not window.asked
    window.sync_now()
    wait(window, qapp)
    assert [kind for kind, _ in window.asked] == ["note"]
    window.close()


@pytest.fixture
def slow(monkeypatch):
    """Sync that hangs until released."""
    release, calls = threading.Event(), []

    def sync(self, **_):
        calls.append(1)
        release.wait(10)

    monkeypatch.setattr("defineyaml_editor.versioning.Versioning.sync", sync)
    yield release, calls
    release.set()


def test_saves_wait_for_a_sync_and_other_writes_refuse(versioned, qapp, repo, slow):
    window, (release, calls) = versioned, slow
    editor = set_text(window, *METHOD, "queued")
    window.sync_now()
    window.sync_now()
    window.save_current()
    assert editor.document.dirty
    assert "saving as soon" in window.statusBar().currentMessage()
    window.delete_current()
    assert (repo / PATH).exists()
    assert "Nothing was changed" in window.statusBar().currentMessage()
    release.set()
    wait(window, qapp)
    assert not editor.document.dirty and len(calls) == 1
    assert log(repo)[0] == "Edit method labaval: description"


def test_closing_during_a_sync_finishes_the_queued_save(qapp, repo, slow):
    release, _ = slow
    window = open_tree(qapp, repo, auto_commit=True)
    set_text(window, *METHOD, "last words")
    window.sync_now()
    window.save_current()
    threading.Timer(0.3, release.set).start()
    window.answers["save_changes"] = ["save"]
    assert window.close()
    assert "last words" in (repo / PATH).read_text()
    clean(repo)


def test_a_sync_outliving_the_window_is_harmless(qapp, repo, slow, monkeypatch):
    release, _ = slow
    monkeypatch.setattr(version_actions, "_CLOSE_WAIT_MS", 50)
    window = open_tree(qapp, repo)
    window.sync_now()
    assert window.close()
    window.deleteLater()
    qapp.processEvents()
    release.set()
    QThreadPool.globalInstance().waitForDone()
    qapp.processEvents()


def test_history_dialog_reports_what_it_cannot_read(qapp, versioned):
    dialog = HistoryDialog(versioned, versioned.versioning, *METHOD)
    wait(versioned, qapp)
    dialog._failed(vcs.VcsError("boom"))
    assert dialog.message.text() == "No history: boom"


@pytest.mark.skipif(
    not (shutil.which("svn") and shutil.which("svnadmin")), reason="svn not installed"
)
def test_svn_saves_are_commits_on_the_server(qapp, tree_dir, tmp_path, monkeypatch):
    def run(*args: str) -> str:
        return subprocess.run(args, check=True, capture_output=True, text=True).stdout

    monkeypatch.setenv("USER", "anna")
    repository = tmp_path / "svnrepo"
    run("svnadmin", "create", str(repository))
    url = repository.as_uri()
    run("svn", "import", "-qm", "start", str(tree_dir), url)
    copy = tmp_path / "svnwork"
    run("svn", "checkout", "-q", url, str(copy))
    window = open_tree(qapp, copy, auto_commit=True)
    assert window.vcs_button.isVisible()
    set_text(window, *METHOD, "to the server")
    window.save_current()
    wait(window, qapp)
    assert not window.asked
    assert "Edit method labaval" in run("svn", "log", url)
    assert not run("svn", "status", str(copy)).strip()
    window.close()


# -- commits off the GUI thread ---------------------------------------------------------


def slow_hook(repo: Path, seconds: float = 2) -> None:
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\nsleep {seconds}\n")
    hook.chmod(0o755)


def test_a_slow_hook_does_not_freeze_the_window(versioned, qapp, repo):
    window = versioned
    slow_hook(repo)
    editor = set_text(window, *METHOD, "one")
    ticks = []
    timer = QTimer(interval=20)
    timer.timeout.connect(lambda: ticks.append(window._job))
    timer.start()
    started = time.monotonic()
    window.save_current()
    assert time.monotonic() - started < 1
    assert not editor.document.dirty and window._job == "committing"
    assert "committing" not in window.vcs_button.text()  # not for a quick one
    QTest.qWait(600)
    assert ticks.count("committing") > 5
    assert window.vcs_button.text().endswith("committing...")

    put(editor, "description", "two")  # typing goes on
    assert editor.document.dirty and window.isWindowModified()
    window.save_current()
    assert "saving as soon" in window.statusBar().currentMessage()
    assert editor.document.dirty
    window.delete_current()
    assert "Nothing was changed" in window.statusBar().currentMessage()
    wait(window, qapp)
    timer.stop()
    assert not editor.document.dirty
    assert log(repo)[:2] == ["Edit method labaval: description"] * 2
    assert not window.asked
    clean(repo)


def test_closing_waits_for_the_commit(qapp, repo):
    window = open_tree(qapp, repo, auto_commit=True)
    slow_hook(repo, 1)
    set_text(window, *METHOD, "last")
    window.save_current()
    assert window.close()
    assert log(repo)[0] == "Edit method labaval: description"
    clean(repo)


def test_status_is_read_again_when_the_window_is_back(versioned, qapp, repo):
    window = versioned
    (repo / "comments" / "outside.yaml").write_text("description: x\n")
    other = QWidget()
    other.show()
    other.activateWindow()
    wait(window, qapp)
    assert window.vcs_button.text().endswith("all committed")
    window.activateWindow()
    qapp.processEvents()
    wait(window, qapp)
    assert window.vcs_button.text().endswith("1 uncommitted")


def test_load_more_shows_the_next_page(qapp, repo, monkeypatch):
    monkeypatch.setattr("defineyaml_qt.history.PAGE", 2)
    for message in ("second", "third"):
        (repo / "comments" / f"{message}.yaml").write_text("description: x\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", message)
    window = open_tree(qapp, repo)
    window.tree_history()
    dialog = window.history_dialogs[-1]
    wait(window, qapp)
    assert [c.message for c in dialog.commits] == ["third", "second"]
    assert dialog.more_button.isVisible()
    dialog.more_button.click()
    assert not dialog.more_button.isEnabled()  # one request at a time
    wait(window, qapp)
    assert [c.message for c in dialog.commits] == ["third", "second", "start"]
    assert dialog.list.topLevelItemCount() == 3
    assert not dialog.more_button.isVisible()
    window.close()


def test_an_action_that_saves_first_goes_on_after_the_commit(versioned, qapp, repo):
    window = versioned
    slow_hook(repo, 0.3)
    set_text(window, *METHOD, "saved first")
    editor = window.open_object("datasets", "dm")
    old = editor.document.data["variables"][2]["name"]
    window.answers["confirm"] = [True]
    window.answers["text"] = ["RENAMED"]
    window.rename_row(editor, 2)
    assert window._job == "committing" and window.answers["text"]
    wait(window, qapp)
    renamed, saved = log(repo)[:2]
    assert renamed.startswith(f"Rename variable {old} to RENAMED in dm")
    assert saved == "Edit method labaval: description"
    clean(repo)


# -- the tree history: the files of a commit, and deleted objects back ---------------

NOTE = ("comments", "studyid_com")
NOTE_PATH = "comments/studyid_com.yaml"


@pytest.fixture(params=["git", "svn"])
def either(request, qapp, tree_dir, tmp_path, monkeypatch):
    """A window on a tree under git, then under svn, committing automatically."""
    root = tree_dir
    if request.param == "git":
        init(root)
    else:
        if not (shutil.which("svn") and shutil.which("svnadmin")):
            pytest.skip("svn not installed")
        url = (tmp_path / "svnrepo").as_uri()
        root = tmp_path / "svnwork"
        for args in (
            ["svnadmin", "create", tmp_path / "svnrepo"],
            ["svn", "import", "-qm", "start", tree_dir, url],
            ["svn", "checkout", "-q", url, root],
        ):
            subprocess.run(args, check=True, capture_output=True)
    window = open_tree(qapp, root, auto_commit=True)
    yield window
    wait(window, qapp)
    for editor in list(window.editors.values()):
        window.drop_editor(editor)
    window.close()


def delete(window, qapp, kind, key) -> None:
    window.open_object(kind, key)
    window.answers["confirm"] = [True]
    window.delete_current()
    wait(window, qapp)


def tree_history(window, qapp) -> HistoryDialog:
    window.tree_history()
    wait(window, qapp)
    return window.history_dialogs[-1]


def listed(dialog) -> list[tuple[str, str]]:
    items = [
        dialog.files.topLevelItem(i) for i in range(dialog.files.topLevelItemCount())
    ]
    return [(item.text(0), item.text(1)) for item in items]


def test_a_deleted_object_is_restored_from_the_tree_history(either, qapp, monkeypatch):
    window = either
    root = window.root
    original = (root / NOTE_PATH).read_bytes()
    delete(window, qapp, *NOTE)
    assert not (root / NOTE_PATH).exists()
    other = set_text(window, *METHOD, "not saved yet")
    threads = []
    for name in ("files", "restore_deleted"):
        real = getattr(Versioning, name)

        def spy(*args, real=real):
            threads.append(threading.current_thread() is threading.main_thread())
            return real(*args)

        monkeypatch.setattr(Versioning, name, spy)

    dialog = tree_history(window, qapp)
    assert listed(dialog) == [("deleted", "comments/studyid_com")]
    assert dialog.files.accessibleName() == "Files of this commit"
    assert dialog.undelete_button.isEnabled() and not dialog.object_button.isEnabled()
    assert dialog.undelete_button.accessibleName() == "Restore comments/studyid_com"
    assert not dialog.restore_button.isVisible()

    window.answers["confirm"] = [False]
    dialog.undelete_button.click()
    assert not (root / NOTE_PATH).exists()

    window.answers["confirm"] = [True]
    dialog.files.setFocus()
    QTest.keyClick(dialog.files, Qt.Key.Key_Return)
    wait(window, qapp)
    assert dialog.isVisible()
    assert (root / NOTE_PATH).read_bytes() == original
    assert dialog.commits[0].message == "Restore deleted comments/studyid_com"
    assert window.current().document.path.name == "studyid_com.yaml"
    assert NOTE in window.editors
    assert window.sidebar.tree.findItems(
        "studyid_com", Qt.MatchFlag.MatchContains | Qt.MatchFlag.MatchRecursive
    )
    assert other.document.dirty
    assert other.document.data["description"] == "not saved yet"
    assert threads and not any(threads)

    # the object is there now: its own history instead of Restore
    assert listed(dialog) == [("added", "comments/studyid_com")]
    assert dialog.object_button.isEnabled() and not dialog.undelete_button.isEnabled()
    dialog.object_button.click()
    wait(window, qapp)
    assert window.history_dialogs[-1].kind == "comments"
    assert window.history_dialogs[-1].key == "studyid_com"


def test_restoring_a_deleted_object_that_cannot_be(either, qapp):
    window = either
    delete(window, qapp, *NOTE)
    dialog = tree_history(window, qapp)
    (window.root / NOTE_PATH).write_text("description: again\n")  # behind its back
    window.answers["confirm"] = [True]
    window.answers["error"] = [None]
    dialog.undelete()
    wait(window, qapp)
    assert "Not restored" in window.asked[-1][1]
    assert "exists again" in window.asked[-1][1]
    assert (window.root / NOTE_PATH).read_text() == "description: again\n"


def test_a_shallow_clone_says_why_files_are_not_listed(qapp, repo, tmp_path):
    set_up = repo / "comments" / "extra.yaml"
    set_up.write_text("description: x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "second")
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow))
    window = open_tree(qapp, shallow)
    dialog = tree_history(window, qapp)
    assert dialog.files_note.isVisible()
    assert "shallow clone" in dialog.files_note.text()
    assert not dialog.undelete_button.isEnabled()
    window.close()


def test_a_renamed_object_in_the_tree_history(versioned, qapp):
    window = versioned
    window._rename("codelists", "sex", "g", "")
    wait(window, qapp)
    dialog = tree_history(window, qapp)
    assert ("renamed", "codelists/sex.yaml → codelists/g.yaml") in listed(dialog)
    dialog.files.setCurrentItem(
        dialog.files.findItems("renamed", Qt.MatchFlag.MatchExactly)[0]
    )
    assert dialog.object_button.accessibleName() == "History of codelists/g"
    assert dialog.object_button.isEnabled()
    assert not dialog.undelete_button.isEnabled()
