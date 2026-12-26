"""How a `standard:` reference names an entry of standards.yaml (XMLYAML.md §4).

Names may repeat (SDTM and ADaM terminology are both `CDISC/NCI`), so a reference can add
the publishing set and/or the version: `CDISC/NCI ADaM`, `CDISC/NCI SDTM 2015-12-18`,
`SDTMIG 3.2`. An entry is a StandardDef, or its raw dict (the editor, the importer).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .oid import slugify


def _get(std: Any, key: str) -> str:
    value = std.get(key) if isinstance(std, dict) else getattr(std, key)
    return "" if value is None else str(value)


def forms(std: Any, name: str | None = None) -> list[str]:
    """Every way to write a reference to `std`, shortest first."""
    name = _get(std, "name") if name is None else name
    if not name:
        return []
    pub, version = _get(std, "publishing_set"), _get(std, "version")
    tails = [(), (pub,), (version,), (pub, version)]
    return list(dict.fromkeys(" ".join(filter(None, (name, *t))) for t in tails))


def _slug(text: str) -> str | None:
    try:
        return slugify(text)
    except ValueError:
        return None


def matching(standards: Sequence[Any], ref: str) -> list[Any]:
    """The entries `ref` can mean: one = resolved, several = ambiguous. An entry's plain
    name wins over another's longer form."""
    want = _slug(ref)
    if want is None:
        return []
    named = [s for s in standards if _slug(_get(s, "name")) == want]
    return named or [s for s in standards if want in map(_slug, forms(s))]


def shortest(standards: Sequence[Any], std: Any) -> str | None:
    """The shortest reference meaning only `std`, or None (then only `{oid: ...}` does)."""
    for form in forms(std):
        found = matching(standards, form)
        if len(found) == 1 and found[0] is std:
            return form
    return None


def renamed(std: Any, ref: str, new_name: str) -> str:
    """`ref`, a reference to `std`, once `std` is called `new_name`."""
    pairs = zip(forms(std), forms(std, new_name), strict=True)
    return next((new for old, new in pairs if _slug(old) == _slug(ref)), new_name)
