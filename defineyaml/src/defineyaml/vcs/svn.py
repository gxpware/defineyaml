"""Subversion. A commit goes to the server at once; an update has no undo, so what could
go wrong is worked out first, and files changed on both sides are merged in a scratch
checkout before the real one is touched."""

from __future__ import annotations

import posixpath
import re
import shutil
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote, unquote
from xml.etree import ElementTree

from .base import (
    LOCAL_TIMEOUT,
    NETWORK_TIMEOUT,
    Backend,
    Commit,
    Conflict,
    Conflicts,
    FileChange,
    Merge,
    Side,
    Status,
    SyncResult,
    VcsError,
    base_env,
    check_choices,
    check_sync_options,
    error_line,
    inside,
    invalid_reason,
    is_yaml,
    network_state,
    os_user,
    read_bytes,
    redact,
    run,
    text_of,
    yaml_files,
)

_REV = re.compile(r"\d+")
_CHANGED = {"added", "modified", "deleted", "replaced"}


def _svn(
    cwd: Path, *args: str, timeout: float = LOCAL_TIMEOUT
) -> tuple[int, bytes, str]:
    return run(["svn", "--non-interactive", *args], cwd, base_env(), timeout)


def _out(cwd: Path, *args: str, timeout: float = LOCAL_TIMEOUT) -> bytes:
    code, out, err = _svn(cwd, *args, timeout=timeout)
    if code:
        why = error_line(err)
        if any(sign in err for sign in ("E155011", "E160024", "E160028", "E170004")):
            why = "it was changed on the server meanwhile; pull first (out of date)"
        raise VcsError(f"svn {args[0]} failed: {why}", err)
    return out


def _peg(path: str) -> str:
    """A path as svn takes it: a trailing "@" keeps an "@" inside from being a revision."""
    return f"{path}@" if "@" in path else path


def _xml(data: bytes) -> ElementTree.Element:
    # the XML comes from the local svn client; expat does not fetch external entities
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError as exc:
        raise VcsError("svn gave an answer that can't be read") from exc


@dataclass
class _Entry:
    item: str
    props: str
    locked: bool
    tree_conflict: bool
    repos: str  # what the server did since (with -u), "" if nothing
    dead: bool  # added, never committed, and gone from disk again


@dataclass
class _Log:
    rev: int
    author: str
    date: str
    message: str
    paths: list[tuple[str, str, str, int, str]] = field(default_factory=list)
    # (action, repository path, copied from, at revision, kind)

    def commit(self, path: str = "") -> Commit:
        subject, _, body = self.message.partition("\n")
        return Commit(
            str(self.rev),
            f"r{self.rev}",
            self.author,
            self.date,
            subject,
            body.strip(),
            path,
        )


def _number(text: str | None) -> int:
    """A revision; svn writes prose instead for some nodes."""
    return int(text) if text and text.isdigit() else 0


def _local_date(text: str) -> str:
    try:
        return (
            datetime.fromisoformat(text).astimezone().replace(microsecond=0).isoformat()
        )
    except ValueError:
        return text


def _logs(data: bytes) -> list[_Log]:
    found = []
    for entry in _xml(data).iter("logentry"):
        log = _Log(
            int(entry.get("revision")),
            entry.findtext("author") or "",
            _local_date(entry.findtext("date") or ""),
            (entry.findtext("msg") or "").strip(),
        )
        for path in entry.iter("path"):
            log.paths.append(
                (
                    path.get("action", ""),
                    path.text or "",
                    path.get("copyfrom-path", ""),
                    int(path.get("copyfrom-rev") or 0),
                    path.get("kind", ""),
                )
            )
        found.append(log)
    return found


def detect(root: Path) -> SvnBackend | None:
    folders = [root, *root.parents]
    if not any((folder / ".svn").is_dir() for folder in folders):
        return None
    try:
        for at, folder in enumerate(folders):
            code, out, _ = _svn(folder, "info", "--show-item", "wc-root")
            if code:
                continue
            if at:  # the tree is not added yet: fine, unless it is ignored
                child = folders[at - 1].name
                out_status = _out(
                    folder,
                    "status",
                    "--xml",
                    "--no-ignore",
                    "--depth=empty",
                    "--",
                    _peg(child),
                )
                if any(
                    w.get("item") == "ignored"
                    for w in _xml(out_status).iter("wc-status")
                ):
                    return None
            wc_root = Path(out.decode("utf-8", errors="replace").strip())
            return SvnBackend(root, wc_root, folder)
    except VcsError:
        return None
    return None


class SvnBackend(Backend):
    system = "svn"

    def __init__(self, root: Path, repo_root: Path, anchor: Path):
        super().__init__(root, repo_root)
        self.anchor = anchor  # the deepest versioned folder at or above the tree
        self._last: tuple[int, Commit] | None = None

        def item(name: str) -> str:
            out = _out(anchor, "info", "--show-item", name)
            return out.decode("utf-8", errors="replace").strip()

        below = root.relative_to(anchor).as_posix()
        suffix = "" if below == "." else "/" + quote(below)
        self.url = item("url") + suffix
        self.repos_root = item("repos-root-url")
        self.relative_url = item("relative-url") + suffix
        # the tree's path inside the repository, as `svn log -v` writes paths
        self.repo_path = unquote(self.url.removeprefix(self.repos_root)) or "/"

    # -- plumbing ---------------------------------------------------------------

    def _out(self, *args: str, timeout: float = LOCAL_TIMEOUT) -> bytes:
        return _out(self.root, *args, timeout=timeout)

    def _url(self, path: str) -> str:
        if not path:
            return self.url
        return self.repos_root + quote(self._repo_path(path))

    def _repo_path(self, path: str) -> str:
        return posixpath.normpath(posixpath.join(self.repo_path, path))

    def _versioned(self) -> bool:
        return self.anchor == self.root

    def _entries(self, *args: str, timeout: float = LOCAL_TIMEOUT):
        """`(path -> entry, revision looked at with -u)` for the tree."""
        if not self._versioned():
            return {}, 0
        xml = _xml(self._out("status", "--xml", *args, "--", ".", timeout=timeout))
        entries = {}
        for entry in xml.iter("entry"):
            wc = entry.find("wc-status")
            repos = entry.find("repos-status")
            theirs = ""
            if repos is not None and repos.get("item") != "none":
                theirs = repos.get("item", "")
            entries[entry.get("path")] = _Entry(
                wc.get("item", ""),
                wc.get("props", "none"),
                wc.get("wc-locked") == "true",
                wc.get("tree-conflicted") == "true",
                theirs,
                wc.get("item") == "missing" and wc.get("revision") == "-1",
            )
        against = xml.find("target/against")
        return entries, int(against.get("revision")) if against is not None else 0

    def _busy(self, entries: dict[str, _Entry]) -> str:
        for entry in entries.values():
            if "conflicted" in (entry.item, entry.props) or entry.tree_conflict:
                return "there are unresolved conflicts"
            if entry.locked:
                return "the working copy is locked (run svn cleanup)"
        return ""

    def _drop_dead_adds(self, entries: dict[str, _Entry]) -> None:
        """Forget adds whose file is gone: there is nothing to delete on the server, and
        "svn commit" refuses the name."""
        for path, entry in list(entries.items()):
            if entry.dead:
                self._out("revert", "--", _peg(path))
                del entries[path]

    def _local_changes(self, entries: dict[str, _Entry]) -> list[str]:
        """Files (and only files) that differ from what was checked out."""
        if not self._versioned():
            return [p for p in yaml_files(self.root)]
        found = set()
        for path, entry in entries.items():
            file = self.root / path
            if entry.item == "unversioned" and file.is_dir():
                # svn does not look inside; yaml is all that is ours in there
                found.update(f"{path}/{name}" for name in yaml_files(file))
            elif entry.item == "ignored" or file.is_dir():
                continue
            elif (
                entry.item in _CHANGED | {"missing", "unversioned"}
                or entry.props == "modified"
            ):
                found.add(path)
        return sorted(found)

    def _pending(self, entries: dict[str, _Entry]) -> list[str]:
        return [p for p in self._local_changes(entries) if is_yaml(p)]

    def user(self) -> str:
        return os_user()

    def _revisions(self) -> dict[str, tuple[int, str]]:
        """path -> (checked-out revision, kind) of everything versioned in the tree."""
        if not self._versioned():
            return {}
        xml = _xml(self._out("info", "--xml", "-R", "--", "."))
        return {
            e.get("path"): (_number(e.get("revision")), e.get("kind", ""))
            for e in xml.iter("entry")
        }

    # -- reading ----------------------------------------------------------------

    def status(self, fetch: bool = False) -> Status:
        entries, _ = self._entries()
        behind = None
        if fetch:
            try:
                behind = len(self._incoming()[2])
            except VcsError:
                behind = None
        return Status(
            system=self.system,
            branch=self.relative_url,
            user=self.user(),
            remote=redact(self.url),
            upstream=True,
            ahead=0,
            behind=behind,
            pending=self._pending(entries),
            busy=self._busy(entries),
            last=self._last_commit(),
        )

    def _last_commit(self) -> Commit | None:
        """The newest change checked out. The message needs the server: asked once per
        revision, and done without when it can't be reached."""
        if not self._versioned():
            return None
        newest = None
        xml = _xml(self._out("info", "--xml", "-R", "--", "."))
        for commit in xml.iter("commit"):
            rev = int(commit.get("revision"))
            if rev and (newest is None or rev > newest[0]):
                newest = (
                    rev,
                    commit.findtext("author") or "",
                    commit.findtext("date") or "",
                )
        if newest is None:
            return None
        rev, author, date = newest
        if self._last is None or self._last[0] != rev:
            try:
                logs = _logs(
                    self._out(
                        "log",
                        "--xml",
                        "-r",
                        str(rev),
                        f"{self.repos_root}@{rev}",
                        timeout=NETWORK_TIMEOUT,
                    )
                )
                self._last = (rev, logs[0].commit())
            except (VcsError, IndexError):
                return Commit(
                    str(rev), f"r{rev}", author, _local_date(date), "", "", ""
                )
        return self._last[1]

    def _file_log(self, path: str, limit: int, rev: int | str = "HEAD") -> list[_Log]:
        out = self._out(
            "log",
            "--xml",
            "-v",
            "-l",
            str(limit),
            "-r",
            f"{rev}:1",
            f"{self._url(path)}@{rev}",
            timeout=NETWORK_TIMEOUT,
        )
        return _logs(out)

    def history(self, path: str | None, limit: int = 50, skip: int = 0) -> list[Commit]:
        count = max(skip, 0) + max(limit, 0)
        if not count or not self._versioned():
            return []
        if path is None:
            return [log.commit() for log in self._file_log("", count)][max(skip, 0) :]
        repo_path = self._repo_path(path)
        try:
            logs = self._file_log(path, count)
        except VcsError as exc:
            if network_state(exc) == "offline":
                raise
            # deleted or renamed on the server since: the history up to what is here
            entry = self._revisions().get(path)
            if entry is None:
                return []
            logs = self._file_log(path, count, entry[0])
        found = []
        for log in logs:
            found.append(log.commit(posixpath.relpath(repo_path, self.repo_path)))
            for _, changed, source, _, _ in log.paths:
                if source and (
                    repo_path == changed or repo_path.startswith(changed + "/")
                ):
                    repo_path = source + repo_path[len(changed) :]
                    break
        return found[max(skip, 0) :]

    def _cat(self, *args: str, timeout: float = NETWORK_TIMEOUT) -> bytes | None:
        code, out, _ = _svn(self.root, "cat", *args, timeout=timeout)
        return None if code else out

    def content(self, path: str, rev: str) -> str | None:
        if not _REV.fullmatch(rev):
            raise VcsError(f"not a revision: {rev!r}")
        return text_of(self._cat(f"{self._url(path)}@{rev}"))

    def files(self, rev: str) -> list[FileChange]:
        if not _REV.fullmatch(rev):
            raise VcsError(f"not a revision: {rev!r}")
        number = int(rev)
        out = self._out(
            "log",
            "--xml",
            "-v",
            "-r",
            rev,
            f"{self.repos_root}@{rev}",
            timeout=NETWORK_TIMEOUT,
        )
        added: dict[str, str] = {}  # repository path -> copied from, or ""
        deleted, changed = set(), set()
        for log in _logs(out):
            # folders first: what the log says about a file in one is more exact
            for action, path, source, _, kind in sorted(
                log.paths, key=lambda p: p[4] != "dir"
            ):
                if kind == "dir":
                    if action in "DR":
                        deleted.update(self._files_in(path, number - 1))
                    if action in "AR":
                        for name in self._files_in(path, number):
                            added[name] = source and source + name[len(path) :]
                elif action == "D":
                    added.pop(path, None)
                    deleted.add(path)
                elif action == "A" or path in added:
                    added[path] = source or added.get(path, "")
                else:
                    changed.add(path)
        found = []
        for path, source in added.items():
            name, old = self._tree_file(path), self._tree_file(source)
            if source in deleted:
                deleted.discard(source)
                if name and old:
                    found.append(FileChange(name, "renamed", old))
                    continue
                if old:
                    found.append(FileChange(old, "deleted"))
            if name:
                found.append(FileChange(name, "added"))
        for paths, what in ((changed, "changed"), (deleted, "deleted")):
            found.extend(
                FileChange(name, what) for p in paths if (name := self._tree_file(p))
            )
        return sorted(found, key=lambda f: f.path)

    def _tree_file(self, repo_path: str) -> str:
        """Tree-relative if `repo_path` is one of this tree's yaml files, else ""."""
        below = self.repo_path.rstrip("/") + "/"
        if not repo_path.startswith(below):
            return ""
        name = repo_path[len(below) :]
        return name if is_yaml(name) else ""

    def _files_in(self, folder: str, rev: int) -> list[str]:
        """Repository paths of the files below a folder at `rev`."""
        url = f"{self.repos_root}{quote(folder)}@{rev}"
        out = self._out("list", "-R", url, timeout=NETWORK_TIMEOUT)
        return [
            f"{folder}/{name}"
            for name in out.decode("utf-8", errors="replace").splitlines()
            if not name.endswith("/")
        ]

    def content_before(self, path: str, rev: str) -> str | None:
        if not _REV.fullmatch(rev):
            raise VcsError(f"not a revision: {rev!r}")
        return self.content(path, str(int(rev) - 1))

    def base_content(self, path: str) -> str | None:
        if not self._versioned():
            return None
        return text_of(self._cat("-r", "BASE", "--", _peg(path)))

    def parent_content(self, commit: Commit) -> str | None:
        if not _REV.fullmatch(commit.rev):
            raise VcsError(f"not a revision: {commit.rev!r}")
        if not commit.path:
            return None
        rev = int(commit.rev)
        repo_path = self._repo_path(commit.path)
        out = self._out(
            "log",
            "--xml",
            "-v",
            "-r",
            commit.rev,
            f"{self._url(commit.path)}@{rev}",
            timeout=NETWORK_TIMEOUT,
        )
        for log in _logs(out):
            for action, changed, source, source_rev, _ in log.paths:
                if source and (
                    repo_path == changed or repo_path.startswith(changed + "/")
                ):
                    old = quote(source + repo_path[len(changed) :])
                    return text_of(self._cat(f"{self.repos_root}{old}@{source_rev}"))
                if changed == repo_path and action == "A":
                    return None
        return self.content(commit.path, str(rev - 1))

    # -- committing -------------------------------------------------------------

    def commit(self, paths: list[str], message: str) -> Commit | None:
        with self.lock:
            wanted = sorted({inside(p) for p in paths})
            entries, _ = self._entries("--no-ignore")
            busy = self._busy(entries)
            if busy:
                raise VcsError(f"not committed: {busy}")
            self._drop_dead_adds(entries)
            add, delete, targets, folders = [], [], set(), []
            for path in wanted:
                parts = path.split("/")
                above = ["/".join(parts[:n]) for n in range(1, len(parts))]
                states = [entries[a].item for a in above if a in entries]
                if "ignored" in states:
                    continue
                entry = entries.get(path)
                item = entry.item if entry else ""
                if not self._versioned() or "unversioned" in states:
                    item = "unversioned"
                if item == "unversioned":
                    if not (self.root / path).is_file():
                        continue
                    add.append(path)
                elif item == "missing":
                    delete.append(path)
                elif item in _CHANGED or (entry and entry.props == "modified"):
                    targets.add(path)
                else:
                    continue
                # folders not on the server yet have to go along
                for folder in above:
                    state = entries[folder].item if folder in entries else ""
                    if state == "added":
                        targets.add(folder)
                    elif (
                        item == "unversioned"
                        and folder not in folders
                        and (
                            not self._versioned()
                            or state == "unversioned"
                            or self._new_folder(folder, entries)
                        )
                    ):
                        folders.append(folder)
            if not (add or delete or targets):
                return None
            return self._commit(message, add, delete, targets, folders)

    def _new_folder(self, folder: str, entries: dict[str, _Entry]) -> bool:
        """Whether `folder` is below an unversioned one (svn doesn't list it itself)."""
        parts = folder.split("/")
        return any(
            entries.get("/".join(parts[:n])) is not None
            and entries["/".join(parts[:n])].item == "unversioned"
            for n in range(1, len(parts))
        )

    def _moves(self, add: list[str], delete: list[str]) -> list[tuple[str, str]]:
        """(gone, new) pairs that are one file renamed, so that svn keeps its history."""
        new = {path: (self.root / path).read_bytes() for path in add}
        pairs = []
        for old in delete:
            before = self._cat("-r", "BASE", "--", _peg(old))
            if before is None:
                continue
            best, score = None, 0.5
            for path, data in new.items():
                if Path(path).suffix != Path(old).suffix:
                    continue
                ratio = (
                    1.0
                    if data == before
                    else SequenceMatcher(
                        None, before.splitlines(), data.splitlines(), autojunk=False
                    ).ratio()
                )
                if ratio > score:
                    best, score = path, ratio
            if best:
                pairs.append((old, best))
                del new[best]
        return pairs

    def _add_tree(self) -> None:
        """Put the tree's own folder under version control, on the first commit."""
        self._out("add", "--depth=empty", "--parents", "--", _peg(str(self.root)))

    def _commit(self, message, add, delete, targets, folders) -> Commit | None:
        moves = self._moves(add, delete) if self._versioned() else []
        undo: list = []  # callables, run backwards if the commit doesn't happen
        fresh_tree: list[str] = []
        try:
            if not self._versioned():
                top = self.root
                while top.parent != self.anchor:
                    fresh_tree.append(str(top))
                    top = top.parent
                fresh_tree.append(str(top))
                undo.append(lambda t=str(top): self._try("revert", "-R", "--", _peg(t)))
                self._add_tree()
                self.anchor = self.root
            for folder in folders:
                self._out("add", "--depth=empty", "--", _peg(folder))
                undo.append(
                    lambda f=folder: self._try("revert", "--depth=empty", "--", _peg(f))
                )
                targets.add(folder)
            for old, new in moves:
                self._move(old, new, undo)
                targets.update((old, new))
            moved = {p for pair in moves for p in pair}
            for path in add:
                if path not in moved:
                    self._out("add", "--", _peg(path))
                    undo.append(lambda p=path: self._try("revert", "--", _peg(p)))
                    targets.add(path)
            for path in delete:
                if path not in moved:
                    undo.append(lambda p=path: self._undelete(p))
                    self._out("delete", "--force", "--", _peg(path))
                    targets.add(path)
            out = self._out(
                "commit",
                "--depth=empty",
                "--encoding",
                "utf-8",
                "-m",
                message,
                "--",
                *(_peg(t) for t in [*sorted(targets), *fresh_tree]),
                timeout=NETWORK_TIMEOUT,
            )
        except BaseException:
            for step in reversed(undo):
                with suppress(VcsError, OSError):  # undo as much as can be undone
                    step()
            if fresh_tree:
                self.anchor = Path(fresh_tree[-1]).parent
            raise
        done = re.search(rb"Committed revision (\d+)\.", out)
        if not done:
            return None
        rev = int(done[1])
        files = [t for t in targets if not (self.root / t).is_dir()]
        one = files[0] if len(files) == 1 else ""
        try:
            logs = _logs(
                self._out(
                    "log",
                    "--xml",
                    "-r",
                    str(rev),
                    f"{self.repos_root}@{rev}",
                    timeout=NETWORK_TIMEOUT,
                )
            )
            return logs[0].commit(one)
        except (VcsError, IndexError):  # committed; only the details are unknown
            now = datetime.now().astimezone().replace(microsecond=0).isoformat()
            return _Log(rev, self.user(), now, message).commit(one)

    def _try(self, *args: str) -> None:
        _svn(self.root, *args)

    def _undelete(self, path: str) -> None:
        """Back to "missing": the file was not on disk before and is not afterwards."""
        folder = (self.root / path).parent
        made = not folder.is_dir()
        folder.mkdir(parents=True, exist_ok=True)
        self._try("revert", "--", _peg(path))
        (self.root / path).unlink(missing_ok=True)
        if made and not any(folder.iterdir()):
            folder.rmdir()

    def _move(self, old: str, new: str, undo: list) -> None:
        source, target = self.root / old, self.root / new
        data = target.read_bytes()

        def back() -> None:
            self._try("revert", "--", _peg(new), _peg(old))
            source.unlink(missing_ok=True)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        undo.append(back)
        source.parent.mkdir(parents=True, exist_ok=True)
        self._out("revert", "--", _peg(old))  # svn moves only what is there
        target.unlink()
        # svn reads no "@" revision in a destination: it would end up in the name
        self._out("move", "--", _peg(old), new)
        target.write_bytes(data)

    # -- sync -------------------------------------------------------------------

    def _incoming(self):
        """`(revision, incoming files, incoming revisions, deleted or new folders)` -
        what an update would bring, by looking only."""
        if not self._versioned():
            return 0, set(), [], set()
        entries, against = self._entries("-u", timeout=NETWORK_TIMEOUT)
        have = self._revisions()
        stale = {
            path
            for path, entry in entries.items()
            if entry.repos
            # a folder is "out of date" after any commit of ours; its files are not
            and (have.get(path, (0, ""))[1] != "dir" or entry.repos == "deleted")
            and path != "."
        }
        if not stale:
            return against, set(), [], set()
        oldest = min((rev for rev, _ in have.values() if rev > 0), default=0)
        logs = _logs(
            self._out(
                "log",
                "--xml",
                "-v",
                "-r",
                f"{against}:{oldest + 1}",
                f"{self.url}@{against}",
                timeout=NETWORK_TIMEOUT,
            )
        )
        files, revisions, folders = set(), [], set()
        for log in logs:
            new = False
            for action, repo_path, _, _, kind in log.paths:
                path = posixpath.relpath(repo_path, self.repo_path)
                if path.startswith(".."):
                    continue
                parts = path.split("/")
                above = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
                root = next((a for a in above if a in stale), None)
                if root is None or log.rev <= have.get(root, (0, ""))[0]:
                    continue
                new = True
                if kind != "dir":
                    files.add(path)
                    continue
                if action in "DRA":
                    folders.add(path)
                if action in "DR":
                    files.update(
                        p
                        for p, (_, k) in have.items()
                        if k == "file" and p.startswith(path + "/")
                    )
                    files.update(f"{path}/{n}" for n in yaml_files(self.root / path))
            if new:
                revisions.append(log.rev)
        return against, files, revisions, folders

    def sync(
        self, pull: bool, push: bool, merge: Merge, conflicts: Conflicts
    ) -> SyncResult:
        check_sync_options(merge, conflicts)
        with self.lock:
            if not pull:
                return SyncResult("up-to-date", "svn commits go to the server at once")
            return self._update(merge, conflicts, {})

    def resolve(self, choices: dict[str, Side], push: bool) -> SyncResult:
        check_choices(choices)
        with self.lock:
            return self._update("merge", "ask", dict(choices))

    def _trial(
        self, path: str, rev: int, against: int, mine: bytes, conflicts: Conflicts
    ) -> bytes | None:
        """What updating `path` with these local contents would give, tried in a
        throwaway checkout; None for a conflict."""
        parent, name = posixpath.split(path)
        accept = "postpone" if conflicts == "ask" else f"{conflicts}-conflict"
        with tempfile.TemporaryDirectory(prefix="defineyaml-svn-") as folder:
            tmp = Path(folder)
            url = self._url(parent)
            _out(
                tmp,
                "checkout",
                "-q",
                "--depth=empty",
                f"{url}@{rev}",
                "wc",
                timeout=NETWORK_TIMEOUT,
            )
            wc = tmp / "wc"
            _out(
                wc,
                "update",
                "-q",
                "-r",
                str(rev),
                "--",
                _peg(name),
                timeout=NETWORK_TIMEOUT,
            )
            (wc / name).write_bytes(mine)
            # no -q here: with it svn 1.14 leaves --accept undone
            _out(
                wc,
                "update",
                "-r",
                str(against),
                "--accept",
                accept,
                "--",
                _peg(name),
                timeout=NETWORK_TIMEOUT,
            )
            status = _xml(_out(wc, "status", "--xml"))
            if any(
                w.get("item") == "conflicted" or w.get("tree-conflicted") == "true"
                for w in status.iter("wc-status")
            ):
                return None
            return read_bytes(wc / name)

    def _conflict(self, path, base, mine, theirs, rev, against, reason) -> Conflict:
        by = []
        for at in (rev, against):
            by.append(self._touched(path, at))
        return Conflict(
            path, text_of(base), text_of(mine), text_of(theirs), *by, reason
        )

    def _touched(self, path: str, rev: int) -> Commit | None:
        """The last commit at or before `rev` that touched the file."""
        if not rev:
            return None
        try:
            return self._file_log(path, 1, rev)[0].commit(path)
        except (VcsError, IndexError):
            pass  # deleted by then: look for the deletion in the tree's log
        repo_path = self._repo_path(path)
        try:
            logs = self._file_log("", 100, rev)
        except VcsError:
            return None
        return next(
            (x.commit(path) for x in logs if any(p[1] == repo_path for p in x.paths)),
            None,
        )

    def _update(
        self, merge: Merge, conflicts: Conflicts, choices: dict[str, Side]
    ) -> SyncResult:
        try:
            entries, _ = self._entries()
            busy = self._busy(entries)
            if busy:
                return SyncResult("error", f"not updated: {busy}")
            self._drop_dead_adds(entries)
            try:
                against, incoming, revisions, folders = self._incoming()
            except VcsError as exc:
                return SyncResult(network_state(exc), str(exc))
            if not revisions:
                return SyncResult("up-to-date", "nothing to pull")
            local = set(self._local_changes(entries))
            both = sorted(incoming & local)
            adopt = []  # here only as unversioned yaml, e.g. after a refused commit
            for folder in sorted(folders):
                entry = entries.get(folder)
                if entry and entry.item == "unversioned" and self._only_yaml(folder):
                    adopt.append(folder)
                elif entry and entry.item in ("unversioned", "added", "replaced"):
                    return SyncResult(
                        "error",
                        f"not updated: {folder} exists here and on the server; move it",
                    )
            for name in choices:
                inside(name)
                if name not in both and name in incoming:
                    both.append(name)
            if both and merge == "ff" and not choices:
                return SyncResult(
                    "diverged",
                    "changed here and on the server: "
                    f"{', '.join(both[:5])}; nothing was changed."
                    " Pull with merging switched on to combine them.",
                )
            have = self._revisions()
            # ignored files are not "changes", but an update must not run into them
            blocked = sorted(
                p for p in incoming - local - set(have) if (self.root / p).exists()
            )
            if blocked:
                return SyncResult(
                    "error",
                    "not updated: files svn doesn't track are in the way: "
                    f"{', '.join(blocked[:5])}; move them",
                )
            for path in both:
                if path in entries and entries[path].props == "modified":
                    return SyncResult(
                        "error",
                        f"not updated: {path} has property changes here and changes"
                        " on the server; commit or revert the properties first",
                    )
            mine_now: dict[str, bytes | None] = {}
            wanted: dict[str, bytes | None] = {}
            found: list[Conflict] = []
            unresolved = False
            for path in both:
                parts = path.split("/")
                for n in range(1, len(parts)):
                    above = entries.get("/".join(parts[:n]))
                    if above and above.item in _CHANGED:
                        return SyncResult(
                            "error",
                            f"not updated: a folder of {path} was added or deleted here;"
                            " commit that first",
                        )
                rev = have.get(path, (0, ""))[0]
                base = self._cat("-r", "BASE", "--", _peg(path)) if rev else None
                mine = read_bytes(self.root / path)
                theirs = self._cat(f"{self._url(path)}@{against}")
                mine_now[path] = mine
                why, merged = "", None
                if mine == theirs:
                    merged = theirs
                elif mine is None:
                    why = "deleted here, changed there"
                elif theirs is None:
                    why = "changed here, deleted there"
                elif base is None:
                    why = "added on both sides"
                elif base == theirs:
                    merged = mine
                else:
                    merged = self._trial(path, rev, against, mine, conflicts)
                    if merged is None:
                        why = "both changed"
                if path in choices:
                    wanted[path] = mine if choices[path] == "mine" else theirs
                    if why:
                        found.append(
                            self._conflict(path, base, mine, theirs, rev, against, why)
                        )
                    continue
                if why:
                    merged = {"mine": mine, "theirs": theirs}.get(conflicts)
                    unresolved |= conflicts == "ask"
                elif merged not in (mine, theirs) and is_yaml(path):
                    problem = invalid_reason(path, merged)
                    if problem:
                        why = f"merged result is not valid: {problem}"
                        unresolved = True
                wanted[path] = merged
                if why:
                    found.append(
                        self._conflict(path, base, mine, theirs, rev, against, why)
                    )
            if unresolved:
                return SyncResult(
                    "conflicts",
                    f"{len(found)} file(s) can't be combined; nothing was changed",
                    conflicts=found,
                )
            for folder in adopt:  # what the server doesn't send is put back as it is
                for name in yaml_files(self.root / folder):
                    path = f"{folder}/{name}"
                    if path not in wanted:
                        wanted[path] = mine_now[path] = read_bytes(self.root / path)
            return self._apply(
                entries, against, len(revisions), wanted, mine_now, adopt
            )
        except (VcsError, OSError) as exc:
            return SyncResult("error", redact(str(exc)))

    def _only_yaml(self, folder: str) -> bool:
        """Nothing in it but folders and tree files, so it can be set aside whole."""
        return all(
            not p.is_symlink()
            and (p.is_dir() or is_yaml(p.relative_to(self.root).as_posix()))
            for p in [self.root / folder, *(self.root / folder).rglob("*")]
        )

    def _write(self, path: str, data: bytes | None) -> None:
        """Make the working copy say `data` for this file, telling svn about it."""
        file = self.root / path
        entry, _ = self._entries()
        versioned = path in self._revisions()
        if data is None:
            if versioned:
                self._out("delete", "--force", "--", _peg(path))
            else:
                file.unlink(missing_ok=True)
            return
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        state = entry.get(path)
        unknown = not versioned and not (state and state.item == "added")
        if unknown:
            self._out("add", "--parents", "--", _peg(path))

    def _restore(
        self,
        had: dict[str, tuple[int, str]],
        wanted: dict[str, bytes | None],
        mine: dict[str, bytes | None],
    ) -> None:
        """After a failed update. A file svn did update gets the decided content: mine
        alone on the new revision would undo their change at the next commit."""
        try:
            have = self._revisions()
        except VcsError:
            have = had
        for path, data in mine.items():
            if have.get(path, (0, ""))[0] != had.get(path, (0, ""))[0]:
                data = wanted[path]
            if data is not None:
                (self.root / path).parent.mkdir(parents=True, exist_ok=True)
                (self.root / path).write_bytes(data)

    def _apply(
        self,
        entries: dict[str, _Entry],
        against: int,
        count: int,
        wanted: dict[str, bytes | None],
        mine: dict[str, bytes | None],
        adopt: list[str],
    ) -> SyncResult:
        """Update to the revision looked at. Files changed on both sides are set aside
        first and written back as decided, so svn never has anything to conflict over."""
        before = {p: read_bytes(self.root / p) for p in yaml_files(self.root)}
        backup = None
        if wanted:
            backup = Path(tempfile.mkdtemp(prefix="defineyaml-svn-backup-"))
            for path, data in mine.items():
                if data is not None:
                    (backup / path).parent.mkdir(parents=True, exist_ok=True)
                    (backup / path).write_bytes(data)
        had = self._revisions()
        try:
            for path in wanted:
                entry = entries.get(path)
                if entry is None:  # not changed here: nothing to set aside
                    continue
                if entry.item in _CHANGED | {"missing"}:
                    (self.root / path).parent.mkdir(parents=True, exist_ok=True)
                    self._out("revert", "--", _peg(path))
                    if entry.item == "added":
                        (self.root / path).unlink(missing_ok=True)
                elif entry.item == "unversioned":
                    (self.root / path).unlink(missing_ok=True)
            for folder in adopt:  # in the update's way; its files are all in `mine`
                shutil.rmtree(self.root / folder, ignore_errors=True)
            self._out(
                "update",
                "-r",
                str(against),
                "--accept",
                "postpone",
                "--",
                ".",
                timeout=NETWORK_TIMEOUT,
            )
            for path, data in wanted.items():
                file = self.root / path
                ours = path.startswith(tuple(f"{f}/" for f in adopt))
                if ours and data is not None and not file.exists():
                    # not one the server sent: it stays as it was, unversioned
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_bytes(data)
                if data != read_bytes(self.root / path):
                    self._write(path, data)
        except BaseException as exc:
            self._restore(had, wanted, mine)
            if isinstance(exc, VcsError) and backup:
                raise VcsError(
                    f"update failed: {exc}. Copies of your changed files: {backup}"
                ) from exc
            raise
        if backup:
            shutil.rmtree(backup, ignore_errors=True)
        after = {p: read_bytes(self.root / p) for p in yaml_files(self.root)}
        changed = sorted(p for p in {*before, *after} if before.get(p) != after.get(p))
        left = self._busy(self._entries()[0])
        if left:
            return SyncResult(
                "conflicts",
                f"updated, but {left}: see svn status",
                pulled=count,
                changed=changed,
            )
        return SyncResult(
            "ok", f"updated: {count} revision(s)", pulled=count, changed=changed
        )
