"""Rename an object - or a dataset variable - and rewrite every reference to it.

References in this format are names (CLAUDE.md §3), so renaming a codelist's `name:` or
moving `methods/adsl/trtsdt.yaml` silently breaks every file that points at it - the
build then fails with "unresolved reference". This module does the find-replace half of
"a rename is one file plus a find-replace of its name": it renames the target, then walks
every other YAML file's *loaded ruamel node* and rewrites matching reference strings in
place, so comments, key order and the formatting of everything untouched survive (the
same guarantee `tree.save_object` gives an editor save).

Matching mirrors the linker: names compare by `oid.slugify`, paths by
`oid.path_to_slug`, items by slugified `DATASET.VARIABLE[.ENTRY]` - so a reference this
rewrites is exactly one a build would have resolved to the old object. `{oid: ...}`
references aren't touched (they don't name anything; usages.py ignores them too).

What counts as a reference to what (models/*.py, linker.py's resolve_* functions):

  codelist      `codelist:`, `role_codelist:`
  method        `method:`
  comment       `comment:`, `join_comment:`
  where clause  `where:` (a string; a list is inline conditions), and each string
                branch of `where: {any: [...]}`
  dataset       `dataset:` (value list, ARM analysis dataset); the first segment of
                `same_as:`/`parameter:`/`variable:` (a RangeCheck) and of a dotted
                `valuelist:`; study.yaml `dataset_order:`
  variable      the second segment of those dotted refs; a bare `valuelist:` inside the
                owning dataset; a value list's `variable:`; an ARM analysis dataset's
                `variables:`; the dataset's own `keys:`

  document      (documents.yaml entry) `document:`, a DocumentRef's `ref:`,
                `annotated_crf:`/`supplemental_docs:` - see rename_entry
  standard      (standards.yaml entry) `standard:`

A Predecessor origin's `source:` (e.g. `DM.STUDYID`) is free text, not a resolved
reference, but it names a dataset variable in exactly the dotted form, so it's rewritten
too - leaving it pointing at a name that no longer exists helps nobody.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from defineyaml import oid as oidmod
from defineyaml import standard_ref
from defineyaml import tree as treemod
from defineyaml.io.yaml_io import LOAD_ERRORS, dump, load

_NAME_KINDS = ("datasets", "codelists")
_REF_FIELDS = {
    "codelists": ("codelist",),
    "methods": ("method",),
    "comments": ("comment", "join_comment"),
    "whereclauses": ("where",),
}
_DOTTED_ITEM_FIELDS = ("same_as", "parameter", "variable")


class RenameError(ValueError):
    pass


def _slug(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    try:
        return oidmod.slugify(text)
    except ValueError:
        return None


def _path_slug(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    try:
        return oidmod.path_to_slug(text)
    except ValueError:
        return None


# A rewrite rule: (field name, value, ctx) -> replacement string, or None to leave it.
# ctx carries the owning file's kind and, for a dataset file, its dataset name (a bare
# `valuelist:` is relative to it). A mapping hook additionally sees whole mappings, for
# the rules that need a sibling key (an ARM dataset's `variables:` next to `dataset:`).
Scalar = Callable[[str, str, dict], str | None]
Mapping = Callable[[dict, dict], int]


def _rewrite(node: Any, scalar: Scalar, mapping: Mapping | None, ctx: dict) -> int:
    changed = 0
    if isinstance(node, dict):
        if mapping is not None:
            changed += mapping(node, ctx)
        for k in list(node.keys()):
            v = node[k]
            if isinstance(v, str):
                new = scalar(k, v, ctx)
                if new is not None and new != v:
                    node[k] = new
                    changed += 1
            else:
                changed += _rewrite(v, scalar, mapping, ctx)
    elif isinstance(node, list):
        for item in node:
            changed += _rewrite(item, scalar, mapping, ctx)
    return changed


def _replace_in_list(seq: Any, match: Callable[[str], bool], new: str) -> int:
    if not isinstance(seq, list):
        return 0
    n = 0
    for i, v in enumerate(seq):
        if isinstance(v, str) and match(v):
            seq[i] = new
            n += 1
    return n


def _apply_everywhere(
    root: Path, scalar: Scalar, mapping: Mapping | None
) -> list[dict]:
    """Run one rewrite over every object file; write only the files that changed."""
    updated = []
    for kind in treemod.KIND_SPECS:
        for item in treemod.list_items(root, kind):
            path = treemod.object_path(root, kind, item["key"])
            try:
                data = load(path)
            except LOAD_ERRORS:
                continue  # an unparseable file can't be safely rewritten
            if not isinstance(data, dict):
                continue
            ctx = {
                "kind": kind,
                "dataset": data.get("name") if kind == "datasets" else None,
            }
            n = _rewrite(data, scalar, mapping, ctx)
            if n:
                dump(data, path)
                updated.append({"kind": kind, "key": item["key"], "count": n})
    return updated


def _names_in_kind(root: Path, kind: str, skip_key: str) -> set[str]:
    return {
        s
        for item in treemod.list_items(root, kind)
        if item["key"] != skip_key and (s := _slug(item.get("name")))
    }


def rename_object(
    root: Path,
    kind: str,
    key: str,
    *,
    new_key: str | None = None,
    new_name: str | None = None,
) -> dict:
    """Move `kind/key` to `new_key` and/or (datasets, codelists) change its `name:`, then
    rewrite every reference. Returns {key, updated: [{kind, key, count}]}."""
    if kind not in treemod.KIND_SPECS or treemod.KIND_SPECS[kind].singleton:
        raise RenameError(f"{kind} objects can't be renamed")
    new_key = (new_key or "").strip().strip("/") or None
    new_name = (new_name or "").strip() or None
    if new_key == key:
        new_key = None
    data = treemod.read_object(root, kind, key)
    old_name = data.get("name")
    if new_name is not None and kind not in _NAME_KINDS:
        raise RenameError(
            f"{kind} are identified by their file path - give a new file name"
        )
    if new_name == old_name:
        new_name = None
    if new_key is None and new_name is None:
        raise RenameError(
            "nothing to rename - the new name/path is the same as the old one"
        )
    if new_name is not None:
        if _slug(new_name) is None:
            raise RenameError(f"invalid name {new_name!r}")
        if _slug(new_name) in _names_in_kind(root, kind, key):
            raise RenameError(f"a {kind[:-1]} named {new_name!r} already exists")
    if new_key is not None:
        if _path_slug(new_key) is None:
            raise RenameError(f"invalid file name {new_key!r}")
        if kind in ("methods", "comments", "whereclauses", "analysis_results"):
            # The OID derives from the path slug, so two paths slugging alike collide.
            taken = {
                _path_slug(i["key"])
                for i in treemod.list_items(root, kind)
                if i["key"] != key
            }
            if _path_slug(new_key) in taken:
                raise RenameError(
                    f"{new_key!r} resolves to the same reference as an existing {kind[:-1]}"
                )
        try:
            treemod.move_object(root, kind, key, new_key)
        except FileExistsError as exc:
            raise RenameError(str(exc)) from exc
    final_key = new_key or key

    if new_name is not None:
        path = treemod.object_path(root, kind, final_key)
        node = load(path)
        node["name"] = new_name
        dump(node, path)

    updated: list[dict] = []
    if kind in _REF_FIELDS and kind != "codelists" and new_key is not None:
        fields = _REF_FIELDS[kind]
        old = _path_slug(key)

        def scalar(k: str, v: str, ctx: dict) -> str | None:
            return new_key if k in fields and _path_slug(v) == old else None

        def mapping(node: dict, ctx: dict) -> int:
            # where: {any: [...]} - a where clause named as one branch of an OR.
            where = node.get("where") if kind == "whereclauses" else None
            if isinstance(where, dict) and isinstance(where.get("any"), list):
                return _replace_in_list(
                    where["any"], lambda s: _path_slug(s) == old, new_key
                )
            return 0

        updated = _apply_everywhere(root, scalar, mapping)
    elif kind == "codelists" and new_name is not None:
        old = _slug(old_name)

        def scalar(k: str, v: str, ctx: dict) -> str | None:
            # linked_to: (a DefineYAML-only codelist -> codelist link) names one too.
            hit = k in ("codelist", "role_codelist", "linked_to") and _slug(v) == old
            return new_name if hit else None

        updated = _apply_everywhere(root, scalar, None)
    elif kind == "datasets" and new_name is not None:
        updated = _rewrite_dataset_refs(root, old_name, new_name)
    return {"key": final_key, "updated": updated}


def _split(v: str) -> list[str]:
    return v.split(".")


def _rewrite_dataset_refs(root: Path, old_name: str, new_name: str) -> list[dict]:
    old = _slug(old_name)

    def first_is_old(v: str, min_parts: int) -> bool:
        parts = _split(v)
        return len(parts) >= min_parts and _slug(parts[0]) == old

    def with_first(v: str) -> str:
        return ".".join([new_name, *_split(v)[1:]])

    def scalar(k: str, v: str, ctx: dict) -> str | None:
        if k == "dataset" and _slug(v) == old:
            return new_name
        if k in _DOTTED_ITEM_FIELDS and first_is_old(v, 2):
            return with_first(v)
        if k == "valuelist" and len(_split(v)) == 2 and first_is_old(v, 2):
            return with_first(v)
        return None

    def mapping(node: dict, ctx: dict) -> int:
        n = 0
        if (
            ctx["kind"] == "study"
            and "dataset_order" in node
            and ctx.setdefault("_top", node) is node
        ):
            n += _replace_in_list(
                node["dataset_order"], lambda s: _slug(s) == old, new_name
            )
        src = node.get("source")
        if (
            node.get("type") == "Predecessor"
            and isinstance(src, str)
            and first_is_old(src, 2)
        ):
            node["source"] = with_first(src)
            n += 1
        return n

    return _apply_everywhere(root, scalar, mapping)


def rename_variable(root: Path, dataset_key: str, old_var: str, new_var: str) -> dict:
    """Rename one variable of `datasets/dataset_key` and rewrite every reference to it.
    Returns {updated: [{kind, key, count}]} (the dataset itself included)."""
    new_var = (new_var or "").strip()
    data = treemod.read_object(root, "datasets", dataset_key)
    ds_name = data.get("name")
    if not ds_name:
        raise RenameError("the dataset has no name: - save it first")
    old, new = _slug(old_var), _slug(new_var)
    if new is None:
        raise RenameError(f"invalid variable name {new_var!r}")
    if old == new and old_var == new_var:
        raise RenameError("nothing to rename - the new name is the same as the old one")
    names = [
        _slug(v.get("name")) for v in data.get("variables") or [] if isinstance(v, dict)
    ]
    if old not in names:
        raise RenameError(
            f"{ds_name} has no saved variable {old_var!r} - save the dataset first"
        )
    if new != old and new in names:
        raise RenameError(f"{ds_name} already has a variable {new_var!r}")
    ds = _slug(ds_name)

    def is_item(v: str) -> bool:  # DS.OLD or DS.OLD.ENTRY
        parts = _split(v)
        return len(parts) in (2, 3) and _slug(parts[0]) == ds and _slug(parts[1]) == old

    def with_var(v: str) -> str:
        parts = _split(v)
        return ".".join([parts[0], new_var, *parts[2:]])

    def scalar(k: str, v: str, ctx: dict) -> str | None:
        if k in _DOTTED_ITEM_FIELDS and is_item(v):
            return with_var(v)
        if k == "valuelist":
            parts = _split(v)
            if len(parts) == 2 and is_item(v):
                return with_var(v)
            if len(parts) == 1 and _slug(ctx["dataset"]) == ds and _slug(v) == old:
                return new_var
        return None

    def mapping(node: dict, ctx: dict) -> int:
        n = 0
        top = ctx.setdefault("_top", node) is node
        if top and ctx["kind"] == "datasets" and _slug(node.get("name")) == ds:
            for var in node.get("variables") or []:
                if isinstance(var, dict) and _slug(var.get("name")) == old:
                    var["name"] = new_var
                    n += 1
            n += _replace_in_list(node.get("keys"), lambda s: _slug(s) == old, new_var)
        if (
            top
            and ctx["kind"] == "valuelists"
            and _slug(node.get("dataset")) == ds
            and _slug(node.get("variable")) == old
        ):
            node["variable"] = new_var
            n += 1
        # An ARM analysis dataset: bare variable names scoped by its sibling `dataset:`.
        if (
            isinstance(node.get("dataset"), str)
            and _slug(node["dataset"]) == ds
            and "variables" in node
        ):
            n += _replace_in_list(node["variables"], lambda s: _slug(s) == old, new_var)
        src = node.get("source")
        if node.get("type") == "Predecessor" and isinstance(src, str) and is_item(src):
            node["source"] = with_var(src)
            n += 1
        return n

    return {"updated": _apply_everywhere(root, scalar, mapping)}


def rename_value(root: Path, valuelist_key: str, old_name: str, new_name: str) -> dict:
    """Rename one entry of `valuelists/valuelist_key` and rewrite every reference to it
    (`DATASET.VARIABLE.ENTRY`). Returns {updated: [{kind, key, count}]} (the value list
    included). The entry's derived OIDs change with it, as for any rename."""
    new_name = (new_name or "").strip()
    data = treemod.read_object(root, "valuelists", valuelist_key)
    old, new = _slug(old_name), _slug(new_name)
    if new is None or "." in new_name:
        raise RenameError(f"invalid name {new_name!r}")
    if old_name == new_name:
        raise RenameError("nothing to rename - the new name is the same as the old one")
    entries = [e for e in data.get("entries") or [] if isinstance(e, dict)]
    slugs = [_slug(e.get("name")) for e in entries]
    if slugs.count(old) != 1:
        raise RenameError(
            f"no saved value {old_name!r} - save first"
            if old not in slugs
            else f"{slugs.count(old)} values are named {old_name!r} - rename them in the form"
        )
    if new != old and new in slugs:
        raise RenameError(f"this value list already has {new_name!r}")
    owner = [_slug(data.get("dataset")), _slug(data.get("variable"))]

    def is_value(v: str) -> bool:
        parts = _split(v)
        return len(parts) == 3 and [_slug(p) for p in parts] == [*owner, old]

    def with_value(v: str) -> str:
        return ".".join([*_split(v)[:2], new_name])

    def scalar(k: str, v: str, ctx: dict) -> str | None:
        return with_value(v) if k in _DOTTED_ITEM_FIELDS and is_value(v) else None

    def mapping(node: dict, ctx: dict) -> int:
        n = 0
        top = ctx.setdefault("_top", node) is node
        if (
            top
            and ctx["kind"] == "valuelists"
            and [_slug(node.get("dataset")), _slug(node.get("variable"))] == owner
        ):
            for entry in node.get("entries") or []:
                if isinstance(entry, dict) and _slug(entry.get("name")) == old:
                    entry["name"] = new_name
                    n += 1
        src = node.get("source")
        if node.get("type") == "Predecessor" and isinstance(src, str) and is_value(src):
            node["source"] = with_value(src)
            n += 1
        return n

    return {"updated": _apply_everywhere(root, scalar, mapping)}


# Entries of the singleton files: what names one (models/*.py, linker.build_symbol_table).
#   documents  `document:` (a string; the dict form is a DocumentRef holding `ref:`),
#              a DocumentRef's `ref:`, documents.yaml `annotated_crf:`/`supplemental_docs:`
#   standards  `standard:`
# An external codelist's `ref:` (a local dictionary instance) is a plain string too, so
# `ref:` is only rewritten in a mapping that isn't an external_code_list block.
_ENTRY_KINDS = {"documents": "documents", "standards": "standards"}


def rename_entry(root: Path, kind: str, old_name: str, new_name: str) -> dict:
    """Rename one documents.yaml / standards.yaml entry and rewrite every reference.
    Returns {updated: [{kind, key, count}]} (the singleton file itself included)."""
    if kind not in _ENTRY_KINDS:
        raise RenameError(f"{kind} has no named entries to rename")
    new_name = (new_name or "").strip()
    old, new = _slug(old_name), _slug(new_name)
    if new is None:
        raise RenameError(f"invalid name {new_name!r}")
    if old_name == new_name:
        raise RenameError("nothing to rename - the new name is the same as the old one")
    data = treemod.read_object(root, kind, kind)
    entries = [e for e in data.get(_ENTRY_KINDS[kind]) or [] if isinstance(e, dict)]
    slugs = [_slug(e.get("name")) for e in entries]
    if slugs.count(old) == 0:
        raise RenameError(f"no saved {kind[:-1]} {old_name!r} - save first")
    if slugs.count(old) > 1:
        # Two same-named standards (e.g. two CT versions): which one isn't said.
        raise RenameError(
            f"{slugs.count(old)} {kind} are named {old_name!r} - rename them in the form"
        )
    if new != old and new in slugs:
        raise RenameError(f"a {kind[:-1]} named {new_name!r} already exists")

    field = "document" if kind == "documents" else "standard"

    before = [dict(e) for e in entries]
    renamed = before[slugs.index(old)]

    def scalar(k: str, v: str, ctx: dict) -> str | None:
        if k != field:
            return None
        if kind == "standards":  # a reference may add its publishing set or version
            if [s for s in standard_ref.matching(before, v) if s is renamed]:
                return standard_ref.renamed(renamed, v, new_name)
            return None
        return new_name if _slug(v) == old else None

    def mapping(node: dict, ctx: dict) -> int:
        n = 0
        top = ctx.setdefault("_top", node) is node
        if top and ctx["kind"] == kind:
            for e in node.get(_ENTRY_KINDS[kind]) or []:
                if isinstance(e, dict) and _slug(e.get("name")) == old:
                    e["name"] = new_name
                    n += 1
            if kind == "documents":
                for lst in ("annotated_crf", "supplemental_docs"):
                    n += _replace_in_list(
                        node.get(lst), lambda s: _slug(s) == old, new_name
                    )
        ref = node.get("ref")
        if (
            kind == "documents"
            and isinstance(ref, str)
            and "dictionary" not in node
            and _slug(ref) == old
        ):
            node["ref"] = new_name
            n += 1
        return n

    return {"updated": _apply_everywhere(root, scalar, mapping)}
