"""Commit what an editor action changed, by comparing the tree before and after it."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path

from . import describe
from .base import Backend, Commit, VcsError, known_lock, read_bytes, text_of, yaml_files

_PROBLEMS = (VcsError, OSError, subprocess.SubprocessError, ValueError)
_RECHECK = 30.0  # how long "not under version control" is believed


@dataclass(frozen=True)
class RecordResult:
    committed: Commit | None = None
    message: str = ""
    error: str = ""


class Recording:
    """What `recording()` yields; `result` is filled when the block is left."""

    def __init__(self) -> None:
        self.result = RecordResult()


_SETTLED = 2_000_000_000  # ns; younger files may change again within one timestamp

_Cache = dict[str, tuple[tuple[int, int, int, int], bytes]]


def _snapshot(root: Path, cache: _Cache) -> dict[str, bytes]:
    """Every tree file's content. Unchanged files aren't read again: a change moves the
    size or a time (on POSIX ctime too, which no program can put back)."""
    found = {}
    for path in yaml_files(root):
        try:
            stat = os.stat(f"{root}/{path}")  # Path objects cost more than the stat
            key = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
            seen = cache.get(path)
            if seen and seen[0] == key:
                found[path] = seen[1]
                continue
            data = read_bytes(root / path)
        except OSError:
            continue  # unreadable or gone: nothing to compare
        if data is not None:
            found[path] = data
            if time.time_ns() - max(stat.st_mtime_ns, stat.st_ctime_ns) > _SETTLED:
                cache[path] = key, data
            else:
                cache.pop(path, None)
    return found


class Recorder:
    def __init__(
        self, root: Path, enabled: Callable[[], bool], idle: float = 60.0
    ) -> None:
        self.root = Path(root).resolve()
        self.enabled = enabled
        self.idle = idle
        self.last_result = RecordResult()  # also what the idle timer's commit came to
        self._lock = threading.RLock()
        self._before: dict[str, bytes | None] = {}  # deferred: path -> first "before"
        self._action: str | None = None
        self._timer: threading.Timer | None = None
        self._cache: _Cache = {}
        self._generation = 0
        self._closed = False
        self._backend: Backend | None = None
        self._looked = float("-inf")

    def _find(self) -> Backend | None:
        from . import detect  # here: the package imports this module

        if self._backend is None and time.monotonic() - self._looked > _RECHECK:
            self._backend = detect(self.root)
            self._looked = time.monotonic()
        return self._backend

    @contextmanager
    def recording(
        self, action: str | None = None, defer: bool = False
    ) -> Iterator[Recording]:
        record = Recording()
        backend = self._find() if self.enabled() else None
        if backend is None:
            # still not in the middle of someone's merge
            with known_lock(self.root) or nullcontext():
                yield record
            return
        # the repository lock: a pull must not run between the two snapshots
        with self._lock, backend.lock:
            before = _snapshot(self.root, self._cache)
            try:
                yield record
            except BaseException:
                # half done: leave what changed uncommitted, also if it was waiting
                after = _snapshot(self.root, self._cache)
                for path in {*before, *after}:
                    if before.get(path) != after.get(path):
                        self._before.pop(path, None)
                raise
            after = _snapshot(self.root, self._cache)
            changed = {
                path: before.get(path)
                for path in sorted({*before, *after})
                if before.get(path) != after.get(path)
            }
            if not changed:
                return
            if self._before and self._before.keys().isdisjoint(changed):
                self._flush(backend)  # another object: the earlier one is finished
            merged = {**changed, **self._before}
            if defer and not self._closed:
                self._before = merged
                self._action = action
                self._start_timer()
                return
            self._cancel()
            self._before = {}
            record.result = self._commit(backend, merged, action)

    def _commit(
        self,
        backend: Backend,
        before: dict[str, bytes | None],
        action: str | None,
    ) -> RecordResult:
        message = ""
        try:
            after = {path: read_bytes(self.root / path) for path in before}
            changes = {
                path: describe.changes(text_of(old), text_of(after[path]))
                for path, old in before.items()
                if old != after[path]
            }
            if not changes:
                return RecordResult()
            message = describe.message(changes, action, backend.user())
            commit = backend.commit(list(changes), message)
            result = RecordResult(commit, message if commit else "")
        except _PROBLEMS as exc:
            result = RecordResult(None, message, str(exc))
        self.last_result = result
        return result

    def _cancel(self) -> None:
        self._generation += 1
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _start_timer(self) -> None:
        self._cancel()
        self._timer = threading.Timer(self.idle, self._expired, [self._generation])
        self._timer.daemon = True
        self._timer.start()

    def _expired(self, generation: int) -> None:
        with self._lock:
            if generation == self._generation:  # not put off while we waited
                self.flush()

    def _flush(self, backend: Backend) -> RecordResult:
        self._cancel()
        before, self._before = self._before, {}
        return self._commit(backend, before, self._action) if before else RecordResult()

    def flush(self) -> RecordResult:
        """Commit what `defer=True` saves are still waiting for."""
        with self._lock:
            if not self._before:
                return RecordResult()
            backend = self._find() if self.enabled() else None
            if backend is None:  # switched off meanwhile: leave them uncommitted
                self._cancel()
                self._before = {}
                return RecordResult()
            with backend.lock:
                return self._flush(backend)

    def close(self) -> RecordResult:
        with self._lock:
            self._closed = True
            return self.flush()
