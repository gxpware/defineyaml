"""vcs against real servers on 127.0.0.1 (ssh, http, svnserve) and the less usual kinds
of repository. Nothing may wait for a prompt, and no password may show."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import astuple
from pathlib import Path

import pytest
import vcs_servers
from test_vcs_git import BASE, edit, git, identify, isolate, publish, write

from defineyaml import vcs

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
NEEDS = {
    name: pytest.mark.skipif(
        not all(shutil.which(t) for t in tools), reason=f"{name} not installed"
    )
    for name, tools in {
        "ssh": ("ssh", "sshd", "ssh-keygen"),
        "gpg": ("gpg", "gpgconf"),
        "lfs": ("git-lfs",),
        "svn": ("svn", "svnadmin", "svnserve"),
    }.items()
}
# the throwaway sshd and gpg home below are set up with POSIX paths
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX test setup")
FILE = "datasets/DM.yaml"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path / "home")


def hub(tmp_path: Path, name="hub.git", *init) -> Path:
    """A bare repository with one dataset on main."""
    bare = tmp_path / name
    git(tmp_path, "init", "-q", "--bare", "-b", "main", *init, name)
    seed = clone(bare, tmp_path / f"{name}.seed")
    write(seed, FILE, BASE)
    publish(seed, "start", push=False)
    git(seed, "push", "-q", "origin", "HEAD:main")
    return bare


def clone(url, folder: Path, *options: str) -> Path:
    git(folder.parent, "clone", "-q", *options, str(url), folder.name)
    identify(folder, folder.name)
    return folder


def change(root: Path, old: str, new: str):
    edit(root, old, new)
    return vcs.detect(root).commit_pending(f"{new}")


# -- ssh and http ------------------------------------------------------------------


@POSIX
@NEEDS["ssh"]
def test_over_ssh(tmp_path, monkeypatch):
    bare = hub(tmp_path)
    (tmp_path / "ssh").mkdir()
    ssh = vcs_servers.Ssh(tmp_path / "ssh", vcs_servers.free_port())
    monkeypatch.setenv("GIT_SSH_COMMAND", ssh.command())
    with ssh.serve():
        anna = clone(ssh.url(bare), tmp_path / "anna")
        ben = clone(ssh.url(bare), tmp_path / "ben")
        change(anna, "label: one", "label: anna")
        assert vcs.detect(anna).sync(True, True, "ff", "ask").pushed == 1
        change(ben, "label: one", "label: ben")
        backend = vcs.detect(ben)
        assert backend.sync(True, True, "merge", "ask").state == "conflicts"

        monkeypatch.setenv("GIT_SSH_COMMAND", ssh.command(key=ssh.other_key))
        refused = backend.sync(True, True, "merge", "ask")
        assert refused.state == "error"
        assert "Permission denied (publickey" in refused.message
        monkeypatch.setenv("GIT_SSH_COMMAND", ssh.command(known=tmp_path / "none"))
        unknown = backend.sync(True, True, "merge", "ask")
        assert unknown.state == "error"
        assert "Host key verification failed" in unknown.message
    monkeypatch.setenv("GIT_SSH_COMMAND", ssh.command())
    down = backend.sync(True, True, "merge", "ask")
    assert down.state == "offline"
    assert "Connection refused" in down.message


def test_over_http_nothing_prompts_and_no_password_shows(tmp_path, monkeypatch):
    hub(tmp_path)
    ben = clone(tmp_path / "hub.git", tmp_path / "ben")
    # a password window that waits for ever: it must not be opened
    askpass = tmp_path / "askpass"
    askpass.write_text("#!/bin/sh\nsleep 40\n")
    askpass.chmod(0o755)
    for name in ("GIT_ASKPASS", "SSH_ASKPASS"):
        monkeypatch.setenv(name, str(askpass))
    stored = tmp_path / "credentials"
    git(ben, "config", "credential.helper", f"store --file={stored.as_posix()}")
    change(ben, "label: one", "label: ben")
    backend = vcs.detect(ben)
    with vcs_servers.git_http(tmp_path, "anna:s3cr'et") as url:
        host = url.removeprefix("http://")
        cases = [
            (f"{url}/hub.git", "", "error"),  # no login
            (f"{url}/hub.git", "wr0ng", "error"),
            (f"http://anna:wr0ng@{host}/hub.git", "", "error"),
            (f"{url}/hub.git", "s3cr%27et", "ok"),
            (f"http://anna:s3cr'et@{host}/hub.git", "", "ok"),
        ]
        for remote, password, state in cases:
            git(ben, "remote", "set-url", "origin", remote)
            port = host.replace(":", "%3a")
            stored.write_text(
                f"http://anna:{password}@{port}\n" if password else "",
                encoding="utf-8",
                newline="\n",  # git takes a CR for a part of the host
            )
            if state == "ok":
                change(ben, "domain: DM", "domain: D2")
            started = time.monotonic()
            result = backend.sync(True, True, "ff", "ask")
            status = backend.status(fetch=True)
            assert time.monotonic() - started < 20
            assert result.state == state, result.message
            shown = f"{result.message} {astuple(status)}"
            assert not any(p in shown for p in ("s3cr", "wr0ng"))
            change(ben, "label: ", "label: x")


# -- kinds of repository -------------------------------------------------------------


@POSIX
@NEEDS["gpg"]
def test_signed_commits(tmp_path, monkeypatch):
    # not in tmp_path: gpg-agent's socket path has a limit (104 bytes on macOS)
    home = tempfile.mkdtemp(prefix="gpg", dir="/tmp")
    monkeypatch.setenv("GNUPGHOME", home)
    try:
        subprocess.run(
            ["gpg", "--batch", "--passphrase", "", "--quick-gen-key"]
            + ["ben <ben@example.invalid>", "ed25519", "sign", "never"],
            check=True,
            capture_output=True,
        )
        bare = hub(tmp_path)
        ben = clone(bare, tmp_path / "ben")
        anna = clone(bare, tmp_path / "anna")
        git(ben, "config", "commit.gpgsign", "true")
        assert change(ben, "label: one", "label: ben")
        assert git(ben, "log", "-1", "--format=%G?").strip() == "G"
        change(anna, "structure: nine", "structure: ten")
        git(anna, "push", "-q")
        backend = vcs.detect(ben)

        git(ben, "config", "user.signingkey", "0000000000000000")
        with pytest.raises(vcs.VcsError, match="gpg: .*No secret key"):
            change(ben, "domain: DM", "domain: D2")
        git(ben, "checkout", "-q", FILE)
        head = git(ben, "rev-parse", "HEAD")
        refused = backend.sync(True, True, "merge", "ask")
        assert refused.state == "error"
        assert "gpg:" in refused.message
        assert git(ben, "rev-parse", "HEAD") == head
        assert not backend.status().busy
        assert not backend.status().pending
    finally:
        subprocess.run(["gpgconf", "--kill", "gpg-agent"], check=False)
        shutil.rmtree(home, ignore_errors=True)


@NEEDS["lfs"]
def test_yaml_kept_by_git_lfs(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main", "work")
    work = tmp_path / "work"
    identify(work, "ben")
    git(work, "lfs", "install", "--local")
    git(work, "lfs", "track", "*.yaml")
    write(work, FILE, BASE)
    publish(work, "start", push=False)
    change(work, "label: one", "label: two")
    backend = vcs.detect(work)

    newest, first = backend.history(FILE)

    assert backend.content(FILE, first.rev) == BASE  # not the lfs pointer
    assert backend.parent_content(newest) == BASE
    assert backend.status().pending == []


def test_shallow_clone(tmp_path):
    bare = hub(tmp_path)
    seed = clone(bare, tmp_path / "seed")
    change(seed, "label: one", "label: two")
    git(seed, "push", "-q")
    shallow = clone(bare.as_uri(), tmp_path / "shallow", "--depth", "1")
    change(shallow, "label: two", "label: three")
    backend = vcs.detect(shallow)

    newest, oldest = backend.history(FILE)

    assert "label: two" in backend.parent_content(newest)
    for ask in (backend.parent_content, lambda c: backend.files(c.rev)):
        with pytest.raises(vcs.VcsError, match="shallow clone"):
            ask(oldest)
    assert backend.sync(True, True, "ff", "ask").pushed == 1


@pytest.mark.parametrize("case", ["sha256", "autocrlf", "worktree", "submodule"])
def test_other_repositories(tmp_path, case):
    init = ("--object-format=sha256",) if case == "sha256" else ()
    bare = hub(tmp_path, "hub.git", *init)
    if case == "worktree":
        main = clone(bare, tmp_path / "main")
        git(main, "worktree", "add", "-q", "-b", "side", str(tmp_path / "ben"))
        git(main, "branch", "-q", "-u", "origin/main", "side")
        ben = tmp_path / "ben"
    elif case == "submodule":
        sup = tmp_path / "super"
        git(tmp_path, "init", "-q", "-b", "main", "super")
        identify(sup, "s")
        add = ["-c", "protocol.file.allow=always", "submodule", "add", "-q"]
        git(sup, *add, "-b", "main", str(bare), "define")
        publish(sup, push=False)
        ben = sup / "define"
        identify(ben, "ben")
    else:
        options = ["-c", "core.autocrlf=true"] if case == "autocrlf" else []
        ben = clone(bare, tmp_path / "ben", *options)
    other = clone(bare, tmp_path / "other")
    backend = vcs.detect(ben)

    change(ben, "label: one", "label: ben")
    change(other, "label: one", "label: other")
    git(other, "push", "-q")

    assert backend.status().pending == []
    assert backend.sync(True, True, "merge", "ask").state == "conflicts"
    assert backend.sync(True, True, "merge", "theirs").state == "ok"
    newest = backend.history(None)[0]  # the merge
    assert "label: other" in backend.content(FILE, newest.rev)
    assert backend.status().pending == []
    if case == "autocrlf":  # a restore writes what a checkout would
        assert backend.content(FILE, newest.rev).count("\r\n") == BASE.count("\n")


# "*" and ":" are not allowed in a Windows name
@pytest.mark.parametrize(
    "name",
    ["a b/ž ✓ [1]", "-dash"]
    + ([] if sys.platform == "win32" else ["a b/ž ✓ [1]*", ":(top)x"]),
)
def test_awkward_paths(tmp_path, name):
    root = tmp_path / "repo" / name
    git(tmp_path, "init", "-q", "-b", "main", "repo")
    identify(tmp_path / "repo", "ben")
    odd = "methods/-x ž [a] '@2.yaml"
    write(root, odd, "name: a\n")  # no commit yet in this repository
    backend = vcs.detect(root)

    assert backend.history(None) == []
    assert backend.status().pending == [odd]
    assert backend.commit_pending().path == odd
    (root / odd).unlink()
    gone = backend.commit_pending()
    assert [(f.what, f.path) for f in backend.files(gone.rev)] == [("deleted", odd)]
    assert backend.content_before(odd, gone.rev) == "name: a\n"


# -- svnserve ------------------------------------------------------------------------


@NEEDS["svn"]
def test_over_svnserve(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".subversion").mkdir(parents=True)
    (home / ".subversion/servers").write_text(
        "[global]\nstore-passwords = yes\nstore-plaintext-passwords = yes\n"
    )
    write(tmp_path / "seed", FILE, BASE)
    (tmp_path / "repos").mkdir()
    subprocess.run(["svnadmin", "create", tmp_path / "repos/r"], check=True)

    def svn(*args):
        subprocess.run(
            ["svn", "--non-interactive", "-q", *args], cwd=tmp_path, check=True
        )

    svn("import", "-m", "start", "seed", (tmp_path / "repos/r").as_uri())
    with vcs_servers.svnserve(tmp_path / "repos", {"anna": "s3cret"}) as url:
        svn("checkout", "--username", "anna", "--password", "s3cret", f"{url}/r", "wc")
        backend = vcs.detect(tmp_path / "wc")
        edit(tmp_path / "wc", "label: one", "label: two")
        assert backend.commit_pending("two")
        edit(tmp_path / "wc", "label: two", "label: three")
        (tmp_path / "repos/r/conf/passwd").write_text("[users]\nanna = changed\n")
        for said in ("Password incorrect", "get username or password"):
            with pytest.raises(vcs.VcsError, match=said) as refused:
                backend.commit_pending("three")
            result = backend.sync(True, True, "merge", "ask")
            assert result.state == "error"
            assert said in result.message
            assert "s3cret" not in f"{refused.value} {result.message}"
            assert backend.status(fetch=True).pending == [FILE]
            shutil.rmtree(home / ".subversion/auth", ignore_errors=True)
    result = backend.sync(True, True, "merge", "ask")
    assert result.state == "offline"
    assert "Connection refused" in result.message
    assert os.path.exists(tmp_path / "wc" / FILE)


@POSIX
@NEEDS["svn"]
@NEEDS["ssh"]
def test_over_svn_ssh_and_nothing_prompts(tmp_path, monkeypatch):
    write(tmp_path / "seed", FILE, BASE)
    repo = tmp_path / "r"
    subprocess.run(["svnadmin", "create", repo], check=True)
    subprocess.run(
        ["svn", "import", "-q", "-m", "start", "seed", repo.as_uri()],
        cwd=tmp_path,
        check=True,
    )
    (tmp_path / "ssh").mkdir()
    ssh = vcs_servers.Ssh(tmp_path / "ssh", vcs_servers.free_port())
    allowed = tmp_path / "ssh/authorized_keys"
    server = shutil.which("svnserve")
    allowed.write_text(f'command="{server} -t" {allowed.read_text()}')
    # a password window: it must not be opened
    asked = tmp_path / "asked"
    askpass = tmp_path / "askpass"
    askpass.write_text(f"#!/bin/sh\ntouch '{asked}'\necho no\n")
    askpass.chmod(0o755)
    monkeypatch.setenv("SSH_ASKPASS", str(askpass))
    monkeypatch.setenv("DISPLAY", ":none")

    # as a user's own ssh would run: it may ask
    def svn_ssh(**options):
        command = ssh.command(**options).replace("-oBatchMode=yes", "")
        monkeypatch.setenv("SVN_SSH", f"{command} -p {ssh.port}")

    svn_ssh()
    with ssh.serve():
        for name in ("anna", "ben"):
            url = f"svn+ssh://{ssh.user}@127.0.0.1{repo}"
            subprocess.run(
                ["svn", "checkout", "-q", url, name], cwd=tmp_path, check=True
            )
        anna, ben = vcs.detect(tmp_path / "anna"), vcs.detect(tmp_path / "ben")
        edit(tmp_path / "anna", "label: one", "label: two")
        assert anna.commit_pending("two")
        assert ben.sync(True, True, "merge", "ask").state == "ok"
        assert "label: two" in (tmp_path / "ben" / FILE).read_text()
        newest = ben.history(FILE)[0]
        assert "label: one" in ben.parent_content(newest)

        for change_, said in (
            ({"known": tmp_path / "none"}, "Host key verification failed"),
            ({"key": ssh.other_key}, "Permission denied (publickey"),
        ):
            svn_ssh(**change_)
            refused = ben.sync(True, True, "merge", "ask")
            assert not asked.exists()
            assert (refused.state, said in refused.message) == ("error", True), (
                refused.message
            )
    svn_ssh()
    down = ben.sync(True, True, "merge", "ask")
    assert down.state == "offline", down.message
