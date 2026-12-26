"""Which tree object (and variable) a lint finding is about - shared by the web and
desktop editors.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from pathlib import Path

from defineyaml import tree
from defineyaml.io.yaml_io import LOAD_ERRORS


def object_for_path(root: Path, path: str | None) -> dict:
    """{kind, key} of the tree object a lint finding's file path names, so the
    editor can link the finding to it; {} when it names no single object."""
    if not path:
        return {}
    try:
        rel = Path(path).resolve().relative_to(root.resolve())
    except ValueError:
        return {}
    for spec in tree.KIND_SPECS.values():
        if spec.singleton and rel.as_posix() == spec.filename:
            return {"kind": spec.kind, "key": spec.kind}
        if not spec.singleton and rel.parts[:1] == (spec.subdir,):
            key = Path(*rel.parts[1:]).with_suffix("").as_posix()
            return {"kind": spec.kind, "key": key}
    return {}


def variable_for_finding(data: dict, key: str, message: str) -> str | None:
    """The variable of one dataset a lint finding is about. Core's per-variable rules
    open their message with `DATASET.VARIABLE:` (or `file:VARIABLE `); only an exact
    match against the dataset's own variable names counts."""
    for var in data.get("variables") or []:
        name = var.get("name") if isinstance(var, dict) else None
        if name and message.startswith(
            (f"{data.get('name')}.{name}:", f"{key}:{name} ")
        ):
            return name
    return None


def field_for_finding(rule: str, message: str, fields: Collection[str]) -> str | None:
    """The field of `fields` a lint finding is most likely about: lint names no field,
    so it is read from the rule's name, then from the message."""
    named = [rule.replace("-", "_"), *rule.split("-")]
    words = re.findall(r"[a-z_]+", message.split(": ", 1)[-1])
    return next((w for w in [*named, *words] if w in fields), None)


def finding_dict(root: Path, f, datasets: dict[str, object]) -> dict:
    """One lint finding as JSON. `datasets` caches the datasets read across findings."""
    out = {"severity": f.severity, "rule": f.rule, "message": f.message}
    out.update(object_for_path(root, f.path))
    if out.get("kind") == "datasets":
        key = out["key"]
        if key not in datasets:
            try:
                datasets[key] = tree.read_object(root, "datasets", key)
            except (*LOAD_ERRORS, tree.NotFoundError):
                datasets[key] = None
        data = datasets[key]
        if isinstance(data, dict):
            variable = variable_for_finding(data, key, f.message)
            if variable:
                out["variable"] = variable
    return out
