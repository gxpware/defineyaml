"""What git and svn share: the result types, the one way a command is run, the backend
interface and the lock per repository.

Everything here errs towards doing nothing: the files are people's regulatory metadata.
"""

from __future__ import annotations

import getpass
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from contextlib import suppress
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path, PurePosixPath
from typing import Literal

from .. import tree
from ..io import yaml_io
from ..io.yaml_io import LOAD_ERRORS
from . import describe

LOCAL_TIMEOUT = 15.0
NETWORK_TIMEOUT = 60.0

Merge = Literal["ff", "merge"]
Conflicts = Literal["ask", "mine", "theirs"]
Side = Literal["mine", "theirs"]
State = Literal[
    "ok", "up-to-date", "diverged", "conflicts", "offline", "error", "no-remote"
]


class VcsError(Exception):
    """A short, readable message, safe to show: credentials are stripped from it."""

    def __init__(self, message: str, stderr: str = "", timed_out: bool = False):
        super().__init__(redact(message))
        self.stderr = redact(stderr)
        self.timed_out = timed_out


@dataclass(frozen=True)
class Commit:
    rev: str
    short: str
    author: str
    date: str  # ISO 8601 with offset
    message: str  # the subject line
    body: str
    path: str  # tree-relative at that revision; "" when not about one file


@dataclass(frozen=True)
class FileChange:
    """A tree file a commit touched."""

    path: str  # tree-relative
    what: str  # "added" | "changed" | "deleted" | "renamed"
    old_path: str = ""  # of a rename


@dataclass(frozen=True)
class Status:
    system: str  # "git" or "svn"
    branch: str
    user: str
    remote: str
    upstream: bool
    ahead: int
    behind: int | None  # as last fetched; None: unknown (svn without fetch)
    pending: list[str]
    busy: str
    last: Commit | None


@dataclass(frozen=True)
class Conflict:
    path: str
    base: str | None  # None: the file is absent there
    mine: str | None
    theirs: str | None
    mine_by: Commit | None
    theirs_by: Commit | None
    reason: str


@dataclass(frozen=True)
class SyncResult:
    state: State
    message: str
    pulled: int = 0
    pushed: int = 0
    changed: list[str] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)


# -- running commands ----------------------------------------------------------------

_URL_USERINFO = re.compile(r"([a-zA-Z][\w+.-]*://)[^/\s]*@")  # "'" is legal in one
_URL_QUERY = re.compile(r"([a-zA-Z][\w+.-]*://[^\s'\"?#]*)[?#][^\s'\"]*")


def redact(text: str) -> str:
    """`text` without the user:password (or token) part, and the query, of any URL."""
    return _URL_QUERY.sub(r"\1", _URL_USERINFO.sub(r"\1", text))


def base_env() -> dict[str, str]:
    env = dict(os.environ)
    env["LC_ALL"] = "C.UTF-8"  # messages are matched in English, names stay UTF-8
    env.pop("LANGUAGE", None)
    env["SSH_ASKPASS_REQUIRE"] = "never"  # no password window; ssh-agent still works
    # a PyInstaller binary's own libraries would break the system git/ssh/svn
    if getattr(sys, "frozen", False):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
    return env


def _stop(process: subprocess.Popen) -> None:
    """End the command and what it started (ssh, hooks). TERM first: git then removes
    its lock files."""
    for name in ("SIGTERM", "SIGKILL"):
        with suppress(OSError):
            if os.name == "posix":
                os.killpg(process.pid, getattr(signal, name))
            else:
                process.kill()
        try:
            process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            continue
        return


def run(
    argv: list[str], cwd: Path, env: dict[str, str], timeout: float
) -> tuple[int, bytes, str]:
    """`(returncode, stdout, stderr)`. No shell, no stdin, never waits for ever."""
    tool = argv[0]
    try:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=os.name == "posix",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as exc:
        if shutil.which(tool) is None:
            raise VcsError(f"{tool} is not installed") from exc
        raise VcsError(f"{tool} could not be run: {exc}") from exc
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _stop(process)
        raise VcsError(
            f"{tool} took longer than {timeout:.0f} s and was stopped", timed_out=True
        ) from exc
    except BaseException:
        _stop(process)
        raise
    return process.returncode, out, err.decode("utf-8", errors="replace")


_CAUSE = re.compile(
    r"^svn: E|^ssh: |^gpg: |Permission denied \(|Host key verification failed"
)


def error_line(stderr: str) -> str:
    """The tool's own most telling line."""
    lines = [
        line.strip()
        for line in stderr.splitlines()
        if line.strip() and not line.startswith("hint:")
    ]
    if not lines:
        return "no message"
    marked = [line for line in lines if line.startswith(("fatal:", "error:"))]
    line = marked[-1] if marked else lines[-1]
    # the reason, where the line above only says that something went wrong
    cause = next((x for x in lines if _CAUSE.search(x)), None)
    if cause and cause != line:
        line = f"{cause} {line}"
    return line[:300]


_AUTH = (
    "permission denied",
    "authentication failed",
    "authorization failed",
    "could not read username",
    "could not read password",
    "terminal prompts disabled",
    "e170001",
    "e215004",
    "host key verification failed",
)
_OFFLINE = (
    "could not resolve",
    "connection refused",
    "connection timed out",
    "network is unreachable",
    "no route to host",
    "unable to access",
    "unable to connect",
    "could not read from remote repository",
    "does not appear to be a git repository",
    "e170013",
    "e180001",
    "e670002",
    "e000111",
)


def network_state(error: VcsError) -> State:
    """ "offline" (try again later) or "error" (someone has to fix something)."""
    text = error.stderr.lower()
    if any(sign in text for sign in _AUTH):
        return "error"
    if error.timed_out or any(sign in text for sign in _OFFLINE):
        return "offline"
    return "error"


# -- the tree's files ----------------------------------------------------------------


def is_yaml(path: str) -> bool:
    """A tree-relative path of tree content (dot-directories are not: .git, .cache)."""
    parts = PurePosixPath(path).parts
    return path.endswith((".yaml", ".yml")) and not any(
        part.startswith(".") for part in parts[:-1]
    )


def yaml_files(root: Path) -> list[str]:
    found = []
    for directory, names, files in os.walk(root):
        names[:] = [n for n in names if not n.startswith(".")]
        relative = Path(directory).relative_to(root)
        found.extend(
            (relative / name).as_posix()
            for name in files
            if name.endswith((".yaml", ".yml"))
        )
    return sorted(found)


def read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None


def text_of(data: bytes | None) -> str | None:
    return None if data is None else data.decode("utf-8", errors="replace")


def _kind_of(path: str) -> str | None:
    parts = PurePosixPath(path).parts
    for kind, spec in tree.KIND_SPECS.items():
        if spec.singleton and path == spec.filename:
            return kind
        if not spec.singleton and len(parts) > 1 and parts[0] == spec.subdir:
            return kind
    return None


def invalid_reason(path: str, data: bytes) -> str:
    """Why this tree file can't be used, or "" if it loads and (kind known) validates."""
    try:
        loaded = yaml_io.load(StringIO(data.decode("utf-8")))
        kind = _kind_of(path)
        if kind and path.endswith(".yaml"):
            tree.validate(kind, tree._plain(loaded))
    except (
        *LOAD_ERRORS,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ) as exc:
        lines = str(exc).strip().splitlines()
        return " ".join(line.strip() for line in lines[:3])[:200] or type(exc).__name__
    return ""


def inside(path: str) -> str:
    """`path` normalised, if it names something inside the tree."""
    pure = PurePosixPath(path.replace("\\", "/"))
    if not path or pure.is_absolute() or ".." in pure.parts or str(pure) == ".":
        raise VcsError(f"not a file of this tree: {path!r}")
    return str(pure)


def os_user() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):
        return "unknown"


# -- locks ---------------------------------------------------------------------------

_LOCKS: dict[Path, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def repo_lock(repo_root: Path) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(repo_root, threading.RLock())


def known_lock(tree_root: Path) -> threading.RLock | None:
    """The lock of the repository this tree is in, if anything here has opened it."""
    with _LOCKS_GUARD:
        for folder in (tree_root, *tree_root.parents):
            if folder in _LOCKS:
                return _LOCKS[folder]
    return None


# -- backend -------------------------------------------------------------------------


class Backend:
    """One define tree under version control. Get one from `vcs.detect`."""

    system = ""

    def __init__(self, root: Path, repo_root: Path):
        self.root = root
        self.repo_root = repo_root
        self.lock = repo_lock(repo_root)

    def user(self) -> str:
        raise NotImplementedError

    def status(self, fetch: bool = False) -> Status:
        raise NotImplementedError

    def commit(self, paths: list[str], message: str) -> Commit | None:
        raise NotImplementedError

    def sync(
        self, pull: bool, push: bool, merge: Merge, conflicts: Conflicts
    ) -> SyncResult:
        raise NotImplementedError

    def resolve(self, choices: dict[str, Side], push: bool) -> SyncResult:
        raise NotImplementedError

    def history(self, path: str | None, limit: int = 50, skip: int = 0) -> list[Commit]:
        raise NotImplementedError

    def content(self, path: str, rev: str) -> str | None:
        raise NotImplementedError

    def parent_content(self, commit: Commit) -> str | None:
        raise NotImplementedError

    def files(self, rev: str) -> list[FileChange]:
        """The tree's yaml files that commit `rev` touched, sorted by path."""
        raise NotImplementedError

    def content_before(self, path: str, rev: str) -> str | None:
        """The file as it was just before commit `rev`: what brings back one it
        deleted."""
        raise NotImplementedError

    def base_content(self, path: str) -> str | None:
        """The file as last committed (svn: as checked out), without the network."""
        raise NotImplementedError

    def commit_pending(self, message: str | None = None) -> Commit | None:
        """Commit every uncommitted yaml file of the tree."""
        with self.lock:
            paths = self.status().pending
            if not paths:
                return None
            if message is None:
                changes = {
                    path: describe.changes(
                        self.base_content(path),
                        text_of(read_bytes(self.root / path)),
                    )
                    for path in paths
                }
                message = describe.message(changes, user=self.user())
            return self.commit(paths, message)


def check_sync_options(merge: str, conflicts: str) -> None:
    if merge not in ("ff", "merge") or conflicts not in ("ask", "mine", "theirs"):
        raise ValueError(f"unknown merge={merge!r} or conflicts={conflicts!r}")


def check_choices(choices: dict[str, str]) -> None:
    if any(side not in ("mine", "theirs") for side in choices.values()):
        raise ValueError('every choice must be "mine" or "theirs"')
