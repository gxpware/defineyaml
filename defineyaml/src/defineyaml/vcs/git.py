"""git. Commits only the paths it is given; merges are tried, checked, and undone if
anything is doubtful. Nothing here forces, resets, stashes or writes configuration."""

from __future__ import annotations

import os
import posixpath
import re
from pathlib import Path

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
    redact,
    run,
    text_of,
)
from .describe import trailers

_REV = re.compile(r"[0-9a-f]{4,64}")
_MARK = "\x01"
_FORMAT = "--format=%x01%x00%H%x00%h%x00%an%x00%aI%x00%s%x00%b%x00"


def _env() -> dict[str, str]:
    env = base_env()
    # set when the caller runs inside a git hook; they would point us elsewhere
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(name, None)
    env.update(GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true", GIT_MERGE_AUTOEDIT="no")
    # nor a password window nobody asked for: an empty GIT_ASKPASS also silences
    # core.askPass and SSH_ASKPASS; credential helpers and ssh-agent still work
    env.update(GIT_ASKPASS="", SSH_ASKPASS_REQUIRE="never", GCM_INTERACTIVE="never")
    return env


def _git(
    cwd: Path,
    *args: str,
    timeout: float = LOCAL_TIMEOUT,
    env: dict[str, str] | None = None,
) -> tuple[int, bytes, str]:
    argv = ["git", "--no-pager", "-c", "core.quotepath=off", *args]
    return run(argv, cwd, env or _env(), timeout)


def _literal(paths) -> list[str]:
    """Pathspecs that mean exactly these names, whatever "*", "[" or ":" they hold."""
    return [f":(literal){path}" for path in paths]


def _fields(data: bytes) -> list[str]:
    # surrogateescape: a file name that isn't UTF-8 must survive the way back to git
    return [f.decode("utf-8", errors="surrogateescape") for f in data.split(b"\0") if f]


def detect(root: Path) -> GitBackend | None:
    try:
        code, out, _ = _git(
            root,
            "rev-parse",
            "--is-inside-work-tree",
            "--show-toplevel",
            "--show-prefix",
        )
        if code:
            return None
        lines = out.decode("utf-8", errors="surrogateescape").split("\n")
        if lines[0] != "true":
            return None
        top, prefix = Path(lines[1]), lines[2]
        if prefix:
            spec = _literal([prefix.rstrip("/")])
            tracked = _git(top, "ls-files", "-z", "--", *spec)[1]
            if not tracked and _git(top, "check-ignore", "-q", "--", prefix)[0] == 0:
                return None
    except VcsError:
        return None
    return GitBackend(root, top, prefix)


class GitBackend(Backend):
    system = "git"

    def __init__(self, root: Path, repo_root: Path, prefix: str):
        super().__init__(root, repo_root)
        self.prefix = prefix  # "" or "sub/folder/"

    # -- plumbing ---------------------------------------------------------------

    def _run(self, *args: str, timeout: float = LOCAL_TIMEOUT, env=None):
        return _git(self.repo_root, *args, timeout=timeout, env=env)

    def _out(self, *args: str, timeout: float = LOCAL_TIMEOUT, env=None) -> bytes:
        code, out, err = self._run(*args, timeout=timeout, env=env)
        if code:
            verb = next(
                a
                for i, a in enumerate(args)
                if a != "-c" and (i == 0 or args[i - 1] != "-c")
            )
            raise VcsError(f"git {verb} failed: {error_line(err)}", err)
        return out

    def _value(self, *args: str) -> str:
        """A one-line answer, or "" if git says there is none."""
        code, out, _ = self._run(*args)
        return "" if code else out.decode("utf-8", errors="replace").strip()

    def _network_env(self) -> dict[str, str]:
        env = _env()
        own = "GIT_SSH_COMMAND" in env or "GIT_SSH" in env
        if not own and not self._value("config", "--get", "core.sshCommand"):
            env["GIT_SSH_COMMAND"] = "ssh -oBatchMode=yes"  # never ask for a password
        return env

    def _to_repo(self, path: str) -> str:
        """A tree-relative path (may start with ../) as a repository-relative one."""
        joined = posixpath.normpath(self.prefix + path)
        if joined.startswith(("/", "../")) or joined in (".", "..") or "\0" in joined:
            raise VcsError(f"not a file of this repository: {path!r}")
        return joined

    def _to_tree(self, repo_path: str) -> str:
        return posixpath.relpath(repo_path, self.prefix or ".")

    def _head(self) -> str:
        return self._value("rev-parse", "-q", "--verify", "HEAD")

    def _git_path(self, name: str) -> Path:
        return self.repo_root / self._value("rev-parse", "--git-path", name)

    def _identity(self) -> list[str]:
        """`-c` options for what the user never configured; nothing is written."""
        args = []
        if not self._value("config", "user.name"):
            args += ["-c", f"user.name={os_user()}"]
        if not self._value("config", "user.email"):
            host = os.uname().nodename if hasattr(os, "uname") else "localhost"
            args += ["-c", f"user.email={os_user()}@{host}"]
        return args

    def user(self) -> str:
        return self._value("config", "user.name") or os_user()

    def _upstream(self) -> tuple[str, str, str] | None:
        """`(branch, remote, ref on the remote)` of the current branch."""
        branch = self._value("symbolic-ref", "-q", "--short", "HEAD")
        remote = self._value("config", f"branch.{branch}.remote") if branch else ""
        ref = self._value("config", f"branch.{branch}.merge") if branch else ""
        return (branch, remote, ref) if remote and ref else None

    def _upstream_rev(self) -> str:
        return self._value("rev-parse", "-q", "--verify", "@{u}")

    def _counts(self) -> tuple[int, int]:
        """`(ahead, behind)` of the upstream, as last fetched."""
        head, up = self._head(), self._upstream_rev()
        if head and up:
            left, right = self._out(
                "rev-list", "--left-right", "--count", f"{up}...{head}"
            ).split()
            return int(right), int(left)
        only = head or up
        count = int(self._out("rev-list", "--count", only)) if only else 0
        return (count, 0) if head else (0, count)

    def _busy(self) -> str:
        for name, why in (
            ("MERGE_HEAD", "a merge is in progress"),
            ("rebase-merge", "a rebase is in progress"),
            ("rebase-apply", "a rebase is in progress"),
            ("CHERRY_PICK_HEAD", "a cherry-pick is in progress"),
            ("REVERT_HEAD", "a revert is in progress"),
        ):
            if self._git_path(name).exists():
                return why
        if self._out("ls-files", "-u", "-z"):
            return "there are unresolved conflicts"
        if not self._value("symbolic-ref", "-q", "HEAD"):
            return "no branch is checked out (detached HEAD)"
        return ""

    def _pending(self) -> list[str]:
        out = self._out(
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--no-renames",
            "--",
            *_literal([self.prefix.rstrip("/") or "."]),
        )
        paths = (
            self._to_tree(entry[3:]) for entry in _fields(out) if entry[:2] != "AD"
        )
        return sorted(p for p in paths if is_yaml(p))

    # -- reading ----------------------------------------------------------------

    def status(self, fetch: bool = False) -> Status:
        up = self._upstream()
        if fetch and up:
            try:
                self._fetch(up[1])
            except VcsError:
                pass  # behind stays "as last fetched"
        branch = self._value("symbolic-ref", "-q", "--short", "HEAD")
        remote = up[1] if up else "origin"
        ahead, behind = self._counts() if up else (0, 0)
        last = self.history(None, limit=1)
        return Status(
            system=self.system,
            branch=branch,
            user=self.user(),
            remote=redact(self._value("remote", "get-url", remote)),
            upstream=up is not None,
            ahead=ahead,
            behind=behind,
            pending=self._pending(),
            busy=self._busy(),
            last=last[0] if last else None,
        )

    def _log(self, *args: str) -> list[tuple[Commit, list[list[str]]]]:
        """Commits with their name-status entries, when `args` ask for them."""
        fields = self._out(
            "log", "--no-show-signature", "--no-decorate", "-z", _FORMAT, *args
        ).split(b"\0")
        texts = iter(f.decode("utf-8", errors="replace") for f in fields)
        found: list[tuple[Commit, list[list[str]]]] = []
        for text in texts:
            token = text.lstrip("\n")
            if token == _MARK:
                rev, short, author, date, subject, body = (
                    next(texts) for _ in range(6)
                )
                commit = Commit(rev, short, author, date, subject, body.strip(), "")
                found.append((commit, []))
            elif token:
                names = [next(texts) for _ in range(2 if token[0] in "RC" else 1)]
                found[-1][1].append([token, *names])
        return found

    def history(self, path: str | None, limit: int = 50, skip: int = 0) -> list[Commit]:
        if not self._head():
            return []
        # --follow and --skip don't mix in git, so skip here
        count = ["-n", str(max(skip, 0) + max(limit, 0))]
        if path is None:
            spec = _literal([self.prefix.rstrip("/") or "."])
            return [c for c, _ in self._log(*count, "--", *spec)][max(skip, 0) :]
        current = self._to_repo(path)
        found = []
        entries = self._log(
            *count, "--follow", "--name-status", "-M", "--", *_literal([current])
        )
        for commit, names in entries:
            found.append(_with_path(commit, self._to_tree(current)))
            for status, *paths in names:
                if status[0] in "RC" and paths[1] == current:
                    current = paths[0]
        return found[max(skip, 0) :]

    def content(self, path: str, rev: str) -> str | None:
        if not _REV.fullmatch(rev):
            raise VcsError(f"not a revision: {rev!r}")
        spec = f"{rev}:{self._to_repo(path)}"
        # --filters: as a checkout would give it (git-lfs content, not its pointer)
        code, out, err = self._run(
            "cat-file",
            "--filters",
            spec,
            timeout=NETWORK_TIMEOUT,  # git-lfs may have to download it
            env=self._network_env(),
        )
        if not code:
            return text_of(out)
        if self._run("cat-file", "-e", spec)[0]:
            return None
        raise VcsError(f"git cat-file failed: {error_line(err)}", err)

    def files(self, rev: str) -> list[FileChange]:
        if not _REV.fullmatch(rev):
            raise VcsError(f"not a revision: {rev!r}")
        parent = self._parent(rev) or self._value(
            "hash-object", "-t", "tree", "--stdin"
        )
        found = []
        for status, *paths in self._diff(parent, rev):
            old, new = (self._tree_file(p) for p in (paths[0], paths[-1]))
            if status[0] == "R" and old and new:
                found.append(FileChange(new, "renamed", old))
                continue
            if status[0] == "R" and old:
                found.append(FileChange(old, "deleted"))
            elif new:
                what = {"A": "added", "D": "deleted", "R": "added", "C": "added"}
                found.append(FileChange(new, what.get(status[0], "changed")))
        return sorted(found, key=lambda f: f.path)

    def _tree_file(self, repo_path: str) -> str:
        """Tree-relative if `repo_path` is one of this tree's yaml files, else ""."""
        if not repo_path.startswith(self.prefix):
            return ""
        name = repo_path[len(self.prefix) :]
        return name if is_yaml(name) else ""

    def _diff(self, old: str, new: str) -> list[list[str]]:
        """Name-status entries, renames found: `[status, path]` or `[status, a, b]`."""
        out = self._out(
            "diff", "--no-ext-diff", "-M", "--name-status", "-z", old, new, "--"
        )
        fields = iter(_fields(out))
        return [
            [status, *(next(fields) for _ in range(2 if status[0] in "RC" else 1))]
            for status in fields
        ]

    def content_before(self, path: str, rev: str) -> str | None:
        if not _REV.fullmatch(rev):
            raise VcsError(f"not a revision: {rev!r}")
        parent = self._parent(rev)
        return self.content(path, parent) if parent else None

    def base_content(self, path: str) -> str | None:
        head = self._head()
        return self.content(path, head) if head else None

    def parent_content(self, commit: Commit) -> str | None:
        if not _REV.fullmatch(commit.rev):
            raise VcsError(f"not a revision: {commit.rev!r}")
        parent = self._parent(commit.rev)
        if not parent or not commit.path:
            return None
        target = self._to_repo(commit.path)
        for status, *names in self._diff(parent, commit.rev):
            if names[-1] == target:
                if status[0] == "A":
                    return None
                target = names[0]
                break
        return self.content(self._to_tree(target), parent)

    def _parent(self, rev: str) -> str:
        """The first parent, or "" for the first commit of all."""
        parent = self._value("rev-parse", "-q", "--verify", f"{rev}^1")
        if not parent:
            shallow = self._git_path("shallow")
            full = self._value("rev-parse", "-q", "--verify", f"{rev}^{{commit}}")
            if shallow.is_file() and full in shallow.read_text().split():
                raise VcsError(
                    "this is the oldest commit of a shallow clone: what it changed"
                    " isn't known here (git fetch --unshallow gets the rest)"
                )
        return parent

    # -- committing -------------------------------------------------------------

    def commit(self, paths: list[str], message: str) -> Commit | None:
        with self.lock:
            busy = self._busy()
            if busy:
                raise VcsError(f"not committed: {busy}")
            specs = _literal(sorted({self._to_repo(inside(p)) for p in paths}))
            if not specs:
                return None
            head = self._head()
            base = head or self._value("hash-object", "-t", "tree", "--stdin")
            self._run("update-index", "-q", "--refresh")
            changed = _fields(
                self._out(
                    "diff", "--name-only", "-z", "--no-renames", base, "--", *specs
                )
            )
            new = _fields(
                self._out(
                    "ls-files", "--others", "--exclude-standard", "-z", "--", *specs
                )
            )
            targets = sorted({*changed, *new})
            if not targets:
                return None
            if new:
                self._out("add", "--", *_literal(new))
            try:
                # --only: whatever else is staged or modified stays exactly as it is.
                # The longer timeout is for hooks.
                self._out(
                    *self._identity(),
                    "commit",
                    "--only",
                    "--quiet",
                    "--cleanup=whitespace",
                    "-m",
                    message,
                    "--",
                    *_literal(targets),
                    timeout=NETWORK_TIMEOUT,
                )
            except BaseException:
                # leave them untracked, as they were - unless the commit was made and
                # only a slow post-commit hook ran out of time
                if new and self._head() == head:
                    self._run("rm", "--cached", "-q", "-f", "--", *_literal(new))
                raise
            commit = self._log("-n", "1", "HEAD")[0][0]
            one = self._to_tree(targets[0]) if len(targets) == 1 else ""
            return _with_path(commit, one)

    # -- sync -------------------------------------------------------------------

    def sync(
        self, pull: bool, push: bool, merge: Merge, conflicts: Conflicts
    ) -> SyncResult:
        check_sync_options(merge, conflicts)
        with self.lock:
            return self._sync(pull, push, merge, conflicts, {})

    def resolve(self, choices: dict[str, Side], push: bool) -> SyncResult:
        check_choices(choices)
        with self.lock:
            return self._sync(True, push, "merge", "ask", dict(choices))

    def _sync(
        self,
        pull: bool,
        push: bool,
        merge: Merge,
        conflicts: Conflicts,
        choices: dict[str, Side],
    ) -> SyncResult:
        pulled, changed, pushed = 0, [], 0

        def result(state, message, found=()) -> SyncResult:
            return SyncResult(
                state, redact(message), pulled, pushed, sorted(changed), list(found)
            )

        try:
            busy = self._busy()
            if busy:
                return result("error", f"not synchronised: {busy}")
            up = self._upstream()
            if up is None:
                return result("no-remote", self._no_remote())
            _, remote, ref = up
            retried = False
            pull_now = pull
            while True:
                if pull_now:
                    got = self._pull(up, merge, conflicts, choices)
                    pulled += got.pulled
                    changed = sorted({*changed, *got.changed})
                    if got.state not in ("ok", "up-to-date"):
                        return result(got.state, got.message, got.conflicts)
                ahead = self._counts()[0] if push else 0
                if not ahead:
                    break
                # the refspec is spelled out: no configuration can make this force
                code, out, err = self._run(
                    "push",
                    "--porcelain",
                    "--no-follow-tags",
                    remote,
                    f"HEAD:{ref}",
                    timeout=NETWORK_TIMEOUT,
                    env=self._network_env(),
                )
                if not code:
                    pushed = ahead
                    break
                refused = [
                    line
                    for line in out.decode("utf-8", errors="replace").splitlines()
                    if line.startswith("!")
                ]
                if any("fetch first" in x or "non-fast-forward" in x for x in refused):
                    if pull and not retried:
                        retried = pull_now = True
                        continue
                    return result(
                        "diverged",
                        f"not pushed: {remote} has commits you don't have; pull first",
                    )
                error = VcsError(f"git push failed: {error_line(err)}", err)
                if refused:
                    why = refused[0].split("\t")[-1]
                    return result("error", f"git push was refused: {why}; {error}")
                return result(network_state(error), str(error))
        except (VcsError, OSError) as exc:
            return result("error", str(exc))
        if pulled or pushed:
            done = [
                f"pulled {pulled}" if pulled else "",
                f"pushed {pushed}" if pushed else "",
            ]
            return result("ok", f"{' and '.join(filter(None, done))} commit(s)")
        return result("up-to-date", "nothing to synchronise")

    def _no_remote(self) -> str:
        branch = self._value("symbolic-ref", "-q", "--short", "HEAD") or "main"
        remotes = self._value("remote").split()
        if remotes:
            name = "origin" if "origin" in remotes else remotes[0]
            return f"no upstream branch; run: git push -u {name} {branch}"
        return f"no remote; run: git remote add origin <url> && git push -u origin {branch}"

    def _fetch(self, remote: str) -> None:
        if remote != ".":
            self._out(
                "fetch",
                "--quiet",
                remote,
                timeout=NETWORK_TIMEOUT,
                env=self._network_env(),
            )

    def _changed_since(self, old: str) -> list[str]:
        if old:
            out = self._out("diff", "--name-only", "-z", "--no-renames", old, "HEAD")
        else:
            out = self._out("ls-tree", "-r", "--name-only", "-z", "HEAD")
        return [self._to_tree(p) for p in _fields(out) if p.startswith(self.prefix)]

    def _pull(
        self,
        up: tuple[str, str, str],
        merge: Merge,
        conflicts: Conflicts,
        choices: dict[str, Side],
    ) -> SyncResult:
        remote = up[1]
        try:
            self._fetch(remote)
        except VcsError as exc:
            state = network_state(exc)
            hint = "; your commits stay local" if state == "offline" else ""
            return SyncResult(state, f"{exc}{hint}")
        theirs = self._upstream_rev()
        head = self._head()
        ahead, behind = self._counts()
        if not theirs or not behind:
            return SyncResult("up-to-date", "nothing to pull")
        # git overwrites ignored files in silence, and an undone merge would delete them
        incoming = _fields(
            self._out(
                "diff",
                "--name-only",
                "-z",
                "--no-renames",
                "--diff-filter=A",
                head or self._value("hash-object", "-t", "tree", "--stdin"),
                theirs,
            )
        )
        in_the_way = [p for p in incoming if os.path.lexists(self.repo_root / p)]
        if in_the_way and head:
            names = ", ".join(self._to_tree(p) for p in in_the_way[:5])
            return SyncResult(
                "error",
                f"not pulled: untracked files would be overwritten: {names}; move them",
            )
        if not ahead:
            code, _, err = self._run(
                "-c",
                "merge.autostash=false",
                "merge",
                "--ff-only",
                "--no-overwrite-ignore",
                "--quiet",
                theirs,
                timeout=NETWORK_TIMEOUT,
            )
            if code:
                why = (
                    "uncommitted changes would be overwritten; commit them first"
                    if "would be overwritten" in err
                    else error_line(err)
                )
                return SyncResult("error", f"not pulled: {why}")
            return SyncResult(
                "ok",
                f"pulled {behind} commit(s)",
                pulled=behind,
                changed=self._changed_since(head),
            )
        if merge == "ff":
            return SyncResult(
                "diverged",
                f"you and {remote} both have new commits ({ahead} here, {behind} there);"
                " nothing was changed. Pull with merging switched on to combine them.",
            )
        if self._out("status", "--porcelain", "-z", "--untracked-files=no"):
            return SyncResult(
                "error",
                "not merged: there are uncommitted changes; commit them first",
            )
        return self._merge(up, head, theirs, behind, conflicts, choices)

    def _unmerged(self) -> dict[str, dict[str, str]]:
        """path -> {stage: blob} of what a merge could not settle."""
        stages: dict[str, dict[str, str]] = {}
        for entry in _fields(self._out("ls-files", "-u", "-z")):
            info, path = entry.split("\t", 1)
            _, blob, stage = info.split()
            stages.setdefault(path, {})[stage] = blob
        return stages

    def _blob_text(self, repo_path: str, blob: str) -> str:
        return text_of(self._out("cat-file", "--filters", f"--path={repo_path}", blob))

    def _conflict(
        self, repo_path: str, base: str, theirs: str, reason="", stages=None
    ) -> Conflict:
        """`base`/`theirs` are revisions; "" for `reason` derives it from the sides.
        With the merge's `stages` the sides are what a choice would really take: after a
        rename the file is not under this name in every revision."""
        path = self._to_tree(repo_path)
        if stages is None:
            sides = [
                self.content(path, rev) if rev else None
                for rev in (base, self._head(), theirs)
            ]
        else:
            sides = [
                self._blob_text(repo_path, stages[n]) if n in stages else None
                for n in "123"
            ]
        by = []
        for rev in (self._head(), theirs):
            found = self._log("-n", "1", rev, "--", *_literal([repo_path]))
            by.append(_with_path(found[0][0], path) if found else None)
        if not reason:
            _, mine, other = sides
            if mine is None:
                reason = "deleted here, changed there"
            elif other is None:
                reason = "changed here, deleted there"
            else:
                reason = "added on both sides" if sides[0] is None else "both changed"
        return Conflict(path, *sides, *by, reason)

    def _take(self, repo_path: str, stage_or_rev: str, present: bool) -> None:
        spec = _literal([repo_path])
        if present:
            self._out("checkout", stage_or_rev, "--", *spec)
            self._out("add", "--", *spec)
        else:
            self._out("rm", "-f", "-q", "--ignore-unmatch", "--", *spec)

    def _abort(self) -> None:
        if not self._git_path("MERGE_HEAD").exists():
            return
        code, _, err = self._run("merge", "--abort", timeout=NETWORK_TIMEOUT)
        if code:
            raise VcsError(
                f"the merge could not be undone ({error_line(err)}); run: git merge --abort",
                err,
            )

    def _merge(
        self,
        up: tuple[str, str, str],
        head: str,
        theirs: str,
        behind: int,
        conflicts: Conflicts,
        choices: dict[str, Side],
    ) -> SyncResult:
        _, remote, ref = up
        base = self._value("merge-base", head, theirs)
        options = {"ask": [], "mine": ["-X", "ours"], "theirs": ["-X", "theirs"]}
        done = False
        try:
            code, _, err = self._run(
                *self._identity(),
                "-c",
                "merge.autostash=false",
                "-c",
                "rerere.enabled=false",
                "-c",
                "merge.conflictStyle=merge",
                "merge",
                "--no-ff",
                "--no-commit",
                *options[conflicts],
                theirs,
                timeout=NETWORK_TIMEOUT,
            )
            unmerged = self._unmerged()
            if not self._git_path("MERGE_HEAD").exists() or (code and not unmerged):
                return SyncResult("error", f"not merged: {error_line(err)}")

            sides = {}
            for path in unmerged:
                side = choices.get(self._to_tree(path))
                if side is None and conflicts != "ask":
                    side = conflicts  # what -X can't settle: delete/modify, renames
                sides[path] = side
            if None in sides.values():
                found = [
                    self._conflict(p, base, theirs, stages=unmerged[p])
                    for p in sorted(unmerged)
                ]
                return SyncResult(
                    "conflicts",
                    f"{len(found)} file(s) changed on both sides; nothing was changed",
                    conflicts=found,
                )
            for path, side in sides.items():
                stage, flag = ("2", "--ours") if side == "mine" else ("3", "--theirs")
                self._take(path, flag, stage in unmerged[path])
            for name, side in choices.items():
                path = self._to_repo(name)
                if path not in unmerged:
                    rev = head if side == "mine" else theirs
                    exists = self.content(name, rev) is not None
                    self._take(path, rev, exists)
            if self._unmerged():
                return SyncResult(
                    "error",
                    "not merged: resolve this one with git; nothing was changed",
                )

            invalid = self._invalid_merge(head, theirs)
            if invalid:
                found = [
                    self._conflict(
                        p, base, theirs, f"merged result is not valid: {why}"
                    )
                    for p, why in invalid
                ]
                return SyncResult(
                    "conflicts",
                    "merging would leave invalid files; nothing was changed",
                    conflicts=found,
                )

            branch = ref.removeprefix("refs/heads/")
            message = f"Merge changes from {remote}/{branch}\n\n{trailers(self.user())}"
            self._out(
                *self._identity(),
                "commit",
                "--quiet",
                "-m",
                message,
                timeout=NETWORK_TIMEOUT,
            )
            done = True
        finally:
            if not done:  # conflicts, a failure or an interrupt: as it was before
                self._abort()
        return SyncResult(
            "ok",
            f"merged {behind} commit(s)",
            pulled=behind,
            changed=self._changed_since(head),
        )

    def _blob(self, rev: str, path: str) -> str:
        return self._value("rev-parse", "-q", "--verify", f"{rev}:{path}")

    def _invalid_merge(self, head: str, theirs: str) -> list[tuple[str, str]]:
        """Yaml files the merge would leave unusable. A file taken verbatim from one side
        is that side's business (a fast-forward would bring it too); what is refused is
        a mixture that neither person ever saw."""
        out = self._out("diff", "--cached", "--name-only", "-z", "--no-renames", head)
        found = []
        for path in _fields(out):
            name = self._to_tree(path)
            file = self.repo_root / path
            if not path.startswith(self.prefix) or not is_yaml(name):
                continue
            if not file.is_file():
                continue
            merged = self._value("rev-parse", "-q", "--verify", f":0:{path}")
            if merged in (self._blob(head, path), self._blob(theirs, path)):
                continue
            why = invalid_reason(name, file.read_bytes())
            if why:
                found.append((path, why))
        return found


def _with_path(commit: Commit, path: str) -> Commit:
    return Commit(**{**commit.__dict__, "path": path})
