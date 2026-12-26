"""vcs on real git repositories: a bare remote and two clones, nothing of the user's."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from defineyaml import vcs
from defineyaml.vcs.base import run

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")

# a valid dataset with fields far enough apart to be changed independently
BASE = "name: DM\nlabel: one\ndomain: DM\n# 1\n# 2\n# 3\n# 4\nstructure: nine\nvariables: []\n"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def write(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    # LF on Windows too: tests compare what the repository holds
    (root / name).write_text(text, encoding="utf-8", newline="\n")


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


# else git starts a process of its own after a commit or push, whose lock file came and
# went while a fixture copied the repository
GITCONFIG = "[maintenance]\nauto=false\n"


def isolate(monkeypatch, home: Path) -> None:
    home.mkdir(exist_ok=True)
    (home / "gitconfig").write_text(GITCONFIG, encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_SSH_COMMAND", "GIT_SSH", "EMAIL"):
        monkeypatch.delenv(name, raising=False)
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.delenv(f"GIT_{who}_NAME", raising=False)
        monkeypatch.delenv(f"GIT_{who}_EMAIL", raising=False)


def identify(repo: Path, name: str) -> None:
    git(repo, "config", "user.name", name)
    git(repo, "config", "user.email", f"{name}@example.invalid")


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path / "home")


@pytest.fixture(scope="session")
def template(tmp_path_factory) -> Path:
    top = tmp_path_factory.mktemp("git-template")
    with pytest.MonkeyPatch.context() as patch:
        isolate(patch, top / "home")
        git(top, "init", "-q", "--bare", "-b", "main", "remote.git")
        git(top, "init", "-q", "-b", "main", "seed")
        identify(top / "seed", "seed")
        write(top / "seed", "datasets/DM.yaml", BASE)
        write(top / "seed", "methods/x.yaml", "name: x\n")
        git(top / "seed", "add", ".")
        git(top / "seed", "commit", "-qm", "start")
        git(top / "seed", "push", "-q", str(top / "remote.git"), "main")
    return top / "remote.git"


@pytest.fixture
def pair(template, tmp_path) -> tuple[Path, Path, Path]:
    """`(remote, anna, ben)`."""
    remote = tmp_path / "remote.git"
    shutil.copytree(template, remote)
    for name in ("anna", "ben"):
        git(tmp_path, "clone", "-q", str(remote), name)
        identify(tmp_path / name, name)
    return remote, tmp_path / "anna", tmp_path / "ben"


def edit(root: Path, old: str, new: str, name="datasets/DM.yaml") -> None:
    path = root / name
    write(root, name, path.read_text(encoding="utf-8").replace(old, new))


def publish(root: Path, message="change", push=True) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-qm", message)
    if push:
        git(root, "push", "-q")


def test_detect(pair, tmp_path, monkeypatch):
    _, anna, _ = pair
    assert vcs.detect(tmp_path / "home") is None
    assert vcs.detect(anna).system == "git"
    assert vcs.detect(anna / "datasets").repo_root == anna.resolve()
    write(anna, ".gitignore", "private/\n")
    write(anna, "private/t/study.yaml", "a: 1\n")
    assert vcs.detect(anna / "private" / "t") is None
    monkeypatch.setenv("PATH", "")
    assert vcs.detect(anna) is None


def test_commit_takes_only_its_paths(pair):
    _, anna, _ = pair
    write(anna, "staged.txt", "staged\n")
    git(anna, "add", "staged.txt")
    write(anna, "methods/x.yaml", "name: x\nstaged: 1\n")
    git(anna, "add", "methods/x.yaml")
    write(anna, "methods/x.yaml", "name: x\nunstaged: 2\n")
    write(anna, "other.yaml", "untracked: 1\n")
    edit(anna, "label: one", "label: 10")
    write(anna, "methods/new.yaml", "name: new\n")
    backend = vcs.detect(anna)
    before = git(anna, "diff", "--cached", "--", "staged.txt", "methods/x.yaml")

    commit = backend.commit(["datasets/DM.yaml", "methods/new.yaml"], "Edit DM\n\nbody")

    assert (commit.message, commit.body, commit.author) == ("Edit DM", "body", "anna")
    assert "T" in commit.date
    files = git(anna, "show", "--name-only", "--format=", "HEAD").split()
    assert files == ["datasets/DM.yaml", "methods/new.yaml"]
    assert git(anna, "diff", "--cached", "--", "staged.txt", "methods/x.yaml") == before
    assert (anna / "methods/x.yaml").read_text() == "name: x\nunstaged: 2\n"
    assert "?? other.yaml" in git(anna, "status", "--porcelain")
    assert backend.commit(["datasets/DM.yaml"], "nothing") is None


def test_commit_delete_and_move(pair):
    _, anna, _ = pair
    backend = vcs.detect(anna)
    (anna / "methods/x.yaml").rename(anna / "methods/y.yaml")
    assert backend.commit(["methods/x.yaml", "methods/y.yaml"], "Rename")
    git(anna, "rm", "-q", "methods/y.yaml")  # deletion already staged
    assert backend.commit(["methods/y.yaml"], "Delete")
    assert git(anna, "status", "--porcelain") == ""


def test_odd_names_in_a_subfolder(tmp_path):
    repo = tmp_path / "repo"
    git(tmp_path, "init", "-q", "-b", "main", "repo")
    tree = repo / "my tree ü"
    star = "" if sys.platform == "win32" else "*"  # not allowed in a Windows name
    names = ["methods/a b@2.yaml", f"methods/[x]{star}.yaml", "methods/é.yaml"]
    for name in names:
        write(tree, name, "name: a\n")
    write(tree, "methods/x1.yaml", "name: bystander\n")
    backend = vcs.detect(tree)  # no commits yet
    assert backend.status().pending == sorted([*names, "methods/x1.yaml"])
    assert backend.status().last is None
    assert backend.history(None) == []

    assert backend.commit(names, "Add")  # and no identity configured
    assert backend.status().pending == ["methods/x1.yaml"]
    assert backend.history(names[0])[0].path == names[0]
    assert backend.content(names[0], backend.history(None)[0].rev) == "name: a\n"
    assert git(repo, "log", "--format=%an <%ae>").count("@") == 1
    assert (tmp_path / "home/gitconfig").read_text() == GITCONFIG


def test_failing_hook_leaves_everything(pair):
    _, anna, _ = pair
    hook = anna / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho 'no tabs allowed' >&2\nexit 1\n", newline="\n")
    hook.chmod(0o755)
    edit(anna, "label: one", "label: 10")
    write(anna, "methods/new.yaml", "name: new\n")
    write(anna, "staged.txt", "s\n")
    git(anna, "add", "staged.txt")
    before = git(anna, "status", "--porcelain")
    with pytest.raises(vcs.VcsError, match="no tabs allowed"):
        vcs.detect(anna).commit(["datasets/DM.yaml", "methods/new.yaml"], "m")
    assert git(anna, "status", "--porcelain") == before


def test_status_busy_and_redaction(pair):
    _, anna, ben = pair
    backend = vcs.detect(anna)
    status = backend.status()
    assert (status.system, status.branch, status.user) == ("git", "main", "anna")
    assert (status.upstream, status.ahead, status.behind, status.busy) == (
        True,
        0,
        0,
        "",
    )
    edit(ben, "label: one", "label: 2")
    publish(ben)
    assert backend.status(fetch=True).behind == 1
    git(anna, "remote", "set-url", "origin", "https://u:s3cr@t@host.invalid/r.git")
    assert backend.status().remote == "https://host.invalid/r.git"
    result = backend.sync(True, True, "ff", "ask")
    assert result.state in ("offline", "error")
    assert "s3cr" not in result.message

    git(anna, "checkout", "-q", "--detach")
    assert "detached" in backend.status().busy
    with pytest.raises(vcs.VcsError, match="detached"):
        backend.commit(["datasets/DM.yaml"], "m")
    assert backend.sync(True, True, "ff", "ask").state == "error"


def test_pull_fast_forward_and_push(pair):
    _, anna, ben = pair
    edit(ben, "label: one", "label: 2")
    publish(ben)
    backend = vcs.detect(anna)
    result = backend.sync(True, True, "ff", "ask")
    assert (result.state, result.pulled, result.pushed) == ("ok", 1, 0)
    assert result.changed == ["datasets/DM.yaml"]
    assert backend.sync(True, True, "ff", "ask").state == "up-to-date"
    edit(anna, "structure: nine", "structure: eight")
    assert backend.commit_pending().message.startswith("Edit dataset DM")
    assert backend.sync(False, True, "ff", "ask").pushed == 1


def diverge(anna: Path, ben: Path, hers=("label: one", "label: A"), his=None) -> None:
    edit(ben, *(his or ("label: one", "label: B")))
    publish(ben)
    edit(anna, *hers)
    publish(anna, push=False)


def test_diverged_and_clean_merge(pair):
    _, anna, ben = pair
    diverge(anna, ben, his=("structure: nine", "structure: zero"))
    backend = vcs.detect(anna)
    head = git(anna, "rev-parse", "HEAD")
    assert backend.sync(True, True, "ff", "ask").state == "diverged"
    assert git(anna, "rev-parse", "HEAD") == head
    assert backend.sync(False, True, "ff", "ask").state == "diverged"  # push rejected

    result = backend.sync(True, True, "merge", "ask")
    assert (result.state, result.pulled, result.pushed) == ("ok", 1, 2)
    text = (anna / "datasets/DM.yaml").read_text()
    assert "label: A" in text
    assert "structure: zero" in text
    assert "Edited-by: anna" in git(anna, "log", "-1", "--format=%B")


def test_conflict_ask_changes_nothing_then_resolve(pair):
    _, anna, ben = pair
    diverge(anna, ben)
    write(anna, "untracked.yaml", "u: 1\n")
    backend = vcs.detect(anna)
    before, head = snapshot(anna), git(anna, "rev-parse", "HEAD")

    result = backend.sync(True, True, "merge", "ask")

    assert result.state == "conflicts"
    (conflict,) = result.conflicts
    assert conflict.path == "datasets/DM.yaml"
    assert "label: one" in conflict.base
    assert "label: A" in conflict.mine
    assert "label: B" in conflict.theirs
    assert (conflict.mine_by.author, conflict.theirs_by.author) == ("anna", "ben")
    assert conflict.reason == "both changed"
    assert snapshot(anna) == before
    assert git(anna, "rev-parse", "HEAD") == head
    assert not (anna / ".git/MERGE_HEAD").exists()

    assert backend.resolve({}, push=False).state == "conflicts"
    done = backend.resolve({"datasets/DM.yaml": "theirs"}, push=True)
    assert (done.state, done.pushed) == ("ok", 2)
    assert "label: B" in (anna / "datasets/DM.yaml").read_text()
    assert "<<<<" not in (anna / "datasets/DM.yaml").read_text()


@pytest.mark.parametrize(("side", "value"), [("mine", "A"), ("theirs", "B")])
def test_conflicts_by_side(pair, side, value):
    _, anna, ben = pair
    edit(ben, "structure: nine", "structure: zero")
    diverge(anna, ben)
    result = vcs.detect(anna).sync(True, False, "merge", side)
    assert result.state == "ok"
    text = (anna / "datasets/DM.yaml").read_text()
    assert f"label: {value}" in text
    assert "structure: zero" in text  # the hunk that didn't conflict is kept
    assert "<<<<" not in text


@pytest.mark.parametrize("side", ["mine", "theirs"])
@pytest.mark.parametrize("deleter", ["anna", "ben"])
def test_delete_modify(pair, side, deleter):
    _, anna, ben = pair
    for root, who in ((ben, "ben"), (anna, "anna")):
        if who == deleter:
            (root / "methods/x.yaml").unlink()
        else:
            write(root, "methods/x.yaml", "name: x\nchanged: 1\n")
        publish(root, push=who == "ben")
    backend = vcs.detect(anna)
    before = snapshot(anna)
    asked = backend.sync(True, False, "merge", "ask")
    assert asked.state == "conflicts"
    assert "deleted" in asked.conflicts[0].reason
    assert snapshot(anna) == before

    assert backend.sync(True, False, "merge", side).state == "ok"
    kept = (side == "mine") != (deleter == "anna")
    assert (anna / "methods/x.yaml").exists() == kept
    assert git(anna, "status", "--porcelain") == ""


def test_clean_merge_that_breaks_the_yaml(pair):
    _, anna, ben = pair
    diverge(
        anna,
        ben,
        ("name: DM\n", "name: DM\nrepeating: true\n"),
        ("structure: nine", "repeating: false\nstructure: nine"),
    )
    backend = vcs.detect(anna)
    before = snapshot(anna)

    result = backend.sync(True, True, "merge", "mine")

    assert result.state == "conflicts"
    assert "not valid" in result.conflicts[0].reason
    assert snapshot(anna) == before
    assert backend.resolve({"datasets/DM.yaml": "mine"}, push=False).state == "ok"
    assert (anna / "datasets/DM.yaml").read_bytes() == before["datasets/DM.yaml"]


def test_clean_merge_that_breaks_the_model(pair):
    _, anna, ben = pair
    middle = "".join(f"- {{code: {c}, decode: {c}}}\n" for c in "BCDEFG")
    write(ben, "codelists/c.yaml", f"name: C\nlabel: C\ntype: text\nterms:\n{middle}")
    publish(ben)
    git(anna, "pull", "-q")
    edit(ben, "terms:\n", "terms:\n- {code: A, decode: first}\n", "codelists/c.yaml")
    publish(ben)
    with (anna / "codelists/c.yaml").open("a") as file:
        file.write("- {code: A, decode: last}\n")
    publish(anna, push=False)
    result = vcs.detect(anna).sync(True, False, "merge", "ask")
    assert result.state == "conflicts"
    assert result.conflicts[0].path == "codelists/c.yaml"


def test_refuses_to_merge_over_uncommitted_or_ignored_files(pair):
    _, anna, ben = pair
    diverge(anna, ben, his=("structure: nine", "structure: zero"))
    backend = vcs.detect(anna)
    write(anna, "methods/x.yaml", "name: x\ndirty: 1\n")
    result = backend.sync(True, True, "merge", "ask")
    assert result.state == "error"
    assert "uncommitted" in result.message
    git(anna, "checkout", "-q", "methods/x.yaml")

    write(ben, "methods/secret.yaml", "name: his\n")
    publish(ben)
    write(anna, ".git/info/exclude", "methods/secret.yaml\n")
    write(anna, "methods/secret.yaml", "name: hers\n")
    result = backend.sync(True, True, "merge", "ask")
    assert result.state == "error"
    assert "secret" in result.message
    assert (anna / "methods/secret.yaml").read_text() == "name: hers\n"


def test_push_rejected_then_retried(pair, monkeypatch):
    _, anna, ben = pair
    diverge(anna, ben, his=("structure: nine", "structure: zero"))
    backend = vcs.detect(anna)
    real, calls = backend._fetch, []

    def late(remote):  # ben's push arrives just after the first fetch
        calls.append(remote)
        if len(calls) > 1:
            real(remote)

    monkeypatch.setattr(backend, "_fetch", late)
    result = backend.sync(True, True, "merge", "ask")
    assert (result.state, result.pulled, result.pushed, len(calls)) == ("ok", 1, 2, 2)


def test_offline_refused_and_no_remote(pair, tmp_path):
    remote, anna, _ = pair
    backend = vcs.detect(anna)
    edit(anna, "label: one", "label: 2")
    backend.commit_pending("mine")
    hook = remote / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n", newline="\n")
    hook.chmod(0o755)
    refused = backend.sync(True, True, "ff", "ask")
    assert refused.state == "error"
    assert "refused" in refused.message

    remote.rename(tmp_path / "gone")
    assert backend.sync(True, True, "ff", "ask").state == "offline"
    assert backend.sync(False, True, "ff", "ask").state == "offline"
    assert backend.history(None)[0].message == "mine"

    git(anna, "branch", "--unset-upstream")
    result = backend.sync(True, True, "ff", "ask")
    assert result.state == "no-remote"
    assert "git push -u origin main" in result.message


def test_history_follows_renames(pair):
    _, anna, _ = pair
    backend = vcs.detect(anna)
    (anna / "datasets/DM.yaml").rename(anna / "datasets/DM2.yaml")
    edit(anna, "name: DM", "name: DM2", "datasets/DM2.yaml")
    renamed = backend.commit(["datasets/DM.yaml", "datasets/DM2.yaml"], "rename")

    history = backend.history("datasets/DM2.yaml")

    assert [(c.message, c.path) for c in history] == [
        ("rename", "datasets/DM2.yaml"),
        ("start", "datasets/DM.yaml"),
    ]
    assert backend.history("datasets/DM2.yaml", limit=1, skip=1) == history[1:]
    assert backend.content(history[1].path, history[1].rev) == BASE
    assert backend.parent_content(history[0]) == BASE
    assert backend.parent_content(history[1]) is None
    assert backend.content("datasets/nope.yaml", renamed.rev) is None
    assert [c.message for c in backend.history(None)] == ["rename", "start"]
    for bad in ("HEAD", "--all", "abc"):
        with pytest.raises(vcs.VcsError):
            backend.content("datasets/DM.yaml", bad)


def test_conflict_outside_the_tree(pair):
    _, anna, ben = pair
    write(ben, "README", "base\n")
    publish(ben)
    git(anna, "pull", "-q")
    for root, text in ((ben, "ben\n"), (anna, "anna\n")):
        write(root, "README", text)
    publish(ben)
    publish(anna, push=False)
    backend = vcs.detect(anna / "datasets")
    result = backend.sync(True, False, "merge", "ask")
    assert [c.path for c in result.conflicts] == ["../README"]
    assert backend.resolve({"../README": "mine"}, push=False).state == "ok"
    assert (anna / "README").read_text() == "anna\n"


def test_commands_time_out(tmp_path):
    sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
    with pytest.raises(vcs.VcsError, match="was stopped") as error:
        run(sleeper, tmp_path, dict(os.environ), 0.2)
    assert error.value.timed_out
    with pytest.raises(vcs.VcsError, match="not installed"):
        run(["no-such-tool-xyz"], tmp_path, {}, 1)


def test_the_files_of_a_commit(pair):
    _, anna, _ = pair
    backend = vcs.detect(anna)
    (anna / "methods/x.yaml").rename(anna / "methods/y.yaml")
    write(anna, "notes.txt", "n\n")
    edit(anna, "label: one", "label: two")
    publish(anna, push=False)
    (anna / "datasets/DM.yaml").unlink()
    publish(anna, "gone", push=False)
    gone, moved, start = backend.history(None)

    def files(commit):
        return [(f.what, f.path, f.old_path) for f in backend.files(commit.rev)]

    assert files(start) == [
        ("added", "datasets/DM.yaml", ""),
        ("added", "methods/x.yaml", ""),
    ]
    assert files(moved) == [
        ("changed", "datasets/DM.yaml", ""),
        ("renamed", "methods/y.yaml", "methods/x.yaml"),
    ]
    assert files(gone) == [("deleted", "datasets/DM.yaml", "")]
    assert "label: two" in backend.content_before("datasets/DM.yaml", gone.rev)
    with pytest.raises(vcs.VcsError):
        backend.files("HEAD")


def test_a_conflict_over_a_renamed_file_shows_what_each_choice_gives(pair):
    _, anna, ben = pair
    git(ben, "mv", "datasets/DM.yaml", "datasets/DM2.yaml")
    edit(ben, "label: one", "label: ben", "datasets/DM2.yaml")
    publish(ben)
    edit(anna, "label: one", "label: anna")
    publish(anna, push=False)
    backend = vcs.detect(anna)

    (found,) = backend.sync(True, True, "merge", "ask").conflicts

    assert (found.path, found.reason) == ("datasets/DM2.yaml", "both changed")
    assert "label: anna" in found.mine
    assert backend.resolve({found.path: "mine"}, False).state == "ok"
    assert (anna / found.path).read_text() == found.mine
