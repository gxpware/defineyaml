"""Version control for the editors: the user's settings per tree, automatic commits and
synchronisation, history and restore. No web or Qt imports; the engine is defineyaml.vcs.

Uses the git or svn found on the machine. Without one, or outside a working copy,
`info()["available"]` is False and everything else is a cheap no-op.
"""

from __future__ import annotations

import shutil
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import Any

from defineyaml import tree, vcs
from defineyaml.vcs.base import invalid_reason

from . import state

# Per user and tree, in the user's config folder: pushing with someone's credentials is
# their decision, not something a tree can switch on for whoever opens it.
DEFAULTS: dict[str, Any] = {
    "auto_commit": False,
    "auto_pull": False,
    "auto_push": False,
    "merge": "ff",  # "ff" | "merge"
    "conflicts": "ask",  # "ask" | "mine" | "theirs"
}
_CHOICES = {"merge": ("ff", "merge"), "conflicts": ("ask", "mine", "theirs")}


def object_of(path: str) -> dict[str, str]:
    """`{"path", "kind", "key"}` of a tree file; kind and key "" if it is no object."""
    pure = PurePosixPath(path)
    for kind, spec in tree.KIND_SPECS.items():
        if spec.singleton and path == spec.filename:
            return {"path": path, "kind": kind, "key": kind}
        if not spec.singleton and pure.suffix == ".yaml":
            prefix = f"{spec.subdir}/"
            if path.startswith(prefix):
                return {"path": path, "kind": kind, "key": path[len(prefix) : -5]}
    return {"path": path, "kind": "", "key": ""}


def _clean(raw: Any) -> dict[str, Any]:
    """The known settings in `raw`, with the default for anything missing or odd."""
    out = dict(DEFAULTS)
    for name, value in (raw if isinstance(raw, dict) else {}).items():
        allowed = _CHOICES.get(name, (True, False))
        if name in DEFAULTS and value in allowed:
            out[name] = value
    return out


def get_settings(root: Path) -> dict[str, Any]:
    return _clean(state.get_state(root).get("versioning"))


def save_settings(root: Path, updates: dict[str, Any]) -> dict[str, Any]:
    """Raises ValueError for an unknown name or value."""
    for name, value in updates.items():
        if name not in DEFAULTS:
            raise ValueError(f"unknown setting {name!r}")
        allowed = _CHOICES.get(name)
        if value not in allowed if allowed else not isinstance(value, bool):
            raise ValueError(f"{name}: {value!r} is not allowed")
    settings = {**get_settings(root), **updates}
    state.update_state(root, {"versioning": settings})
    return settings


class Versioning:
    """One open tree. Create on open, `close()` on leaving it."""

    def __init__(self, root: Path, idle: float = 60.0):
        self.root = Path(root).resolve()
        self.settings = get_settings(self.root)
        self.backend = vcs.detect(self.root)
        self.recorder = vcs.Recorder(
            self.root, lambda: self.settings["auto_commit"], idle=idle
        )

    def close(self) -> vcs.RecordResult:
        return self.recorder.close()

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        if updates.get("auto_commit") is False:
            self.recorder.flush()  # what was saved while it was on
        self.settings = save_settings(self.root, updates)
        return self.settings

    def info(self, fetch: bool = False) -> dict[str, Any]:
        """{"available", "reason", "settings", "status"}; reason says why not."""
        if self.backend is None:
            self.backend = vcs.detect(self.root)  # `git init` may have come later
        out = {"available": False, "reason": "", "settings": self.settings}
        out["status"] = None
        if self.backend is None:
            out["reason"] = _why_not(self.root)
            return out
        try:
            out["status"] = asdict(self.backend.status(fetch))
            out["available"] = True
        except (vcs.VcsError, OSError) as exc:
            out["reason"] = str(exc)
        return out

    def _need(self) -> vcs.Backend:
        if self.backend is None:
            raise vcs.VcsError(_why_not(self.root))
        return self.backend

    # -- committing and synchronising ----------------------------------------------
    def recording(self, action: str | None = None, *, defer: bool = False):
        """Context manager around anything that writes the tree; see vcs.Recorder."""
        return self.recorder.recording(action, defer)

    def commit_pending(self, message: str | None = None) -> vcs.Commit | None:
        """The "Commit now" button: every uncommitted yaml file of the tree."""
        self.recorder.flush()
        return self._need().commit_pending(message or None)

    def sync(self, *, automatic: bool = False) -> vcs.SyncResult | None:
        """Pull and push; `automatic` does only what the settings switch on (None if
        that is nothing). Slow: never call it on a UI thread."""
        pull = push = True
        if automatic:
            pull, push = self.settings["auto_pull"], self.settings["auto_push"]
            if self.backend is None or not (pull or push):
                return None
        backend = self._need()
        self.recorder.flush()  # waiting autosaves would block a merge
        return backend.sync(
            pull, push, self.settings["merge"], self.settings["conflicts"]
        )

    def resolve(self, choices: dict[str, str]) -> vcs.SyncResult:
        backend = self._need()
        self.recorder.flush()
        push = self.settings["auto_push"]
        return backend.resolve(choices, push)

    # -- history ---------------------------------------------------------------------
    def history(
        self,
        kind: str | None = None,
        key: str | None = None,
        *,
        limit: int = 50,
        skip: int = 0,
    ) -> list[vcs.Commit]:
        """Newest first: one object's (across renames), or the whole tree's."""
        path = self.object_path(kind, key) if kind and key else None
        return self._need().history(path, limit, skip)

    def object_path(self, kind: str, key: str) -> str:
        path = tree.object_path(self.root, kind, key)
        return path.resolve().relative_to(self.root).as_posix()

    def _commit_at(self, path: str, rev: str) -> vcs.Commit:
        return vcs.Commit(rev, "", "", "", "", "", path)

    def changes(self, path: str, rev: str) -> list[vcs.Change]:
        """What commit `rev` did to the file it knew as `path` (Commit.path)."""
        backend = self._need()
        old = backend.parent_content(self._commit_at(path, rev))
        return vcs.describe.changes(old, backend.content(path, rev))

    def uncommitted(self, kind: str, key: str) -> list[vcs.Change]:
        """Saved but not committed changes of one object."""
        path = self.object_path(kind, key)
        file = self.root / path
        new = file.read_text(encoding="utf-8") if file.exists() else None
        return vcs.describe.changes(self._need().base_content(path), new)

    def files(self, rev: str) -> list[dict[str, Any]]:
        """What commit `rev` touched: path, what, old_path, the object's kind and key,
        and whether its file is in the tree now."""
        return [
            {
                **asdict(change),
                **object_of(change.path),
                "exists": (self.root / change.path).is_file(),
            }
            for change in self._need().files(rev)
        ]

    def text(self, path: str, rev: str) -> str | None:
        return self._need().content(path, rev)

    def restore(self, kind: str, key: str, path: str, rev: str) -> vcs.RecordResult:
        """Put the version `rev` had at `path` back as today's object, byte for byte so
        its comments return too. Also undeletes. ValueError if it can't be used now."""
        text = self.text(path, rev)
        if text is None:
            raise ValueError(f"{path} doesn't exist in {rev}")
        return self._put(kind, key, text, f"Restore {kind}/{key} to {rev[:10]}")

    def restore_deleted(self, path: str, rev: str) -> vcs.RecordResult:
        """Bring back the file that commit `rev` deleted (`path` as `files(rev)` gives
        it), as it was just before. ValueError if something is there again."""
        found = object_of(path)
        kind, key = found["kind"], found["key"]
        if not kind:
            raise ValueError(f"{path} is not an object of the tree")
        if (self.root / self.object_path(kind, key)).exists():
            raise ValueError(f"{kind}/{key} exists again; restore it from its history")
        text = self._need().content_before(path, rev)
        if text is None:
            raise ValueError(f"{path} didn't exist before {rev}")
        return self._put(kind, key, text, f"Restore deleted {kind}/{key}")

    def _put(self, kind: str, key: str, text: str, action: str) -> vcs.RecordResult:
        target = self.object_path(kind, key)
        data = text.encode("utf-8")
        why = invalid_reason(target, data)
        if why:
            raise ValueError(f"that version is not valid today: {why}")
        with self.recording(action) as record:
            file = self.root / target
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        return record.result


def _why_not(root: Path) -> str:
    for folder in (root, *root.parents):
        for marker, tool in ((".git", "git"), (".svn", "svn")):
            if (folder / marker).exists() and shutil.which(tool) is None:
                return f"{tool} is not installed"
    return "this tree is not under git or svn"
