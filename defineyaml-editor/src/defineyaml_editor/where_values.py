"""The values a where-clause condition can test, per variable - backs the where clause
builder's value picker (UI.md "Where clauses").

For `DATASET.VARIABLE` (or a value-level `DATASET.VARIABLE.ENTRY`), in order:

1. the codelist the variable (or value-level item) references in this tree - a linked
   codelist's values are its source's decodes (core XMLYAML.md "Linked codelists");
2. else the CDISC CT codelist that an attached standard (IG) names for the variable,
   looked up in the standards folder's CT file - so a builder can suggest PARAMCD-style
   values before the codelist exists in the tree;
3. else nothing - free text. An external dictionary (MedDRA, ...) has no list either.

Best-effort like usages.py: reads raw YAML, so one invalid file elsewhere in the tree
doesn't blank the picker. Names match with core's slug functions, the way a build would.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from defineyaml import oid as oidmod
from defineyaml import tree as treemod
from defineyaml.io.yaml_io import LOAD_ERRORS

from . import standard_scaffold
from .cdisc import local_standards, standard_csv

_READ_ERRORS = (*LOAD_ERRORS, treemod.NotFoundError)


def _objects(root: Path, kind: str) -> list[tuple[str, dict]]:
    out = []
    for item in treemod.list_items(root, kind):
        try:
            data = treemod.read_object(root, kind, item["key"])
        except _READ_ERRORS:
            continue
        if isinstance(data, dict):
            out.append((item["key"], data))
    return out


def _slug(text) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        return oidmod.slugify(text)
    except ValueError:
        return None


def _find_codelist(root: Path, ref) -> dict | None:
    """The raw codelist a `codelist:` reference names (a name, or {oid: ...})."""
    codelists = _objects(root, "codelists")
    if isinstance(ref, dict) and ref.get("oid"):
        for _, cl in codelists:
            name = cl.get("name")
            if ref["oid"] in (cl.get("oid"), name and oidmod.codelist_oid(name)):
                return cl
        return None
    wanted = _slug(ref)
    return next((cl for _, cl in codelists if _slug(cl.get("name")) == wanted), None)


def _codelist_values(root: Path, cl: dict) -> dict:
    """{codelist, terms} for a tree codelist; external dictionaries have no terms."""
    info = {"name": cl.get("name"), "source": "tree"}
    if cl.get("external"):
        ext = cl["external"] or {}
        info["external"] = {
            "dictionary": ext.get("dictionary"),
            "version": ext.get("version"),
        }
        return {"codelist": info, "terms": []}
    terms = cl.get("terms") or []
    if cl.get("linked_to"):
        source = _find_codelist(root, cl["linked_to"])
        info["linked_to"] = cl["linked_to"]
        # A linked codelist's coded values are its source's decodes (one hop).
        terms = [
            {"code": t.get("decode"), "nci_code": t.get("nci_code")}
            for t in (source or {}).get("terms") or []
            if isinstance(t, dict) and t.get("decode") is not None
        ]
    return {
        "codelist": info,
        "terms": [
            {"code": str(t["code"]), "decode": t.get("decode")}
            for t in terms
            if isinstance(t, dict) and t.get("code") is not None
        ],
    }


def _standard_values(root: Path, dataset_key: str, variable: str) -> dict | None:
    """The CT codelist an attached IG names for this variable, from the CT file."""
    try:
        hints = standard_scaffold.dataset_standard_hints(root, dataset_key)
    except (
        treemod.NotFoundError,
        standard_csv.StandardCsvError,
        local_standards.LocalStandardsError,
        ValueError,
    ):
        return None
    hint = (hints.get("variables") or {}).get(variable.upper())
    if not hint:
        return None
    ccodes = [c for c in hint.get("codelist_ccode") or [] if c]
    names = [n for n in hint.get("codelist") or [] if n]
    for ccode, name in [(c, None) for c in ccodes] + [(None, n) for n in names]:
        try:
            ref = standard_scaffold.codelist_reference(root, name, ccode)
        except (standard_csv.StandardCsvError, local_standards.LocalStandardsError):
            continue
        if ref.get("found"):
            return {
                "codelist": {
                    "name": ref["value"],
                    "source": "standard",
                    "standard": ref.get("standard"),
                    "nci_code": ref.get("nci_code"),
                    "extensible": ref.get("extensible"),
                },
                "terms": [
                    {"code": t["code"], "decode": t.get("decode")} for t in ref["terms"]
                ],
            }
    return None


def _variable(dataset: dict, name: str) -> dict | None:
    wanted = _slug(name)
    return next(
        (
            v
            for v in dataset.get("variables") or []
            if isinstance(v, dict) and _slug(v.get("name")) == wanted
        ),
        None,
    )


def value_options(root: Path, variable_ref: str) -> dict:
    """What a condition on `variable_ref` can compare against - see the module doc.

    `{variable, found, type, length, codelist: {name, source, ...} | None, terms:
    [{code, decode}], message}`. `found` is whether the variable exists in the tree.
    """
    result: dict = {
        "variable": variable_ref,
        "found": False,
        "type": None,
        "length": None,
        "codelist": None,
        "terms": [],
        "message": None,
    }
    parts = [p.strip() for p in (variable_ref or "").split(".")]
    if len(parts) not in (2, 3) or not all(parts):
        result["message"] = "Give the variable as DATASET.VARIABLE"
        return result
    ds_slug = _slug(parts[0])
    found = next(
        (
            (key, ds)
            for key, ds in _objects(root, "datasets")
            if _slug(ds.get("name")) == ds_slug
        ),
        None,
    )
    if found is None:
        result["message"] = f"No dataset {parts[0]} in this tree"
        return result
    ds_key, dataset = found
    var = _variable(dataset, parts[1])
    if var is None:
        result["message"] = f"{parts[0]} has no variable {parts[1]}"
        return result
    if isinstance(var.get("same_as"), str) and var["same_as"].count(".") == 1:
        # An alias ItemRef shares its target's ItemDef - and so its codelist.
        return {**value_options(root, var["same_as"]), "variable": variable_ref}
    item = var
    if len(parts) == 3:
        entry_slug = _slug(parts[2])
        for _, vl in _objects(root, "valuelists"):
            if _slug(vl.get("dataset")) == ds_slug and _slug(
                vl.get("variable")
            ) == _slug(parts[1]):
                for e in vl.get("entries") or []:
                    if isinstance(e, dict) and _slug(e.get("name")) == entry_slug:
                        item = {
                            **var,
                            **{
                                k: v
                                for k, v in (e.get("item") or {}).items()
                                if v is not None
                            },
                        }
                        if not (e.get("item") or {}).get("codelist"):
                            item["codelist"] = var.get("codelist")
    result.update(found=True, type=item.get("type"), length=item.get("length"))
    if item.get("codelist") is not None:
        cl = _find_codelist(root, item["codelist"])
        if cl is not None:
            result.update(_codelist_values(root, cl))
            if result["codelist"].get("external"):
                result["message"] = (
                    f"{cl.get('name')} is an external dictionary "
                    f"({result['codelist']['external'].get('dictionary')}) - type values"
                )
            return result
        result["message"] = f"Codelist {item['codelist']!r} is not in this tree"
    standard = _standard_values(root, ds_key, parts[1])
    if standard is not None:
        result.update(standard)
        result["message"] = (
            f"No codelist on {parts[0]}.{parts[1]}; values from "
            f"{standard['codelist'].get('standard') or 'CT'} {standard['codelist']['name']}"
        )
        return result
    if result["message"] is None:
        result["message"] = f"{parts[0]}.{parts[1]} has no codelist - type values"
    return result


_WORDS = {
    "EQ": "=",
    "NE": "\u2260",
    "LT": "<",
    "LE": "\u2264",
    "GT": ">",
    "GE": "\u2265",
    "IN": "in",
    "NOTIN": "not in",
}
_ORDERING = ("LT", "LE", "GT", "GE")


def comparator_note(comparator, type_: str | None, terms: list) -> str:
    """An ordering comparator on coded text is almost never what was meant."""
    if comparator in _ORDERING and type_ == "text" and terms:
        return f"{comparator} on coded text compares spellings, not order."
    return ""


def clause_preview(conditions: list, decodes: Callable[[str], dict]) -> str:
    """The clause read back in plain words, as the web editor's where-builder does.
    `decodes(variable)` is {code: decode} of what that variable can be."""
    parts = []
    for c in conditions:
        if not isinstance(c, dict):
            continue
        variable, comparator = str(c.get("variable") or ""), c.get("comparator")
        known = decodes(variable) if variable else {}
        values = c.get("values")
        values = [str(v) for v in values] if isinstance(values, list) else []
        shown = [f'"{v}" ({known[v]})' if known.get(v) else f'"{v}"' for v in values]
        if comparator in ("IN", "NOTIN"):
            text = f"({', '.join(shown) or '?'})"
        else:
            text = shown[0] if shown else "?"
        word = _WORDS.get(comparator, comparator or "?")
        parts.append(f"{variable or '?'} {word} {text}")
    if not parts:
        return "No conditions yet - the clause matches nothing until one is added."
    return "Applies when " + "  AND  ".join(parts)
