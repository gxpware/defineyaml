"""What reference fields can name, and where each name lives. Best effort, like the
web editor's: a file that won't parse is skipped. No GUI.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from defineyaml import oid as oidmod
from defineyaml import tree
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml_editor import where_values

_PATH_KINDS = ("methods", "comments", "whereclauses")
_ENTRY_KINDS = ("documents", "standards")


@dataclass(frozen=True)
class Target:
    kind: str
    key: str
    path: tuple = ()  # the row or field to select, e.g. ("variables", 3)


def _slug(text: Any, *, path: bool = False) -> str | None:
    try:
        return oidmod.path_to_slug(text) if path else oidmod.slugify(text)
    except (ValueError, TypeError, AttributeError):
        return None


def _read(root: Path, kind: str, key: str) -> dict:
    try:
        data = tree.read_object(root, kind, key)
    except (*LOAD_ERRORS, tree.NotFoundError):
        return {}
    return data if isinstance(data, dict) else {}


def _rows(data: dict, field: str) -> list[dict]:
    rows = data.get(field)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


class RefIndex:
    """Rebuilt lazily after `invalidate()` (a save, a delete, a rename)."""

    def __init__(self, root: Path):
        self.root = root
        self._cache: dict[str, dict[str, Target]] = {}
        self._values: dict[str, dict] = {}
        self._codelists: list | None = None

    def invalidate(self) -> None:
        self._cache.clear()
        self._values.clear()
        self._codelists = None

    def codelists(self) -> list[tuple[str, str | None]]:
        """(name, nci_code) of the saved codelists."""
        if self._codelists is None:
            self._codelists = []
            for name, target in self._load("codelists").items():
                nci = _read(self.root, "codelists", target.key).get("nci_code")
                self._codelists.append((name, nci and str(nci)))
        return self._codelists

    def value_options(self, variable: str) -> dict:
        """What a condition on DATASET.VARIABLE can compare against."""
        if variable not in self._values:
            self._values[variable] = where_values.value_options(self.root, variable)
        return self._values[variable]

    def names(self, target: str, *, dataset: str = "") -> list[str]:
        """Completion candidates. `dataset` scopes "variables" and "valuelists"."""
        if target == "variables":
            prefix = f"{dataset}."
            return sorted(
                n[len(prefix) :] for n in self._load("items") if n.startswith(prefix)
            )
        names = list(self._load(target))
        if target == "valuelists" and dataset:
            prefix = f"{dataset}."
            names += [n[len(prefix) :] for n in names if n.startswith(prefix)]
        return sorted(names)

    def resolve(self, target: str, text: str, *, dataset: str = "") -> Target | None:
        """The object a reference written as `text` points at."""
        if not target or not text or text.startswith("oid:"):
            return None
        if target == "variables":
            target, text = "items", f"{dataset}.{text}"
        if target == "valuelists" and "." not in text:
            text = f"{dataset}.{text}"
        if target == "items":
            text = ".".join(text.split(".")[:2])
        table = self._load(target)
        if text in table:
            return table[text]
        path = target in _PATH_KINDS
        want = _slug(text, path=path)
        return next(
            (t for n, t in table.items() if want and _slug(n, path=path) == want), None
        )

    def _load(self, target: str) -> dict[str, Target]:
        if target not in self._cache:
            self._cache[target] = self._build(target)
        return self._cache[target]

    def _build(self, target: str) -> dict[str, Target]:
        out: dict[str, Target] = {}
        if target in _ENTRY_KINDS:
            for i, row in enumerate(_rows(_read(self.root, target, target), target)):
                if row.get("name"):
                    out.setdefault(
                        str(row["name"]), Target(target, target, (target, i))
                    )
            return out
        kind = "datasets" if target == "items" else target
        for item in tree.list_items(self.root, kind):
            key = item["key"]
            if target in _PATH_KINDS:
                out[key] = Target(kind, key)
                continue
            data = _read(self.root, kind, key)
            if target == "items":
                for i, var in enumerate(_rows(data, "variables")):
                    if data.get("name") and var.get("name"):
                        name = f"{data['name']}.{var['name']}"
                        out[name] = Target(kind, key, ("variables", i))
            elif target == "valuelists":
                if data.get("dataset") and data.get("variable"):
                    out[f"{data['dataset']}.{data['variable']}"] = Target(kind, key)
            elif data.get("name"):
                out[str(data["name"])] = Target(kind, key)
        return out
