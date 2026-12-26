"""File-tree discovery and comment-preserving save, for the web editor.

Deliberately independent of linker.load_tree: that requires every file in the
tree to validate, which would break browsing the instant one file has a typo
mid-edit. Listing and reading here only ever need raw YAML (io.yaml_io.load);
pydantic validation happens once, at save time, against the data about to be
written - exactly where CLAUDE.md's design puts the "readable message before
the XSD gets a chance to produce an opaque one" boundary (§7.2).
"""

from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import (
    DoubleQuotedScalarString,
    SingleQuotedScalarString,
)

from .io import yaml_io
from .io.yaml_io import LOAD_ERRORS, dumps, load, uses_indented_sequences
from .models import (
    CommentDef,
    Dataset,
    DocumentsFile,
    EnumeratedCodeList,
    ExternalCodeListDef,
    MethodDef,
    ResultDisplay,
    StandardsFile,
    StudyFile,
    ValueListDef,
    WhereClauseDef,
    parse_codelist,
    rename_legacy_keys,
)

# Identity keys tried in order when matching an existing list item to an edited one,
# for every list-of-object field in the schema: Variable.name, Term.code,
# Expression.context, StandardDef.name, Document.name, ValueListEntry.name, ...
_IDENTITY_KEYS = ("name", "code", "context")


class NotFoundError(Exception):
    pass


@dataclass(frozen=True)
class KindSpec:
    kind: str
    label: str
    singleton: bool
    subdir: str | None  # collection kinds: directory under root
    filename: str | None  # singleton kinds: file name directly under root
    model: type[BaseModel] | None  # None only for "codelists" (discriminated union)


KIND_SPECS: dict[str, KindSpec] = {
    "study": KindSpec("study", "Study", True, None, "study.yaml", StudyFile),
    "standards": KindSpec(
        "standards", "Standards", True, None, "standards.yaml", StandardsFile
    ),
    "documents": KindSpec(
        "documents", "Documents", True, None, "documents.yaml", DocumentsFile
    ),
    "datasets": KindSpec("datasets", "Datasets", False, "datasets", None, Dataset),
    "codelists": KindSpec("codelists", "Codelists", False, "codelists", None, None),
    "methods": KindSpec("methods", "Methods", False, "methods", None, MethodDef),
    "comments": KindSpec("comments", "Comments", False, "comments", None, CommentDef),
    "whereclauses": KindSpec(
        "whereclauses", "Where Clauses", False, "whereclauses", None, WhereClauseDef
    ),
    "valuelists": KindSpec(
        "valuelists", "Value Lists", False, "valuelists", None, ValueListDef
    ),
    "analysis_results": KindSpec(
        "analysis_results",
        "Analysis Results",
        False,
        "analysis-results",
        None,
        ResultDisplay,
    ),
}

# Fixed key collection kinds address their singleton file with, so /api/object/study/study works.
SINGLETON_KEY = {kind: kind for kind, spec in KIND_SPECS.items() if spec.singleton}


def _path_for(root: Path, spec: KindSpec, key: str) -> Path:
    if spec.singleton:
        return root / spec.filename
    # A key is a relative_to()-derived stem; anything that could leave the folder (".."
    # or an absolute or drive path, in either OS's spelling) names no object.
    if not key or Path(key).anchor or ".." in re.split(r"[\\/]", key):
        raise NotFoundError(f"{spec.kind}/{key} not found")
    relative = os.path.normpath(os.path.join(spec.subdir, f"{key}.yaml"))
    if not relative.startswith(spec.subdir + os.sep):
        raise NotFoundError(f"{spec.kind}/{key} not found")
    return root / relative


def _to_plain(obj: Any) -> Any:
    if isinstance(obj, (CommentedMap, dict)):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (CommentedSeq, list)):
        return [_to_plain(v) for v in obj]
    return obj


# Read-only parse cache: (path) -> ((mtime_ns, size), plain data). The editor's
# "used by" / orphan / reference scans read every file in the tree on each request;
# re-parsing ~150 files through ruamel round-trip mode costs ~1s per scan, so plain
# (comment-free) data is cached and invalidated by the file's mtime+size. Saves go
# through `load()` directly (they need the CommentedMap), never through this cache.
_PLAIN_CACHE: dict[Path, tuple[tuple[int, int], Any]] = {}


def _load_plain_shared(path: Path) -> Any:
    """Plain data for `path`, possibly shared with other callers - don't mutate."""
    st = path.stat()
    sig = (st.st_mtime_ns, st.st_size)
    hit = _PLAIN_CACHE.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    data = _to_plain(yaml_io.load_plain(path))
    _PLAIN_CACHE[path] = (sig, data)
    return data


def load_plain(path: Path) -> Any:
    """`_to_plain(load(path))`, served from the mtime-keyed cache; a private copy."""
    return copy.deepcopy(_load_plain_shared(path))


_COMPARATOR_SIGNS = {
    "EQ": "=",
    "NE": "≠",
    "LT": "<",
    "LE": "≤",
    "GT": ">",
    "GE": "≥",
    "IN": "in",
    "NOTIN": "not in",
}


def _condition_text(condition: Any) -> str:
    """`PARAMCD = ALT` for one raw where-clause condition; "" if it isn't one."""
    if not isinstance(condition, dict) or not isinstance(
        condition.get("variable"), str
    ):
        return ""
    variable = condition["variable"].split(".", 1)[-1]
    comparator = str(condition.get("comparator") or "")
    values = condition.get("values")
    joined = ", ".join(str(v) for v in values) if isinstance(values, list) else ""
    if comparator in ("IN", "NOTIN"):
        joined = f"({joined})"
    sign = _COMPARATOR_SIGNS.get(comparator, comparator)
    return f"{variable} {sign} {joined}"


def _summary(kind: str, data: dict) -> str:
    """What tells apart the entries of the kinds that have no name of their own."""
    text = ""
    if kind == "comments":
        description = data.get("description")
        text = description if isinstance(description, str) else ""
    elif kind == "whereclauses":
        conditions = data.get("conditions")
        if isinstance(conditions, list):
            text = ", ".join(filter(None, map(_condition_text, conditions)))
    elif kind == "valuelists":
        dataset, variable = data.get("dataset"), data.get("variable")
        text = f"{dataset}.{variable}" if dataset and variable else ""
    text = " ".join(text.split())
    return text[:60] + "…" if len(text) > 60 else text


def _name_and_label(kind: str, path: Path, key: str) -> tuple[str | None, str]:
    try:
        data = _load_plain_shared(path)
    except LOAD_ERRORS:
        return None, key
    if not isinstance(data, dict):
        return None, key
    if kind in ("comments", "whereclauses", "valuelists"):
        summary = _summary(kind, data)
        return None, f"{key} - {summary}" if summary else key
    name = data.get("name")
    label = data.get("label") or data.get("description") or data.get("title")
    if name and label:
        return name, f"{name} - {label}"
    if name:
        return name, str(name)
    return None, key


def list_kinds() -> list[dict]:
    return [
        {"kind": spec.kind, "label": spec.label, "singleton": spec.singleton}
        for spec in KIND_SPECS.values()
    ]


def _apply_dataset_order(root: Path, items: list[dict]) -> list[dict]:
    """Mirrors linker.py's _ordered_datasets on the lightweight {key, label, name} shape
    list_items works with, rather than the validated Dataset models linker.load_tree
    requires - this module's whole point is browsing a tree that doesn't fully validate
    yet, so it can't lean on linker.py's own ordering without first paying for that.
    """
    try:
        study_data = _load_plain_shared(root / "study.yaml")
    except LOAD_ERRORS:
        return items
    order = study_data.get("dataset_order") if isinstance(study_data, dict) else None
    if not order:
        return items
    by_name = {item["name"]: item for item in items if item.get("name")}
    ordered: list[dict] = []
    seen: set[str] = set()
    for name in order:
        if name in by_name and name not in seen:
            ordered.append(by_name[name])
            seen.add(name)
    for item in items:  # already alphabetical, from the directory scan below
        if item.get("name") not in seen:
            ordered.append(item)
            seen.add(item.get("name"))
    return ordered


def list_items(root: Path, kind: str) -> list[dict]:
    spec = KIND_SPECS[kind]
    if spec.singleton:
        path = root / spec.filename
        return [{"key": kind, "label": spec.label}] if path.exists() else []
    directory = root / spec.subdir
    if not directory.is_dir():
        return []
    items = []
    for path in sorted(directory.rglob("*.yaml")):
        key = path.relative_to(directory).with_suffix("").as_posix()
        name, label = _name_and_label(kind, path, key)
        items.append({"key": key, "label": label, "name": name})
    if kind == "datasets":
        items = _apply_dataset_order(root, items)
    return items


def _walk_scalars(obj: Any, prefix: str = ""):
    """Yield (dotted-field-path, scalar) for every leaf value in a loaded YAML doc -
    lists don't add an index to the path (a term's decode is just `terms.decode`),
    which keeps a content-match snippet readable."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_scalars(v, f"{prefix}{k}.")
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_scalars(v, prefix)
    elif obj is not None and not isinstance(obj, bool):
        yield prefix.rstrip("."), obj


def search_items(root: Path, kind: str, q: str, limit: int = 200) -> list[dict]:
    """list_items() plus a full-text pass over each file's contents. A blank query is
    just list_items() (every entry `match: "name"`). Otherwise each entry is tagged
    `match: "name"` when the query hits its name/label/file key, or `match: "content"`
    (with a `snippet` of the first field that matched - e.g. a codelist term's decode)
    when it only turns up inside the file. Name matches are returned before content
    matches; the two groups are each already in list_items() order.
    """
    spec = KIND_SPECS[kind]
    items = list_items(root, kind)
    q_l = (q or "").strip().lower()
    if not q_l:
        return [{**it, "match": "name", "snippet": None} for it in items][:limit]

    name_hits: list[dict] = []
    content_hits: list[dict] = []
    for it in items:
        haystack = " ".join(
            str(it.get(f) or "") for f in ("name", "label", "key")
        ).lower()
        if q_l in haystack:
            name_hits.append({**it, "match": "name", "snippet": None})
            continue
        if spec.singleton:
            continue
        try:
            data = _load_plain_shared(_path_for(root, spec, it["key"]))
        except LOAD_ERRORS:
            continue
        for field_path, value in _walk_scalars(data):
            if q_l in str(value).lower():
                text = " ".join(str(value).split())
                if len(text) > 90:
                    text = text[:90] + "…"
                content_hits.append(
                    {
                        **it,
                        "match": "content",
                        "snippet": f"{field_path}: {text}" if field_path else text,
                    }
                )
                break
    return (name_hits + content_hits)[:limit]


def read_object(root: Path, kind: str, key: str) -> dict:
    spec = KIND_SPECS[kind]
    path = _path_for(root, spec, key)
    if not path.exists():
        raise NotFoundError(f"{kind}/{key} not found")
    data = load_plain(path)
    if kind == "codelists":
        rename_legacy_keys(data)  # the editor only knows the current spelling
    return data


def model_class(kind: str, data: dict | None = None) -> type[BaseModel]:
    spec = KIND_SPECS[kind]
    if spec.model is not None:
        return spec.model
    return ExternalCodeListDef if data and "external" in data else EnumeratedCodeList


def schema_for(kind: str) -> dict:
    if kind == "codelists":
        return {
            "enumerated": EnumeratedCodeList.model_json_schema(),
            "external": ExternalCodeListDef.model_json_schema(),
        }
    return KIND_SPECS[kind].model.model_json_schema()


def validate(kind: str, data: dict) -> BaseModel:
    if kind == "codelists":
        return parse_codelist(data)
    return KIND_SPECS[kind].model.model_validate(data)


def _identity(item: Any) -> tuple[str, Any] | None:
    if not isinstance(item, dict):
        return None
    for k in _IDENTITY_KEYS:
        if k in item:
            return (k, item[k])
    return None


def _plain(node: Any) -> Any:
    """A loaded ruamel node as plain dict/list/scalars, for content comparison."""
    if isinstance(node, dict):
        return {k: _plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_plain(v) for v in node]
    if isinstance(node, str):
        return str(node)
    return node


def _merge(existing: Any, new: Any) -> Any:
    """Merge `new` (plain JSON-derived data) into `existing` (a ruamel node loaded
    from disk) in place where the shapes line up, so an untouched key or list item
    keeps its comment. A list-of-objects field matches items by name/code/context
    (whichever the item has) so reordering, editing, adding and removing rows each
    only disturb the rows actually affected - not every comment in the list. A field
    whose value changed *type* (e.g. a scalar replaced by a mapping) can't merge
    structurally; it's just replaced, same as a brand new key or item. An unchanged
    string keeps its node (and so its quoting), a changed one keeps the quoting style. In
    a list whose length didn't change, a row nothing else matches (renamed, or without an
    identity) is merged into the row at its position, keeping flow style and comments.
    """
    if isinstance(existing, CommentedMap) and isinstance(new, dict):
        for key in list(existing.keys()):
            if key not in new:
                del existing[key]
        for key, value in new.items():
            old = existing.get(key)
            if isinstance(old, (CommentedMap, CommentedSeq)) and value in ({}, []):
                # An emptied block collection under a commented key would be written as
                # `[]` on a line of its own, which doesn't parse. A plain one goes on the
                # key's line; the parent holds the key's comment too.
                existing[key] = value
                if key in existing.ca.items:
                    comment = existing.ca.items[key][2]
                    existing.ca.items[key] = [None, None, comment, None]
                continue
            existing[key] = _merge(existing[key], value) if key in existing else value
        return existing
    if isinstance(existing, CommentedSeq) and isinstance(new, list):
        # Each node on disk is used once: names repeat (two CDISC/NCI standards), and
        # merging both rows into one node would save the same row twice.
        pool: dict[Any, list[int]] = {}
        for at, node in enumerate(existing):
            pool.setdefault(_identity(node), []).append(at)
        source: list[int | None] = [None] * len(new)  # the disk row each one came from
        changed = []
        # Unchanged rows first: they keep their node - comments, flow style, quoting. It's
        # also the only match for a row with no identity (a where-clause condition, an ARM
        # analysis dataset, a DocumentRef).
        for i, item in enumerate(new):
            rows = pool.get(_identity(item), [])
            n = next(
                (n for n, at in enumerate(rows) if _plain(existing[at]) == item), None
            )
            if n is None:
                changed.append(i)
            else:
                source[i] = rows.pop(n)
        leftover = []
        for i in changed:
            ident = _identity(new[i])
            rows = pool.get(ident) if ident is not None else None
            if rows:
                source[i] = rows.pop(0)
            else:
                leftover.append(i)
        unused = {at for rows in pool.values() for at in rows}
        for i in leftover:
            if len(existing) == len(new) and i in unused:
                unused.discard(i)
                source[i] = i
        merged_items = [
            item if at is None else _merge(existing[at], item)
            for item, at in zip(new, source)
        ]
        # A comment trailing a row is kept by the sequence, under the row's position, and
        # slice assignment drops it: move each one with its row.
        comments = dict(existing.ca.items)
        existing[:] = merged_items
        existing.ca.items.clear()
        existing.ca.items.update(
            {i: comments[at] for i, at in enumerate(source) if at in comments}
        )
        return existing
    if isinstance(existing, str) and isinstance(new, str):
        if existing == new:
            return existing
        if isinstance(existing, (DoubleQuotedScalarString, SingleQuotedScalarString)):
            return type(existing)(new)
    return new


def save_object(root: Path, kind: str, key: str, new_data: dict) -> BaseModel:
    """Validate `new_data`; only if that succeeds, merge it into the on-disk YAML
    (preserving comments per `_merge`'s rules) and write it back. Raises
    pydantic.ValidationError, leaving the file untouched, if `new_data` is invalid.
    """
    validated = validate(kind, new_data)
    spec = KIND_SPECS[kind]
    path = _path_for(root, spec, key)
    indented = False
    if path.exists():
        # Keep the file's own block-sequence indent: re-indenting every list on an
        # unrelated edit made the whole file a diff (`define fmt` is what canonicalises).
        indented = uses_indented_sequences(path.read_text(encoding="utf-8"))
        existing = load(path)
        if kind == "codelists":
            rename_legacy_keys(existing)  # keep the renamed key's position and comment
        merged = _merge(existing, new_data)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        merged = new_data
    text = dumps(merged, indented_sequences=indented)
    # The file may be someone's only copy: never replace it with one that reads
    # differently, or not at all.
    try:
        intact = _plain(load(StringIO(text))) == _plain(merged)
    except LOAD_ERRORS:
        intact = False
    if not intact:
        raise ValueError(
            f"{kind}/{key} was not saved: its comments or layout can't be combined with "
            "this change. Remove the comments near the change in the file and save again."
        )
    yaml_io.write_text(path, text)
    return validated


def object_path(root: Path, kind: str, key: str) -> Path:
    """The YAML file one object lives in (it need not exist yet)."""
    return _path_for(root, KIND_SPECS[kind], key)


def move_object(root: Path, kind: str, key: str, new_key: str) -> Path:
    """Rename one collection object's file to `new_key` (a "/" makes a subdirectory),
    byte-for-byte - content and comments untouched. Empty directories left behind are
    removed. Raises NotFoundError if it's missing, FileExistsError if the target exists,
    ValueError for a singleton or a key that leaves the kind's directory."""
    spec = KIND_SPECS[kind]
    if spec.singleton:
        raise ValueError(f"{kind} is a singleton file and can't be renamed")
    new_key = new_key.strip().strip("/")
    if not new_key or ".." in new_key.split("/"):
        raise ValueError(f"invalid file name {new_key!r}")
    src, dst = _path_for(root, spec, key), _path_for(root, spec, new_key)
    if not src.exists():
        raise NotFoundError(f"{kind}/{key} not found")
    if dst.exists():
        raise FileExistsError(f"{kind}/{new_key}.yaml already exists")
    base = (root / spec.subdir).resolve()
    if not dst.resolve().is_relative_to(base):
        raise ValueError(f"invalid file name {new_key!r}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    parent = src.parent
    while parent.resolve() != base and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent
    return dst


def delete_object(root: Path, kind: str, key: str) -> None:
    spec = KIND_SPECS[kind]
    if spec.singleton:
        raise ValueError(
            f"{kind} is a singleton file and can't be deleted, only edited"
        )
    path = _path_for(root, spec, key)
    if not path.exists():
        raise NotFoundError(f"{kind}/{key} not found")
    path.unlink()
