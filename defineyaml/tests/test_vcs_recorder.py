"""Recorder: commit exactly what an action changed."""

from __future__ import annotations

import os
import shutil
import threading
import time

import pytest
from test_vcs_git import git, identify, isolate, write

from defineyaml import vcs

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path / "home")
    root = tmp_path / "repo"
    git(tmp_path, "init", "-q", "-b", "main", "repo")
    identify(root, "anna")
    write(root, "methods/a.yaml", "name: a\n")
    write(root, "methods/b.yaml", "name: b\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "start")
    return root


def subjects(root):
    return git(root, "log", "--format=%s").splitlines()


def test_commits_what_changed_and_nothing_else(repo):
    write(repo, "methods/b.yaml", "name: b\nsomeone: else\n")
    recorder = vcs.Recorder(repo, lambda: True)
    with recorder.recording() as rec:
        write(repo, "methods/a.yaml", "name: a\nx: 1\n")
    assert rec.result.committed.message == "Edit method a: x"
    assert rec.result.error == ""
    assert "methods/b.yaml" in git(repo, "status", "--porcelain")
    with recorder.recording("Delete method a") as rec:
        (repo / "methods/a.yaml").unlink()
    assert subjects(repo)[0] == "Delete method a"
    with recorder.recording() as rec:
        pass
    assert rec.result == vcs.RecordResult()


def test_off_unversioned_and_problems(repo, tmp_path):
    with vcs.Recorder(repo, lambda: False).recording() as rec:
        write(repo, "methods/a.yaml", "name: a\nx: 1\n")
    plain = tmp_path / "plain"
    plain.mkdir()
    with vcs.Recorder(plain, lambda: True).recording() as other:
        write(plain, "study.yaml", "a: 1\n")
    assert rec.result == other.result == vcs.RecordResult()

    git(repo, "checkout", "-q", "--detach")
    with vcs.Recorder(repo, lambda: True).recording() as rec:
        write(repo, "methods/a.yaml", "name: a\nx: 2\n")
    assert "detached" in rec.result.error
    assert rec.result.committed is None


def test_body_raising_commits_nothing(repo):
    recorder = vcs.Recorder(repo, lambda: True)
    with recorder.recording(defer=True):
        write(repo, "methods/a.yaml", "name: a\nx: 1\n")
    with pytest.raises(RuntimeError), recorder.recording():
        write(repo, "methods/a.yaml", "name: a\nx: half\n")
        raise RuntimeError("save failed")
    assert recorder.flush() == vcs.RecordResult()
    assert subjects(repo) == ["start"]


def test_deferred_saves(repo):
    recorder = vcs.Recorder(repo, lambda: True, idle=60)
    for value in (1, 2, 3):
        with recorder.recording(defer=True) as rec:
            write(repo, "methods/a.yaml", f"name: a\nx: {value}\n")
    assert rec.result.committed is None
    assert subjects(repo) == ["start"]
    with recorder.recording(defer=True):  # another object: a is finished
        write(repo, "methods/b.yaml", "name: b\ny: 1\n")
    assert subjects(repo)[0] == "Edit method a: x"
    assert recorder.close().committed.message == "Edit method b: y"
    with recorder.recording(defer=True) as rec:  # closed: nothing left to wait for
        write(repo, "methods/b.yaml", "name: b\ny: 2\n")
    assert rec.result.committed


def test_idle_timer(repo):
    recorder = vcs.Recorder(repo, lambda: True, idle=0.1)
    with recorder.recording(defer=True):
        write(repo, "methods/a.yaml", "name: a\nx: 1\n")
    end = time.monotonic() + 10
    while not recorder.last_result.committed and time.monotonic() < end:
        time.sleep(0.05)
    assert subjects(repo)[0] == "Edit method a: x"


def test_two_threads_get_their_own_commits(repo):
    recorder = vcs.Recorder(repo, lambda: True)

    def save(name):
        with recorder.recording():
            write(repo, f"methods/{name}.yaml", f"name: {name}\nx: 1\n")
            time.sleep(0.05)

    threads = [threading.Thread(target=save, args=[n]) for n in "ab"]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(subjects(repo)[:2]) == ["Edit method a: x", "Edit method b: x"]


def test_unchanged_files_are_not_read_again(repo, monkeypatch):
    from defineyaml.vcs import recorder as module

    monkeypatch.setattr(module, "_SETTLED", -1)  # trust the stamps at once
    read = []
    monkeypatch.setattr(
        module, "read_bytes", lambda p: read.append(p.name) or p.read_bytes()
    )
    recorder = vcs.Recorder(repo, lambda: True)
    with recorder.recording():
        pass
    read.clear()
    file = repo / "methods/a.yaml"
    before = file.stat()
    with recorder.recording() as rec:
        time.sleep(0.02)  # past the clock's tick
        file.write_text("name: z\n")  # same size, same mtime put back
        os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert rec.result.committed
    assert set(read) == {"a.yaml"}
