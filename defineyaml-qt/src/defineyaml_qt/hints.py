"""What the tree's standards say, read off the GUI thread and kept until the files
change. A lookup never waits: None means not read yet, and `changed` follows.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from defineyaml_editor import standard_scaffold, where_values

from .refs import RefIndex
from .tasks import background


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _sources(root: Path) -> list[Path]:
    """The files the answers come from."""
    out = [root / "standards.yaml"]
    try:
        folder = standard_scaffold.resolve_folder(root)
    except (OSError, standard_scaffold.local_standards.LocalStandardsError):
        return out
    entries = standard_scaffold.standards_with_files(root)
    return [*out, folder, *(folder / e["file"] for e in entries)]


class StandardHints(QObject):
    changed = Signal()

    def __init__(self, root: Path, parent: QObject | None = None):
        super().__init__(parent)
        self.root = root
        self._drop()

    def _drop(self) -> None:
        self._cache: dict = {}
        self._asked: set = set()
        yaml = self.root / "standards.yaml"
        self._seen = {yaml: _stamp(yaml)}  # path -> as it was before it was read

    def poll(self) -> None:
        """Forget everything if a source changed; a few `stat`s."""
        if any(_stamp(p) != s for p, s in self._seen.items()):
            self._drop()

    def _get(self, key, read):
        if key in self._cache or key in self._asked:
            return self._cache.get(key)
        self._asked.add(key)
        asked = self._asked  # replaced when the files change: a late answer is dropped
        root = self.root

        def work():
            seen = {p: _stamp(p) for p in _sources(root)}
            return seen, read(root)

        def done(found) -> None:
            if asked is self._asked:
                seen, self._cache[key] = found
                self._seen.update(seen)
                self.changed.emit()

        def failed(_exc) -> None:  # a hint: the file's own tab says what is wrong
            if asked is self._asked:
                self._cache[key] = None

        background(self, work, done, failed)
        return None

    def _newest(self, key: tuple, generation: int, read):
        """An answer that ages with every save: the last one until the new one is read,
        so that notes don't blink. Only the newest is kept."""
        found = self._get((*key, generation), read)
        if found is None:
            return self._cache.get(key)
        if self._cache.get(key) is not found:
            self._cache[key] = found
            for k in [k for k in self._asked if k[:-1] == key and k[-1] < generation]:
                self._asked.discard(k)
                self._cache.pop(k, None)
        return found

    def variables(self) -> list | None:
        """For standard_scaffold.hints_for."""
        return self._get("ig", standard_scaffold.ig_variables)

    def codelist(self, name: str, nci_code: str | None) -> dict | None:
        """The CT codelist of this name or C-code."""
        found = self._get(
            ("ct", name, nci_code),
            lambda root: standard_scaffold.codelist_reference(root, name, nci_code),
        )
        return found if found and found["found"] else None

    def tree_codelists(self, generation: int) -> list | None:
        """RefIndex.codelists; `generation` is RefIndex.generation."""
        return self._newest(
            ("codelists",), generation, lambda root: RefIndex(root).codelists()
        )

    def values(self, variable: str, generation: int) -> dict | None:
        """What a condition on DATASET.VARIABLE can compare against."""
        return self._newest(
            ("values", variable),
            generation,
            lambda root: where_values.value_options(root, variable),
        )

    def dictionaries(self) -> list[str] | None:
        found = self._get("dictionaries", standard_scaffold.external_dictionary_names)
        return found and found["names"]
