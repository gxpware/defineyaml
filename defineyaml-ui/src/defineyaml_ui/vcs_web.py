"""Version control in the web editor: every route that writes the tree is recorded, and
the /api/vcs/ routes over `versioning.Versioning`. What the user sees: UI.md, "Version
control"; why: CLAUDE.md, "Version control".

A recorded route runs inside `Versioning.recording`; what the commit came to travels in
the `X-Vcs` response header, so no response body changes.
"""

from __future__ import annotations

import functools
import inspect
import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute

from defineyaml import tree, vcs
from defineyaml.vcs.base import inside, is_yaml

from .versioning import DEFAULTS, Versioning

OUTCOME_HEADER = "X-Vcs"
GENERATION_HEADER = "X-Vcs-Generation"
_READ_METHODS = {"GET", "HEAD", "OPTIONS"}
_ITEM = "/api/kinds/{kind}/items/{key:path}"
_DATASET = "/api/kinds/datasets/items/{key:path}"


def _singular(kind: str) -> str:
    return tree.KIND_SPECS[kind].label.lower().removesuffix("s")


def _rename(a: dict) -> str:
    body = a["body"]
    new = body.get("new_name") or body.get("new_key")
    return f"Rename {_singular(a['kind'])} {a['key']} to {new}"


def _copy(a: dict) -> str:
    body = a["body"]
    n = len(body["variable_names"])
    return (
        f"Copy {n} variable{'' if n == 1 else 's'} from {body['source_key']}"
        f" to {a['key']}"
    )


def _rename_entry(a: dict) -> str:
    what = {"documents": "document", "standards": "standard"}[a["kind"]]
    return f"Rename {what} {a['body'].get('old')} to {a['body'].get('new')}"


# Every route that isn't a plain read is in exactly one of these two tables
# (test_versioning_web.py). The value: the commit's subject where the automatic one
# would be unclear, else None.
RECORDED: dict[tuple[str, str], Callable[[dict], str] | None] = {
    ("PUT", "/api/datasets/order"): lambda a: "Reorder datasets",
    ("PUT", _ITEM): None,
    ("DELETE", _ITEM): None,
    ("POST", f"{_DATASET}/copy-variables"): _copy,
    ("POST", f"{_ITEM}/rename"): _rename,
    ("POST", f"{_DATASET}/rename-variable"): lambda a: (
        f"Rename variable {a['body'].get('old')} to {a['body'].get('new')} in {a['key']}"
    ),
    ("POST", "/api/kinds/{kind}/rename-entry"): _rename_entry,
    ("PUT", "/api/standards/config"): None,
    ("POST", "/api/standards/scaffold/dataset"): None,
    ("POST", "/api/standards/scaffold/codelists"): None,
    ("POST", "/api/standards/scaffold/missing-codelists"): None,
    ("POST", "/api/codelist-links/link"): lambda a: (
        f"Link codelist {a['body'].get('key')} to {a['body'].get('source')}"
    ),
    ("POST", "/api/codelist-links/unlink"): lambda a: (
        f"Unlink codelist {a['body'].get('key')}"
    ),
}
NOT_RECORDED: dict[tuple[str, str], str] = {
    ("POST", "/api/setup/open"): "switches trees",
    ("POST", "/api/setup/init"): "writes a new tree, whose settings are all off",
    ("POST", "/api/setup/import"): "writes a new tree, whose settings are all off",
    ("PUT", "/api/state"): "editor preferences, outside the tree",
    ("POST", "/api/helpers"): "reads only",
    ("POST", "/api/cdisc/nci-evs/{standard}/download"): "the NCI cache",
    ("POST", "/api/cdisc/nci-evs/{standard}/save-to-folder"): "a CSV, not YAML",
    ("POST", "/api/standards/config/create-folder"): "an empty folder",
    ("PUT", "/api/vcs/settings"): "settings, outside the tree",
    ("POST", "/api/vcs/sync"): "version control itself",
    ("POST", "/api/vcs/resolve"): "version control itself",
    ("POST", "/api/vcs/commit"): "version control itself",
    ("POST", "/api/vcs/restore"): "Versioning.restore records itself",
}


class TreeVcs:
    """The open tree's `Versioning`, replaced when the tree is switched."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app
        # Held over every recorded write and every sync, so a save can be checked
        # against what a pull changed. Always taken before the engine's own locks.
        self.lock = threading.RLock()
        self.syncing = threading.Lock()
        self._guard = threading.RLock()
        self._current: Versioning | None = None
        self.generation = 0  # bumped whenever files change behind the editor's back
        self._changed_at: dict[str, int] = {}

    def current(self) -> Versioning | None:
        with self._guard:
            root = self.app.state.root
            if root is None or not Path(root).is_dir():
                return None
            if self._current is None or self._current.root != Path(root).resolve():
                self.close()
                self._current = Versioning(root)
            return self._current

    def close(self) -> None:
        """Leaving the tree: commits the autosaves still waiting."""
        with self._guard:
            old, self._current = self._current, None
            self._changed_at = {}
        if old is not None:
            old.close()

    def changed(self, paths: list[str]) -> None:
        if not paths:
            return
        self.generation += 1
        self._changed_at.update(dict.fromkeys(paths, self.generation))

    def stale(self, version: Versioning, kind: str, key: str, seen: int) -> bool:
        """Did a pull or restore change this object since generation `seen`?"""
        try:
            path = version.object_path(kind, key)
        except (KeyError, ValueError, tree.NotFoundError):
            return False  # the route says what is wrong with it
        return self._changed_at.get(path, 0) > seen


def _outcome(result: vcs.RecordResult) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if result.committed is not None:
        c = result.committed
        out["committed"] = {"rev": c.rev, "short": c.short, "message": c.message}
    if result.error:
        out["error"] = result.error[:1000]
    return out


def _recorded(tree_vcs: TreeVcs, endpoint: Callable, method: str, path: str):
    if inspect.iscoroutinefunction(endpoint):
        raise TypeError(f"{method} {path}: a route that writes the tree must be sync")
    describe = RECORDED.get((method, path))

    signature = inspect.signature(endpoint, eval_str=True)

    @functools.wraps(endpoint)
    def wrapper(*args, **kwargs):
        given = signature.bind(*args, **kwargs).arguments
        with tree_vcs.lock:
            version = tree_vcs.current()
            if version is None:
                return endpoint(*args, **kwargs)
            seen = given.get("seen")
            if seen is not None and tree_vcs.stale(
                version, given.get("kind", ""), given.get("key", ""), seen
            ):
                return JSONResponse(
                    {
                        "detail": "not saved: the file changed on disk",
                        "vcs_changed": True,
                    },
                    status_code=409,
                )
            action = None
            if describe is not None:
                try:
                    action = describe(given)
                except (KeyError, TypeError, AttributeError):
                    pass  # a malformed request: the route refuses it
            defer = bool(given.get("autosave"))
            with version.recording(action, defer=defer) as record:
                result = endpoint(*args, **kwargs)
            done = record.result
            if not defer and done.committed is None and not done.error:
                done = version.recorder.flush()  # Save commits waiting autosaves
        said = _outcome(done)
        if not said or isinstance(result, Response):
            return result
        return JSONResponse(
            jsonable_encoder(result), headers={OUTCOME_HEADER: json.dumps(said)}
        )

    wrapper.__signature__ = signature
    wrapper.vcs_recorded = True
    return wrapper


def recording_route(tree_vcs: TreeVcs) -> type[APIRoute]:
    """A route class that records every non-read route not listed in NOT_RECORDED, so a
    new one is recorded unless someone says otherwise."""

    class RecordingRoute(APIRoute):
        def __init__(self, path: str, endpoint: Callable, **kwargs):
            for method in set(kwargs.get("methods") or ["GET"]) - _READ_METHODS:
                if (method, path) not in NOT_RECORDED:
                    endpoint = _recorded(tree_vcs, endpoint, method, path)
                    break
            super().__init__(path, endpoint, **kwargs)

    return RecordingRoute


# -- the /api/vcs/ routes --------------------------------------------------------------


@contextmanager
def _answering() -> Iterator[None]:
    try:
        yield
    except tree.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except vcs.VcsError as exc:
        raise HTTPException(status_code=409, detail=vcs.redact(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _require_object(kind: str, key: str) -> None:
    if kind not in tree.KIND_SPECS:
        raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")
    if not key:
        raise HTTPException(status_code=400, detail="no key")


def _tree_path(path: str) -> str:
    found = inside(path)
    if not is_yaml(found):
        raise ValueError(f"not a YAML file of this tree: {path!r}")
    return found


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


def _conflict(c: vcs.Conflict) -> dict[str, Any]:
    return {
        **object_of(c.path),
        "reason": c.reason,
        "mine_by": c.mine_by and asdict(c.mine_by),
        "theirs_by": c.theirs_by and asdict(c.theirs_by),
        "mine_changes": [asdict(x) for x in vcs.describe.changes(c.base, c.mine)],
        "theirs_changes": [asdict(x) for x in vcs.describe.changes(c.base, c.theirs)],
    }


def _synced(tree_vcs: TreeVcs, result: vcs.SyncResult | None) -> dict[str, Any]:
    payload = None
    if result is not None:
        tree_vcs.changed(result.changed)
        payload = {
            "state": result.state,
            "message": result.message,
            "pulled": result.pulled,
            "pushed": result.pushed,
            "changed": [object_of(p) for p in result.changed],
            "conflicts": [_conflict(c) for c in result.conflicts],
        }
    return {"result": payload, "generation": tree_vcs.generation}


def add_vcs_routes(app: FastAPI, tree_vcs: TreeVcs) -> None:
    # All plain `def`: they run git/svn, some against a network, on the thread pool.
    def need() -> Versioning:
        version = tree_vcs.current()
        if version is None:
            raise HTTPException(status_code=400, detail="no tree is open")
        return version

    def info() -> dict[str, Any]:
        version = tree_vcs.current()
        if version is None:
            return {
                "available": False,
                "reason": "no tree is open",
                "settings": DEFAULTS,
                "status": None,
                "commit_error": "",
                "generation": tree_vcs.generation,
            }
        return {
            **version.info(),
            "commit_error": version.recorder.last_result.error[:1000],
            "generation": tree_vcs.generation,
        }

    @app.get("/api/vcs/status")
    def status():
        return info()

    @app.put("/api/vcs/settings")
    def settings(body: dict):
        with tree_vcs.lock, _answering():
            need().update_settings(body)
        return info()

    @app.post("/api/vcs/sync")
    def sync(body: dict):
        if not tree_vcs.syncing.acquire(blocking=False):
            return {"busy": True, "result": None, "generation": tree_vcs.generation}
        try:
            with tree_vcs.lock, _answering():
                result = need().sync(automatic=body.get("automatic") is True)
                return _synced(tree_vcs, result)
        finally:
            tree_vcs.syncing.release()

    @app.post("/api/vcs/resolve")
    def resolve(body: dict):
        choices = body.get("choices")
        with tree_vcs.lock, _answering():
            if not isinstance(choices, dict) or not choices:
                raise ValueError("body must be {'choices': {path: 'mine'|'theirs'}}")
            for path, side in choices.items():
                _tree_path(path)
                if side not in ("mine", "theirs"):
                    raise ValueError('every choice must be "mine" or "theirs"')
            return _synced(tree_vcs, need().resolve(choices))

    @app.post("/api/vcs/commit")
    def commit(body: dict):
        message = body.get("message")
        with tree_vcs.lock, _answering():
            if message is not None and not isinstance(message, str):
                raise ValueError("message must be text")
            version = need()
            waited = version.recorder.flush()
            made = version.commit_pending(message and message.strip())
            made = made or waited.committed
        return {"commit": made and asdict(made), "error": waited.error}

    @app.get("/api/vcs/history")
    def history(
        kind: str | None = None,
        key: str | None = None,
        limit: int = Query(30, ge=1, le=200),
        skip: int = Query(0, ge=0, le=100_000),
    ):
        if kind is not None or key is not None:
            _require_object(kind or "", key or "")
        with _answering():
            found = need().history(kind, key, limit=limit, skip=skip)
        return {"commits": [asdict(c) for c in found]}

    @app.get("/api/vcs/changes")
    def changes(
        kind: str | None = None,
        key: str | None = None,
        path: str | None = None,
        rev: str | None = None,
    ):
        with _answering():
            if path is not None and rev is not None:
                found = need().changes(_tree_path(path), rev)
            else:
                _require_object(kind or "", key or "")
                found = need().uncommitted(kind, key)
        return {"changes": [asdict(c) for c in found]}

    @app.get("/api/vcs/text")
    def text(
        kind: str | None = None,
        key: str | None = None,
        path: str | None = None,
        rev: str | None = None,
    ):
        with _answering():
            if path is not None and rev is not None:
                found = need().text(_tree_path(path), rev)
            else:
                _require_object(kind or "", key or "")
                version = need()
                file = version.root / version.object_path(kind, key)
                found = file.read_text(encoding="utf-8") if file.is_file() else None
        if found is None:
            raise HTTPException(status_code=404, detail="no such file in that version")
        return {"text": found}

    @app.post("/api/vcs/restore")
    def restore(body: dict):
        fields = [body.get(n) for n in ("kind", "key", "path", "rev")]
        if not all(isinstance(f, str) and f for f in fields):
            raise HTTPException(
                status_code=400, detail="body must be {kind, key, path, rev}"
            )
        kind, key, path, rev = fields
        _require_object(kind, key)
        with tree_vcs.lock, _answering():
            version = need()
            done = version.restore(kind, key, _tree_path(path), rev)
            tree_vcs.changed([version.object_path(kind, key)])
        return {**_outcome(done), "generation": tree_vcs.generation}
