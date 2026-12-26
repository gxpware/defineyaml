"""vcs on real Subversion repositories (file://), two working copies."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from defineyaml import vcs

pytestmark = pytest.mark.skipif(
    not (shutil.which("svn") and shutil.which("svnadmin")),
    reason="svn not installed",
)

# a valid dataset with fields far enough apart to be changed independently
BASE = "name: DM\nlabel: one\ndomain: DM\n# 1\n# 2\n# 3\n# 4\nstructure: nine\nvariables: []\n"


def svn(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["svn", "--non-interactive", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def write(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and ".svn" not in p.relative_to(root).parts
    }


def edit(root: Path, old: str, new: str, name="datasets/DM.yaml") -> None:
    path = root / name
    path.write_text(path.read_text().replace(old, new), encoding="utf-8")


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


@pytest.fixture(scope="session")
def template(tmp_path_factory) -> Path:
    top = tmp_path_factory.mktemp("svn-template")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HOME", str(top / "home"))
        subprocess.run(["svnadmin", "create", top / "repo"], check=True)
        write(top / "seed", "datasets/DM.yaml", BASE)
        write(top / "seed", "methods/x.yaml", "name: x\n")
        url = (top / "repo").as_uri()
        svn(top, "import", "-qm", "start", "seed", f"{url}/trunk")
    return top / "repo"


@pytest.fixture
def pair(template, tmp_path) -> tuple[Path, Path]:
    shutil.copytree(template, tmp_path / "repo")
    url = (tmp_path / "repo").as_uri()
    for name in ("anna", "ben"):
        svn(tmp_path, "checkout", "-q", f"{url}/trunk", name)
    return tmp_path / "anna", tmp_path / "ben"


def publish(root: Path, message="ben's change") -> None:
    svn(root, "add", "-q", "--force", ".")
    svn(root, "commit", "-qm", message)
    svn(root, "update", "-q")


def test_detect_and_status(pair, tmp_path):
    anna, _ = pair
    backend = vcs.detect(anna)
    status = backend.status()
    assert (status.system, status.branch) == ("svn", "^/trunk")
    assert (status.ahead, status.behind, status.busy, status.pending) == (
        0,
        None,
        "",
        [],
    )
    assert status.last.message == "start"
    assert status.remote.startswith("file://")
    assert vcs.detect(tmp_path) is None
    write(anna, "new tree/study.yaml", "a: 1\n")
    assert vcs.detect(anna / "new tree").status().pending == ["study.yaml"]
    svn(anna, "propset", "-q", "svn:ignore", "new tree", ".")
    assert vcs.detect(anna / "new tree") is None


def test_commit_add_modify_delete(pair):
    anna, _ = pair
    backend = vcs.detect(anna)
    write(anna, "methods/other.yaml", "name: other\n")
    write(anna, "methods/x.yaml", "name: x\nunrelated: 1\n")
    edit(anna, "label: one", "label: 2")
    new = "methods/sub dir/ä @2.yaml"
    write(anna, new, "name: a\n")

    commit = backend.commit(["datasets/DM.yaml", new], "Edit things\n\nbody ü")

    assert (commit.message, commit.body, commit.short) == (
        "Edit things",
        "body ü",
        "r2",
    )
    assert backend.status().pending == ["methods/other.yaml", "methods/x.yaml"]
    assert backend.commit(["datasets/DM.yaml"], "nothing") is None
    assert backend.content(new, commit.rev) == "name: a\n"
    (anna / new).unlink()
    (anna / new).parent.rmdir()
    assert backend.commit([new], "Delete")
    assert backend.history(None)[0].message == "Delete"


def test_commit_a_new_tree(pair):
    anna, _ = pair
    write(anna, "deep/tree/methods/a.yaml", "name: a\n")
    backend = vcs.detect(anna / "deep/tree")
    assert backend.commit(["methods/a.yaml"], "first")
    assert backend.status().pending == []
    assert backend.history("methods/a.yaml")[0].message == "first"


def test_rename_keeps_history(pair):
    anna, _ = pair
    backend = vcs.detect(anna)
    (anna / "datasets/DM.yaml").rename(anna / "datasets/DM2.yaml")
    edit(anna, "name: DM", "name: DM2", "datasets/DM2.yaml")
    backend.commit(["datasets/DM.yaml", "datasets/DM2.yaml"], "rename")

    history = backend.history("datasets/DM2.yaml")

    assert [(c.message, c.path) for c in history] == [
        ("rename", "datasets/DM2.yaml"),
        ("start", "datasets/DM.yaml"),
    ]
    assert backend.content(history[1].path, history[1].rev) == BASE
    assert backend.parent_content(history[0]) == BASE
    assert backend.parent_content(history[1]) is None
    assert backend.history(None, limit=1, skip=1)[0].message == "start"


def test_refused_commit_leaves_files(pair, tmp_path):
    anna, _ = pair
    hook = tmp_path / "repo/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho 'not today' >&2\nexit 1\n")
    hook.chmod(0o755)
    edit(anna, "label: one", "label: 2")
    write(anna, "methods/new/n.yaml", "name: n\n")
    (anna / "methods/x.yaml").rename(anna / "methods/y.yaml")
    before, status = snapshot(anna), svn(anna, "status")
    paths = [
        "datasets/DM.yaml",
        "methods/new/n.yaml",
        "methods/x.yaml",
        "methods/y.yaml",
    ]
    with pytest.raises(vcs.VcsError, match="not today"):
        vcs.detect(anna).commit(paths, "m")
    assert snapshot(anna) == before
    assert svn(anna, "status") == status


def test_update(pair):
    anna, ben = pair
    edit(ben, "label: one", "label: B")
    publish(ben)
    backend = vcs.detect(anna)
    assert backend.status(fetch=True).behind == 1
    result = backend.sync(True, True, "ff", "ask")
    assert (result.state, result.pulled, result.changed) == (
        "ok",
        1,
        ["datasets/DM.yaml"],
    )
    assert backend.sync(True, True, "ff", "ask").state == "up-to-date"
    edit(anna, "domain: DM", "domain: XX")
    backend.commit(["datasets/DM.yaml"], "own")
    assert backend.sync(True, True, "ff", "ask").state == "up-to-date"


def conflicting(anna: Path, ben: Path, his=("label: one", "label: B")) -> None:
    edit(ben, "structure: nine", "structure: zero")
    edit(ben, *his)
    publish(ben)
    edit(anna, "label: one", "label: A")


def test_conflict_ask_changes_nothing_then_resolve(pair):
    anna, ben = pair
    conflicting(anna, ben)
    backend = vcs.detect(anna)
    before, status = snapshot(anna), svn(anna, "status")
    assert backend.sync(True, False, "ff", "ask").state == "diverged"

    result = backend.sync(True, False, "merge", "ask")

    assert result.state == "conflicts"
    (conflict,) = result.conflicts
    assert conflict.path == "datasets/DM.yaml"
    assert "label: A" in conflict.mine
    assert "label: B" in conflict.theirs
    assert conflict.theirs_by.message == "ben's change"
    assert conflict.mine_by.message == "start"
    assert (snapshot(anna), svn(anna, "status")) == (before, status)

    assert backend.resolve({"datasets/DM.yaml": "theirs"}, push=False).state == "ok"
    assert (anna / "datasets/DM.yaml").read_bytes() == (
        ben / "datasets/DM.yaml"
    ).read_bytes()
    assert svn(anna, "status") == ""


@pytest.mark.parametrize(("side", "value"), [("mine", "A"), ("theirs", "B")])
def test_conflicts_by_side(pair, side, value):
    anna, ben = pair
    conflicting(anna, ben)
    result = vcs.detect(anna).sync(True, False, "merge", side)
    assert result.state == "ok"
    text = (anna / "datasets/DM.yaml").read_text()
    assert f"label: {value}" in text
    assert "structure: zero" in text
    assert "<<<<" not in text
    assert "C " not in svn(anna, "status")


@pytest.mark.parametrize("side", ["mine", "theirs"])
@pytest.mark.parametrize("deleter", ["anna", "ben"])
def test_delete_modify(pair, side, deleter):
    anna, ben = pair
    if deleter == "ben":
        svn(ben, "delete", "-q", "methods/x.yaml")
        write(anna, "methods/x.yaml", "name: x\nchanged: 1\n")
    else:
        write(ben, "methods/x.yaml", "name: x\nchanged: 1\n")
        (anna / "methods/x.yaml").unlink()
    publish(ben)
    backend = vcs.detect(anna)
    before = snapshot(anna)
    asked = backend.sync(True, False, "merge", "ask")
    assert asked.state == "conflicts"
    assert "deleted" in asked.conflicts[0].reason
    assert asked.conflicts[0].theirs_by.message == "ben's change"
    assert snapshot(anna) == before

    assert backend.sync(True, False, "merge", side).state == "ok"
    kept = (side == "mine") != (deleter == "anna")
    assert (anna / "methods/x.yaml").exists() == kept
    assert backend.status().busy == ""
    backend.commit_pending()
    assert backend.status().pending == []


def test_both_added(pair):
    anna, ben = pair
    write(ben, "methods/n.yaml", "name: his\n")
    publish(ben)
    write(anna, "methods/n.yaml", "name: hers\n")
    backend = vcs.detect(anna)
    result = backend.sync(True, False, "merge", "ask")
    assert result.conflicts[0].reason == "added on both sides"
    assert backend.sync(True, False, "merge", "mine").state == "ok"
    assert (anna / "methods/n.yaml").read_text() == "name: hers\n"
    assert backend.status().pending == ["methods/n.yaml"]


def test_clean_merge_that_breaks_the_yaml(pair):
    anna, ben = pair
    edit(ben, "structure: nine", "repeating: false\nstructure: nine")
    publish(ben)
    edit(anna, "name: DM\n", "name: DM\nrepeating: true\n")
    backend = vcs.detect(anna)
    before = snapshot(anna)
    result = backend.sync(True, False, "merge", "mine")
    assert result.state == "conflicts"
    assert "not valid" in result.conflicts[0].reason
    assert snapshot(anna) == before
    assert backend.resolve({"datasets/DM.yaml": "mine"}, push=False).state == "ok"
    assert snapshot(anna) == before


def test_offline(pair, tmp_path):
    anna, _ = pair
    backend = vcs.detect(anna)
    (tmp_path / "repo").rename(tmp_path / "gone")
    edit(anna, "label: one", "label: 2")
    assert backend.sync(True, True, "ff", "ask").state == "offline"
    with pytest.raises(vcs.VcsError):
        backend.commit(["datasets/DM.yaml"], "m")
    assert backend.status().pending == ["datasets/DM.yaml"]
    assert backend.status().last.rev == "1"


def test_incoming_folders(pair):
    anna, ben = pair
    write(ben, "comments/deep/c.yaml", "description: c\n")
    svn(ben, "delete", "-q", "methods")
    publish(ben)
    write(anna, "methods/x.yaml", "name: x\nmine: 1\n")
    backend = vcs.detect(anna)
    before = snapshot(anna)
    result = backend.sync(True, False, "merge", "ask")
    assert [c.path for c in result.conflicts] == ["methods/x.yaml"]
    assert snapshot(anna) == before

    result = backend.resolve({"methods/x.yaml": "mine"}, push=False)
    assert result.state == "ok"
    assert (anna / "comments/deep/c.yaml").exists()
    assert (anna / "methods/x.yaml").read_bytes() == before["methods/x.yaml"]
    assert backend.commit_pending("keep it")


def test_untracked_files_in_the_way(pair):
    anna, ben = pair
    write(ben, "methods/n.yaml", "name: his\n")
    publish(ben)
    svn(anna, "propset", "-q", "svn:ignore", "n.yaml", "methods")
    write(anna, "methods/n.yaml", "name: hers\n")
    result = vcs.detect(anna).sync(True, False, "merge", "theirs")
    assert result.state == "error"
    assert "in the way" in result.message
    assert (anna / "methods/n.yaml").read_text() == "name: hers\n"


def test_failed_update_keeps_my_work(pair, monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))  # the kept copies
    anna, ben = pair
    conflicting(anna, ben)
    backend = vcs.detect(anna)
    before = snapshot(anna)
    real = backend._out

    def broken(*args, **kwargs):
        if args[0] == "update":
            raise vcs.VcsError("cable pulled")
        return real(*args, **kwargs)

    monkeypatch.setattr(backend, "_out", broken)
    result = backend.sync(True, False, "merge", "theirs")
    assert result.state == "error"
    assert "Copies of your changed files" in result.message
    assert snapshot(anna) == before


def test_recorder_moves_into_an_odd_folder(pair):
    anna, _ = pair
    old = "methods/old d/ü @1 #%.yaml"
    write(anna, old, "name: a\n")
    backend = vcs.detect(anna)
    assert backend.commit([old], "add")
    with vcs.Recorder(anna, lambda: True).recording() as rec:
        (anna / "methods/new@").mkdir()
        (anna / old).rename(anna / "methods/new@/b@.yaml")
        (anna / old).parent.rmdir()
    assert rec.result.error == ""
    assert backend.status().pending == []
    history = backend.history("methods/new@/b@.yaml")
    assert [c.path for c in history] == ["methods/new@/b@.yaml", old]
    assert backend.parent_content(history[0]) == "name: a\n"


def test_an_uncommitted_add_that_disappears_is_forgotten(pair):
    anna, _ = pair
    backend = vcs.detect(anna)
    write(anna, "methods/y.yaml", "name: y\n")
    svn(anna, "add", "-q", "methods/y.yaml")
    (anna / "methods/y.yaml").unlink()
    write(anna, "methods/z.yaml", "name: z\n")

    assert backend.commit(["methods/y.yaml", "methods/z.yaml"], "moved")

    assert backend.status().pending == []


def test_a_folder_left_unversioned_does_not_block_updates(pair):
    anna, ben = pair
    write(ben, "methods/sub/b.yaml", "name: b\n")
    publish(ben)
    # as a refused commit leaves it
    write(anna, "methods/sub/a.yaml", "name: a\n")
    backend = vcs.detect(anna)

    result = backend.sync(True, True, "merge", "ask")

    assert result.state == "ok", result.message
    assert (anna / "methods/sub/a.yaml").read_text() == "name: a\n"
    assert (anna / "methods/sub/b.yaml").exists()
    assert backend.status().pending == ["methods/sub/a.yaml"]
    assert backend.commit_pending("mine")


def test_the_files_of_a_commit(pair):
    anna, ben = pair
    write(ben, "methods/sub/b.yaml", "name: b\n")
    write(ben, "notes.txt", "n\n")
    publish(ben)
    svn(ben, "move", "-q", "methods/sub", "methods/other")
    svn(ben, "delete", "-q", "methods/x.yaml")
    edit(ben, "label: one", "label: two")
    svn(ben, "commit", "-qm", "shuffle")
    svn(anna, "update", "-q")
    backend = vcs.detect(anna)
    shuffle, added = backend.history(None)[:2]

    def files(commit):
        return [(f.what, f.path, f.old_path) for f in backend.files(commit.rev)]

    assert files(added) == [("added", "methods/sub/b.yaml", "")]
    assert files(shuffle) == [
        ("changed", "datasets/DM.yaml", ""),
        ("renamed", "methods/other/b.yaml", "methods/sub/b.yaml"),
        ("deleted", "methods/x.yaml", ""),
    ]
    assert backend.content_before("methods/x.yaml", shuffle.rev) == "name: x\n"
