"""Text <-> value conversion for one field, as typed into a widget or cell. No GUI."""

from __future__ import annotations

from typing import Any

from .document import MISSING, yaml_text
from .schema import FieldSpec, describe


def ref_text(value: Any) -> str:
    """A reference as typed: its name, or `oid:LITERAL` for {oid: ...}."""
    if isinstance(value, dict) and set(value) == {"oid"}:
        return f"oid:{value['oid']}"
    return "" if value is None or value is MISSING else str(value)


def parse_ref(text: str) -> Any:
    text = text.strip()
    if text.startswith("oid:"):
        return {"oid": text[4:].strip()}
    return text or None


def list_is_plain(value: Any, separator: str) -> bool:
    """Whether a list survives being joined with `separator` and split again."""
    return isinstance(value, list) and all(
        (isinstance(v, str) and v and v == v.strip() and separator not in v)
        or (isinstance(v, dict) and set(v) == {"oid"})
        for v in value
    )


def summary(spec: FieldSpec, value: Any) -> str:
    """A nested value in one table cell."""
    if value is MISSING or value is None:
        return ""
    if spec.kind in ("list", "one_or_many", "object"):
        items = value if isinstance(value, list) else [value]
        return "  +  ".join(_item_summary(spec, item) for item in items)
    return " ".join(yaml_text(value).split())


def _item_summary(spec: FieldSpec, item: Any) -> str:
    if not isinstance(item, dict) or spec.model is None:
        return str(item)
    bits = [
        ref_text(item[s.name])
        if s.kind in ("ref", "text", "multiline", "enum", "int")
        else summary(s, item[s.name])
        for s in describe(spec.model)
        if s.name in item
    ]
    return " · ".join(" ".join(b.split()) for b in bits if b)


def display(spec: FieldSpec, value: Any, *, separator: str = ", ") -> str:
    """The text of a value in a cell or line edit."""
    if value is MISSING or value is None:
        return ""
    if spec.kind in ("ref", "where"):
        if isinstance(value, (str, dict)):
            return (
                ref_text(value)
                if spec.kind == "ref" or _is_ref(value)
                else summary(spec, value)
            )
        return summary(spec, value)
    if spec.kind in ("strlist", "reflist") and list_is_plain(
        value, separator.strip() or "\n"
    ):
        return separator.join(ref_text(v) for v in value)
    if isinstance(value, (dict, list)):
        return summary(spec, value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _is_ref(value: Any) -> bool:
    return isinstance(value, str) or (isinstance(value, dict) and set(value) == {"oid"})


def text_editable(spec: FieldSpec, value: Any, *, separator: str = ", ") -> bool:
    """Whether a one-line editor can hold this value without altering it."""
    if spec.kind in ("list", "object", "one_or_many", "yaml", "bool"):
        return False
    if value is MISSING or value is None:
        return True
    if spec.kind == "where":
        return _is_ref(value)
    if spec.kind in ("strlist", "reflist"):
        return list_is_plain(value, separator.strip() or "\n")
    if spec.kind == "ref":
        return _is_ref(value)
    return not isinstance(value, (dict, list)) and "\n" not in str(value)


def parse(spec: FieldSpec, text: str, *, separator: str = ",") -> Any:
    """What typed text stands for. A value of the wrong type is kept as text, so
    validation can say what is wrong with it."""
    if spec.kind in ("ref", "where"):
        return parse_ref(text)
    if spec.kind in ("strlist", "reflist"):
        parts = [p.strip() for p in text.split(separator)]
        if spec.kind == "reflist":
            return [parse_ref(p) for p in parts if p]
        return [p for p in parts if p]
    if spec.kind in ("int", "number"):
        stripped = text.strip()
        for number in (int, float)[: 1 if spec.kind == "int" else 2]:
            try:
                return number(stripped)
            except ValueError:
                pass
        return stripped or None
    if spec.kind == "bool":
        low = text.strip().lower()
        if low in ("true", "yes", "y", "1", "x"):
            return True
        if low in ("false", "no", "n", "0", ""):
            return False
        return text
    return text if text != "" else None
