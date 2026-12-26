"""The amber notes of the web editor on single values: nothing that stops a save. No GUI;
the standard's codelist check is the caller's (it needs the tree's standards).
"""

from __future__ import annotations

import re
from typing import Any

from defineyaml import ct

from .document import lookup

_LABEL_LIMIT = 40  # xpt v5


def name_problems(value: Any) -> str:
    """A variable name against SAS v5 transport and CDISC habits."""
    name = str(value or "").strip()
    if not name:
        return ""
    if name.startswith("--"):
        return "Starts with --: replace the domain-prefix placeholder with the domain."
    found = []
    if len(name) > 8:
        found.append(f"{len(name)} characters, over the 8 of SAS v5 transport")
    if re.search("[a-z]", name):
        found.append("has lowercase letters; CDISC names are uppercase")
    if not re.match("[A-Za-z_]", name):
        found.append("must start with a letter or underscore")
    if re.search("[^A-Za-z0-9_]", name):
        found.append("has characters other than letters, digits and underscore")
    return "; ".join(found)


def _off_list(what: str, value: Any, allowed) -> str:
    if value and value not in allowed:
        return f'"{value}" is not a Define-XML {what}.'
    return ""


def _joined(parent: dict) -> list[str]:
    """The datasets a where clause, value list entry or analysis result brings
    together: more than one needs a join comment."""
    where = parent.get("conditions") or parent.get("where")
    if isinstance(where, dict):  # any: of several
        where = [r for b in where.get("any") or [] if isinstance(b, list) for r in b]
    rows = where if isinstance(where, list) else []
    names = [str(r.get("variable") or "") for r in rows if isinstance(r, dict)]
    found = {n.split(".")[0] for n in names if "." in n}
    datasets = parent.get("datasets") or []
    found |= {
        str(d["dataset"]) for d in datasets if isinstance(d, dict) and d.get("dataset")
    }
    return sorted(found)


def caution(kind: str, data: dict, path: tuple, refs) -> str:
    """What to say beside the value at `path` of one object; "" for nothing."""
    if not path or not isinstance(path[-1], str):
        return ""
    key, parent_path = path[-1], path[:-1]
    parent = lookup(data, parent_path) if parent_path else data
    if not isinstance(parent, dict):
        return ""
    value = parent.get(key)
    variable = (
        kind == "datasets" and len(path) == 3 and path[0] == "variables"
    ) or parent_path[-1:] == ("item",)

    if key == "label" and (variable or (kind == "datasets" and len(path) == 1)):
        if isinstance(value, str) and len(value) > _LABEL_LIMIT:
            return f"{len(value)} characters, over the {_LABEL_LIMIT} of xpt v5."
    elif variable and key in ("name", "sas_field_name"):
        return name_problems(value)
    elif variable and key == "type":
        return _off_list("2.1 data type", value, ct.DEFINE_DATA_TYPES)
    elif kind == "datasets" and path == ("class",):
        custom = data.get("is_non_standard") and data.get("purpose") == "Analysis"
        if not value and not custom:
            return "Required for an SDTM, SEND or ADaM dataset."
        return _off_list("dataset class", value, ct.ITEM_GROUP_CLASSES)
    elif kind == "datasets" and path == ("keys",):
        rows = data.get("variables") or []
        names = {r.get("name") for r in rows if isinstance(r, dict)}
        keys = value if isinstance(value, list) else []
        missing = [str(k) for k in keys if k not in names]
        if missing:
            return f"Not variables of this dataset: {', '.join(missing)}."
    elif kind == "codelists" and path == ("sas_format_name",):
        if value and data.get("type", "text") == "text" and str(value)[:1] != "$":
            return "A text codelist's SAS format starts with $."
    elif kind == "standards" and key == "name":
        if value and parent.get("type") == "CT" and value != "CDISC/NCI":
            return "A CT standard is normally named CDISC/NCI."
        return _off_list("standard name", value, ct.STANDARD_NAMES)
    elif kind == "standards" and key == "publishing_set":
        if not value and parent.get("type") == "CT":
            return "A CT standard normally names its publishing set."
        return _off_list("publishing set", value, ct.STANDARD_PUBLISHING_SETS)
    elif key == "data_source" and "origin" in parent_path:
        cites = parent.get("document") or parent.get("documents")
        person = value in ("Investigator", "Subject")
        if parent.get("type") == "Collected" and person and not cites:
            return "A Collected origin from the Investigator or Subject should cite its CRF page."
    elif kind == "valuelists" and path == ("variable",):
        ds = str(data.get("dataset") or "")
        known = refs.names("variables", dataset=ds)
        if value and known and str(value) not in known:
            return f"{ds} has no saved variable {value}."
    elif kind == "analysis_results" and key == "variables" and "dataset" in parent:
        ds = str(parent.get("dataset") or "")
        known = refs.names("variables", dataset=ds)
        names = value if isinstance(value, list) else []
        missing = [n for n in names if isinstance(n, str) and known and n not in known]
        if missing:
            return f"Not variables of {ds}: {', '.join(missing)}."
    elif key == "same_as" and isinstance(value, str):
        if refs.names("items") and refs.resolve("items", value) is None:
            return f"{value} is not a saved variable (DATASET.VARIABLE)."
    elif key == ("join_comment" if "datasets" in parent else "comment") and not value:
        used = _joined(parent)
        if len(used) > 1:
            return (
                f"This uses {len(used)} datasets ({', '.join(used)}): add a comment "
                "saying how they are joined."
            )
    return ""
