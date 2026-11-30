"""Linked codelists in the editor: status, candidate sources, a link preview, and the
link / unlink writes. The model and derivation are core's (`EnumeratedCodeList.linked_to`,
`derive_linked_terms`; XMLYAML.md "Linked codelists") - this only reads raw files
tolerantly, like usages.py, so one broken codelist doesn't blank the panel for the rest.

Pairs are found three ways, none needing CT: values (the target's codes already equal the
source's decodes - a sponsor TRT01P/TRT01PN), NCI term codes (a CDISC TEST/TESTCD pair
shares one C-code per term), and names (X with XCD or XN).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import ValidationError

from defineyaml import oid as oidmod
from defineyaml import tree as treemod
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml.models import EnumeratedCodeList, derive_linked_terms, parse_codelist

_PAIR_SUFFIXES = ("CD", "N")


class LinkError(ValueError):
    pass


def _slug(text: Any) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        return oidmod.slugify(text)
    except ValueError:
        return None


def _all(root: Path) -> list[tuple[str, dict]]:
    out = []
    for item in treemod.list_items(root, "codelists"):
        try:
            data = treemod.read_object(root, "codelists", item["key"])
        except (treemod.NotFoundError, *LOAD_ERRORS):
            continue
        if isinstance(data, dict):
            out.append((item["key"], data))
    return out


def _read(root: Path, key: str) -> dict:
    try:
        data = treemod.read_object(root, "codelists", key)
    except treemod.NotFoundError as exc:
        raise LinkError(str(exc)) from exc
    if not isinstance(data, dict):
        raise LinkError(f"codelists/{key} is not a mapping")
    return data


def _is_source(data: dict) -> bool:
    """Can other codelists link to this one: enumerated, not itself linked, decoded."""
    terms = data.get("terms") or []
    return (
        "external" not in data
        and not data.get("linked_to")
        and bool(terms)
        and all(isinstance(t, dict) and t.get("decode") is not None for t in terms)
    )


def find_by_name(root: Path, name: str) -> tuple[str, dict] | None:
    want = _slug(name)
    return next(((k, d) for k, d in _all(root) if _slug(d.get("name")) == want), None)


def _derived(source: dict) -> list[dict]:
    model = parse_codelist(source)
    if not isinstance(model, EnumeratedCodeList):
        raise LinkError("the source is an external dictionary")
    return [
        t.model_dump(exclude_none=True, exclude_defaults=True)
        for t in derive_linked_terms(model)
    ]


def status(root: Path, key: str) -> dict:
    """What the editor shows for one codelist: its source and derived terms when it is
    linked (or why the link is broken), and which codelists link to it."""
    data = _read(root, key)
    me = _slug(data.get("name"))
    linked_from = [
        {"key": k, "name": d.get("name")}
        for k, d in _all(root)
        if k != key and me and _slug(d.get("linked_to")) == me
    ]
    out: dict[str, Any] = {"linked_to": None, "linked_from": linked_from}
    target = data.get("linked_to")
    if not target:
        return out
    found = find_by_name(root, target)
    if found is None:
        out["linked_to"] = {"name": target, "error": "no codelist with that name"}
        return out
    skey, sdata = found
    info: dict[str, Any] = {
        "key": skey,
        "name": sdata.get("name"),
        "label": sdata.get("label"),
    }
    if not _is_source(sdata):
        info["error"] = (
            "the source is itself linked"
            if sdata.get("linked_to")
            else "the source has no decodes to derive values from"
        )
    else:
        try:
            info["terms"] = _derived(sdata)
        except (ValidationError, LinkError) as exc:
            info["error"] = str(exc)
    out["linked_to"] = info
    return out


def _codes(data: dict) -> list[dict]:
    return [t for t in data.get("terms") or [] if isinstance(t, dict)]


def candidates(root: Path, key: str) -> dict:
    """Every codelist this one could link to, best matches first. A score of 0 is still
    listed - a brand-new sponsor list may have nothing to match on yet."""
    data = _read(root, key)
    name = _slug(data.get("name")) or ""
    codes = {str(t.get("code")).strip() for t in _codes(data) if t.get("code")}
    ncis = {t.get("nci_code") for t in _codes(data) if t.get("nci_code")}
    out = []
    for k, d in _all(root):
        if k == key or not _is_source(d):
            continue
        terms = _codes(d)
        decodes = {str(t.get("decode")).strip() for t in terms}
        value_hits = len(codes & decodes)
        nci_hits = len(ncis & {t.get("nci_code") for t in terms if t.get("nci_code")})
        sname = _slug(d.get("name")) or ""
        name_pair = bool(name) and any(sname == name + s for s in _PAIR_SUFFIXES)
        out.append(
            {
                "key": k,
                "name": d.get("name"),
                "label": d.get("label"),
                "term_count": len(terms),
                "value_matches": value_hits,
                "nci_matches": nci_hits,
                "name_pair": name_pair,
                "score": (1000 if name_pair else 0) + max(value_hits, nci_hits),
            }
        )
    out.sort(key=lambda c: (-c["score"], str(c["name"] or "")))
    return {"term_count": len(codes), "candidates": out}


def preview(root: Path, key: str, source_key: str) -> dict:
    """Row-by-row: what this codelist's values become once linked, against what it has
    now. A current term is matched to a source term by value, else by NCI code; an NCI
    match with a different value is `adoptable` - linking can first copy this codelist's
    value into the source's decode (the CDISC TESTCD decode -> TEST value alignment)."""
    target = _read(root, key)
    source = _read(root, source_key)
    dependents = status(root, key)["linked_from"]
    if dependents:
        names = ", ".join(str(d["name"]) for d in dependents)
        raise LinkError(
            f"{names} take their values from this codelist's decodes - "
            "unlink them first (a link source can't itself be linked)"
        )
    if not _is_source(source):
        raise LinkError(
            f"{source.get('name')} can't be a link source: it needs decodes "
            "on every term and can't itself be linked or external"
        )
    current = _codes(target)
    by_value = {str(t.get("code")).strip(): t for t in current if t.get("code")}
    by_nci = {t["nci_code"]: t for t in current if t.get("nci_code")}
    used: set[int] = set()
    rows = []
    for st in _codes(source):
        value = str(st.get("decode")).strip()
        mine = by_value.get(value)
        state = "same"
        if mine is None and st.get("nci_code") in by_nci:
            mine, state = by_nci[st["nci_code"]], "adoptable"
        elif mine is None:
            state = "new"
        if mine is not None:
            used.add(id(mine))
        rows.append(
            {
                "source_code": st.get("code"),
                "value": st.get("decode"),
                "current": mine.get("code") if mine else None,
                "nci_code": st.get("nci_code"),
                "state": state,
            }
        )
    dropped = [t.get("code") for t in current if id(t) not in used]
    return {
        "source": {"key": source_key, "name": source.get("name")},
        "rows": rows,
        "dropped": dropped,
        "adoptable": sum(r["state"] == "adoptable" for r in rows),
    }


def link(root: Path, key: str, source_key: str, adopt: bool = False) -> dict:
    """Make `key` derive its terms from `source_key`'s decodes. With `adopt`, first set
    each adoptable source decode to this codelist's current value (matched by NCI code),
    so linking a CT-scaffolded TEST to its TESTCD keeps TEST's submission values. Both
    files are validated before either is written."""
    pv = preview(root, key, source_key)
    target = _read(root, key)
    source = _read(root, source_key)
    adopted = 0
    if adopt and pv["adoptable"]:
        new_value = {
            r["nci_code"]: r["current"] for r in pv["rows"] if r["state"] == "adoptable"
        }
        for t in _codes(source):
            if t.get("nci_code") in new_value:
                t["decode"] = new_value[t["nci_code"]]
                adopted += 1
    linked = {k: v for k, v in target.items() if k != "terms"}
    linked["linked_to"] = source.get("name")
    try:
        treemod.validate("codelists", source)
        treemod.validate("codelists", linked)
        # Validated as it will build: duplicate decodes become duplicate codes here.
        derived = {**linked, "terms": _derived(source)}
        derived.pop("linked_to")
        treemod.validate("codelists", derived)
    except ValidationError as exc:
        raise LinkError(_first_error(exc)) from exc
    if adopted:
        treemod.save_object(root, "codelists", source_key, source)
    treemod.save_object(root, "codelists", key, linked)
    return {"ok": True, "adopted": adopted, "dropped": pv["dropped"]}


def unlink(root: Path, key: str) -> dict:
    """Write the derived terms into the codelist and drop `linked_to:` - it keeps the
    values it had, and is edited on its own from now on."""
    st = status(root, key)
    info = st["linked_to"]
    if info is None:
        raise LinkError("this codelist isn't linked")
    if "terms" not in info:
        raise LinkError(
            f"can't unlink: {info.get('error')} - set its terms by hand "
            "(remove linked_to: in the JSON view)"
        )
    data = _read(root, key)
    data.pop("linked_to", None)
    data["terms"] = info["terms"]
    try:
        treemod.save_object(root, "codelists", key, data)
    except ValidationError as exc:
        raise LinkError(_first_error(exc)) from exc
    return {"ok": True, "terms": len(info["terms"])}


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    return str(err.get("msg") or exc)
