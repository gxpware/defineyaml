"""The version-control layer both editors use, on real git repositories."""

import shutil
import subprocess
from pathlib import Path

import pytest

from defineyaml import tree
from defineyaml_editor import state, versioning
from defineyaml_editor.versioning import DEFAULTS, Versioning

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
METHOD = "# keep me\nname: M\ntype: Computation\ndescription: one\n"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    (tmp_path / "gitconfig").write_text(
        "[user]\nname=Anna\nemail=a@example.invalid\n"
        "[maintenance]\nauto=false\n"  # else a process of its own, after the commit
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")


@pytest.fixture
def root(tmp_path) -> Path:
    root = tmp_path / "work" / "define"
    (root / "methods").mkdir(parents=True)
    (root / "methods" / "m.yaml").write_text(METHOD)
    git(root.parent, "init", "-q", "-b", "main")
    git(root.parent, "add", "-A")
    git(root.parent, "commit", "-qm", "start")
    return root


def edit(version: Versioning, text: str, **options):
    with version.recording(**options) as record:
        data = tree.read_object(version.root, "methods", "m")
        data["description"] = text
        tree.save_object(version.root, "methods", "m", data)
    return record.result


def test_everything_is_off_until_switched_on(root):
    version = Versioning(root)
    assert version.settings == DEFAULTS
    assert edit(version, "two").committed is None
    assert version.info()["status"]["pending"] == ["methods/m.yaml"]
    assert version.sync(automatic=True) is None
    (change,) = version.uncommitted("methods", "m")
    assert (change.where, change.old, change.new) == ("description", "one", "two")
    assert version.commit_pending().author == "Anna"
    assert not version.info()["status"]["pending"]


def test_settings_are_checked_and_kept_per_tree(root, tmp_path):
    version = Versioning(root)
    for bad in ({"merge": "force"}, {"auto_push": "yes"}, {"nope": True}):
        with pytest.raises(ValueError, match="allowed|unknown"):
            version.update_settings(bad)
    version.update_settings({"auto_commit": True, "conflicts": "mine"})
    assert Versioning(root).settings["conflicts"] == "mine"
    assert versioning.get_settings(tmp_path) == DEFAULTS
    state.update_state(root, {"versioning": {"merge": "junk", "auto_pull": True}})
    assert versioning.get_settings(root) == {**DEFAULTS, "auto_pull": True}


def test_who_did_what_and_back_again(root):
    version = Versioning(root)
    version.update_settings({"auto_commit": True})
    assert edit(version, "two").committed.message == "Edit method m: description"
    with version.recording():
        tree.move_object(root, "methods", "m", "sub/m2")
    newest, middle, first = version.history("methods", "sub/m2")
    assert (first.path, newest.path) == ("methods/m.yaml", "methods/sub/m2.yaml")
    (change,) = version.changes(middle.path, middle.rev)
    assert (change.old, change.new) == ("one", "two")
    assert len(version.history()) == 3

    result = version.restore("methods", "sub/m2", first.path, first.rev)
    assert result.committed.message.startswith("Restore methods/sub/m2 to ")
    assert (root / "methods" / "sub" / "m2.yaml").read_text() == METHOD


def test_restore_undeletes_and_refuses_what_is_not_valid(root):
    version = Versioning(root)
    version.update_settings({"auto_commit": True})
    start = version.history()[0].rev
    with version.recording():
        tree.delete_object(root, "methods", "m")
    version.restore("methods", "m", "methods/m.yaml", start)
    assert (root / "methods" / "m.yaml").read_text() == METHOD
    (root / "methods" / "m.yaml").write_text("name: [\n")
    broken = version.commit_pending()
    with pytest.raises(ValueError, match="not valid"):
        version.restore("methods", "m", "methods/m.yaml", broken.rev)
    with pytest.raises(ValueError, match="exist"):
        version.restore("methods", "x", "methods/x.yaml", start)


def test_switching_off_commits_what_was_waiting(root):
    version = Versioning(root)
    version.update_settings({"auto_commit": True})
    edit(version, "two", defer=True)
    edit(version, "three", defer=True)
    assert len(version.history()) == 1
    version.update_settings({"auto_commit": False})
    assert len(version.history()) == 2


def test_without_version_control_or_without_git(tmp_path, root, monkeypatch):
    plain = tmp_path / "plain"
    (plain / "methods").mkdir(parents=True)
    (plain / "methods" / "m.yaml").write_text(METHOD)
    version = Versioning(plain)
    version.update_settings({"auto_commit": True, "auto_push": True})
    assert edit(version, "two").error == ""
    assert version.sync(automatic=True) is None
    info = version.info()
    assert not info["available"]
    assert "not under git or svn" in info["reason"]

    monkeypatch.setenv("PATH", str(tmp_path))
    info = Versioning(root).info()
    assert (info["available"], info["reason"]) == (False, "git is not installed")


def test_a_deleted_object_comes_back(root):
    version = Versioning(root)
    version.update_settings({"auto_commit": True})
    with version.recording():
        tree.delete_object(root, "methods", "m")
    deletion = version.history()[0].rev
    (change,) = version.files(deletion)
    assert (change["what"], change["kind"], change["key"], change["exists"]) == (
        "deleted",
        "methods",
        "m",
        False,
    )

    done = version.restore_deleted(change["path"], deletion)

    assert done.committed.message == "Restore deleted methods/m"
    assert (root / "methods/m.yaml").read_text() == METHOD
    with pytest.raises(ValueError, match="exists again"):
        version.restore_deleted(change["path"], deletion)


def test_a_new_tree_then_auto_commit(root):
    new = root.parent / "new"
    (new / "methods").mkdir(parents=True)
    (new / "study.yaml").write_text("name: s\n")
    for name in ("m", "n"):
        (new / "methods" / f"{name}.yaml").write_text(METHOD)
    version = Versioning(new)
    version.update_settings({"auto_commit": True})

    saved = edit(version, "two").committed  # one object, only that object

    assert git(new, "show", "--name-only", "--format=", saved.rev).split() == [
        "new/methods/m.yaml"
    ]
    rest = version.commit_pending()
    assert rest.message == "Add the define tree (2 files)"
