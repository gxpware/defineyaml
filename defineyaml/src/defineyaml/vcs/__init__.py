"""git / svn support for a define tree, shared by the editors. No UI here.

`detect(root)` gives a `Backend` (history, commit, sync) or None; a `Recorder` commits
what each editor action changed. Problems raise `VcsError`, whose text can be shown.
"""

from __future__ import annotations

from pathlib import Path

from . import describe
from . import git as _git
from . import svn as _svn
from .base import (
    Backend,
    Commit,
    Conflict,
    FileChange,
    Status,
    SyncResult,
    VcsError,
    redact,
)
from .describe import Change
from .recorder import Recorder, Recording, RecordResult

__all__ = [
    "Backend",
    "Change",
    "Commit",
    "Conflict",
    "FileChange",
    "RecordResult",
    "Recorder",
    "Recording",
    "Status",
    "SyncResult",
    "VcsError",
    "describe",
    "detect",
    "redact",
]


def detect(root: Path) -> Backend | None:
    """The version control this tree is under: git, else svn, else None (also when the
    tool isn't installed)."""
    root = Path(root).resolve()
    if not root.is_dir():
        return None
    return _git.detect(root) or _svn.detect(root)
