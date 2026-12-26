"""What a codelist's standard CT fills into its terms: the web term editor's rules
(renderCodelistTerms in editor-parts.js). `ref` is `standard_scaffold.codelist_reference`,
a term the dict as YAML spells it. Codes are case-sensitive; decodes are labels, matched
loosely.
"""

from __future__ import annotations


def _code(term: dict) -> str:
    return str(term.get("code") or "").strip()


def in_ct(ref: dict, code: str) -> bool:
    return any(t["code"] == code.strip() for t in ref["terms"])


def clashes(terms: list, row: int, code: str) -> bool:
    """Whether another term already has this code."""
    return bool(code.strip()) and any(
        i != row and isinstance(t, dict) and _code(t) == code.strip()
        for i, t in enumerate(terms)
    )


def with_decode(terms: list, row: int) -> bool:
    """False in a codelist of bare coded values, which must not be given a decode."""
    others = [
        t for i, t in enumerate(terms) if i != row and isinstance(t, dict) and _code(t)
    ]
    return not others or any("decode" in t for t in others)


def fill_code(term: dict, ref: dict, *, decode: bool) -> dict:
    """After the user entered a code: a standard one gets its decode and NCI code, any
    other is Extended and has no NCI code."""
    out = dict(term)
    code = _code(term)
    found = next((t for t in ref["terms"] if code and t["code"] == code), None)
    if found:
        if decode and found.get("decode"):
            out["decode"] = found["decode"]
        if found.get("nci_code"):
            out["nci_code"] = found["nci_code"]
        else:
            out.pop("nci_code", None)
        out.pop("extended", None)
    elif code:
        out.pop("nci_code", None)
        out["extended"] = True
    return out


def fill_decode(terms: list, row: int, ref: dict) -> dict:
    """After the user entered a standard decode: its code and NCI code, unless another
    term has that code already."""
    out = dict(terms[row])
    text = str(out.get("decode") or "").strip().lower()
    found = next(
        (
            t
            for t in ref["terms"]
            if text and str(t.get("decode") or "").strip().lower() == text
        ),
        None,
    )
    if found and not clashes(terms, row, found["code"]):
        out["code"] = found["code"]
        if found.get("nci_code"):
            out["nci_code"] = found["nci_code"]
        out.pop("extended", None)
    return out


def align(terms: list, ref: dict) -> tuple[list, int]:
    """The terms agreeing with the CT about NCI codes and Extended, and how many values
    that changes. Codes and decodes stay."""
    by_code = {t["code"]: t for t in ref["terms"]}
    out, changed = [], 0
    for term in terms:
        if not isinstance(term, dict) or not _code(term):
            out.append(term)
            continue
        new, found = dict(term), by_code.get(_code(term))
        if found:
            if not new.get("nci_code") and found.get("nci_code"):
                new["nci_code"] = found["nci_code"]
                changed += 1
            if new.pop("extended", None):
                changed += 1
        else:
            if new.pop("nci_code", None):
                changed += 1
            if not new.get("extended"):
                new["extended"] = True
                changed += 1
        out.append(new)
    return out, changed
