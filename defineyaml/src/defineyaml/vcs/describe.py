"""What changed between two versions of a tree file, in words, and the commit message
that says so. Semantic: it compares the data, so re-indenting is not a change."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from io import StringIO
from pathlib import PurePosixPath
from typing import Any, Literal

from .. import tree
from ..io import yaml_io

What = Literal["added", "removed", "changed", "moved"]

_MORE_IDENTITY = ("variable", "dataset", "document", "id")
_SHORT = 200
_SUBJECT = 72
_BODY_LINES = 20


@dataclass(frozen=True)
class Change:
    where: str  # "variables AGE", "terms F", "label"; "" for the whole file
    what: What
    old: str = ""  # short text, "" when absent
    new: str = ""


def _clip(text: str, length: int = _SHORT) -> str:
    return text if len(text) <= length else text[: length - 1] + "…"


def _line(text: Any) -> str:
    return " ".join(str(text).split())


def _render(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}: {_render(v)}" for k, v in value.items())
    if isinstance(value, list):
        return "[" + ", ".join(_render(v) for v in value) + "]"
    return "" if value is None else str(value)


def _short(value: Any) -> str:
    return _clip(_line(_render(value)))


def _identity(item: Any) -> str | None:
    found = tree._identity(item)
    if found is None and isinstance(item, dict):
        found = next(((k, item[k]) for k in _MORE_IDENTITY if k in item), None)
    return None if found is None else _line(found[1])


def _keyed(items: list) -> dict[tuple[str, int], Any]:
    """List items by identity; repeated names are told apart by occurrence."""
    seen: dict[str, int] = {}
    keyed = {}
    for item in items:
        name = _identity(item)
        seen[name] = seen.get(name, 0) + 1
        keyed[name, seen[name]] = item
    return keyed


def _join(where: str, part: str) -> str:
    return f"{where} > {part}" if where else part


def _diff(old: Any, new: Any, where: str, key: str, found: list[Change]) -> None:
    if old == new:
        return
    if isinstance(old, dict) and isinstance(new, dict):
        for k in [*old, *(k for k in new if k not in old)]:
            here = _join(where, str(k))
            if k not in new:
                found.append(Change(here, "removed", _short(old[k])))
            elif k not in old:
                found.append(Change(here, "added", new=_short(new[k])))
            else:
                _diff(old[k], new[k], here, str(k), found)
    elif isinstance(old, list) and isinstance(new, list):
        _diff_list(old, new, where, key, found)
    else:
        found.append(Change(where, "changed", _short(old), _short(new)))


def _diff_list(old: list, new: list, where: str, key: str, found: list) -> None:
    items = [*old, *new]
    if all(_identity(x) is not None for x in items):
        before, after = _keyed(old), _keyed(new)

        def name(k):
            return k[0] if k[1] == 1 else f"{k[0]} #{k[1]}"

    elif all(isinstance(x, dict) for x in items):
        # nothing to know them by: drop the unchanged ones, pair the rest in order
        rest_old, rest_new = list(old), []
        for item in new:
            if item in rest_old:
                rest_old.remove(item)
            else:
                rest_new.append(item)
        before = dict(enumerate(rest_old, 1))
        after = dict(enumerate(rest_new, 1))
        name = str
        if not before and not after:
            found.append(Change(where or key, "moved", _short(old), _short(new)))
            return
    elif sorted(map(repr, old)) == sorted(map(repr, new)):
        found.append(Change(where, "moved", _short(old), _short(new)))
        return
    else:  # values, keys, names
        found.append(Change(where, "changed", _short(old), _short(new)))
        return

    # "variables AGE", not "variables > AGE"
    for k in [*before, *(k for k in after if k not in before)]:
        here = f"{where} {name(k)}".strip()
        if k not in after:
            found.append(Change(here, "removed", _short(before[k])))
        elif k not in before:
            found.append(Change(here, "added", new=_short(after[k])))
        else:
            _diff(before[k], after[k], here, key, found)
    was = [k for k in before if k in after]
    now = [k for k in after if k in before]
    if was != now:
        found.append(
            Change(
                where or key,
                "moved",
                _short([name(k) for k in was]),
                _short([name(k) for k in now]),
            )
        )


def _data(text: str) -> Any:
    return tree._plain(yaml_io.load(StringIO(text)))


def changes(old: str | None, new: str | None) -> list[Change]:
    """What happened to one file. None means it doesn't exist on that side."""
    # git and svn may convert line endings on checkout; that is no edit
    old, new = (text and text.replace("\r\n", "\n") for text in (old, new))
    if old == new:
        return []
    try:
        if old is None:
            return [Change("", "added", new=_short(_data(new)))]
        if new is None:
            return [Change("", "removed", _short(_data(old)))]
        before, after = _data(old), _data(new)
        found: list[Change] = []
        _diff(before, after, "", "", found)
    except Exception:  # noqa: BLE001 - never raises: any file must be describable
        what: What = "added" if old is None else "removed" if new is None else "changed"
        return [Change("", what, _clip(_line(old or "")), _clip(_line(new or "")))]
    if not found:
        return [Change("comments or layout", "changed")]
    return found


# -- commit messages ------------------------------------------------------------------


def _version() -> str:
    try:
        from .._version import __version__
    except ImportError:  # a checkout that was never built
        return "unknown"
    return __version__


def trailers(user: str) -> str:
    name = _line(re.sub(r"<[^<>]*>|\S+@\S+", "", user)) or "unknown"
    return f"Edited-by: {name}\nMade-with: DefineYAML {_version()}"


def _object(path: str) -> tuple[str, str]:
    """`("dataset", "ADSL")` for datasets/ADSL.yaml."""
    pure = PurePosixPath(path)
    name = str(pure.with_suffix("")) if pure.suffix in (".yaml", ".yml") else path
    for kind, spec in tree.KIND_SPECS.items():
        if spec.singleton and path == spec.filename:
            return kind, ""
        if not spec.singleton and name.startswith(f"{spec.subdir}/"):
            label = spec.label.lower().removesuffix("s")
            return label, _line(name[len(spec.subdir) + 1 :])
    return "file", _line(path)


def _named(path: str) -> str:
    return _line(" ".join(_object(path)))


def _whole(changed: list[Change]) -> str:
    if len(changed) == 1 and changed[0].where == "":
        return changed[0].what
    return "changed"


def _parts(changed: list[Change]) -> str:
    """ "label, variables AGE, SEX" from the changes' top levels."""
    groups: dict[str, list[str]] = {}
    for change in changed:
        top = change.where.split(" > ")[0]
        key, _, item = top.partition(" ")
        if top == "comments or layout":
            key, item = top, ""
        if key:
            items = groups.setdefault(key, [])
            if item and item not in items:
                items.append(item)
    return ", ".join(
        f"{key} {', '.join(items)}" if items else key for key, items in groups.items()
    )


def _listed(head: str, items: list[str]) -> str:
    """`head` and as many `items` as the subject has room for."""
    for count in range(len(items), 0, -1):
        rest = len(items) - count
        more = f" and {rest} more" if rest else ""
        text = f"{head}{', '.join(items[:count])}{more}"
        if len(text) <= _SUBJECT:
            return text
    more = f" and {len(items) - 1} more" if len(items) > 1 else ""
    return _clip(f"{head}{items[0]}", _SUBJECT - len(more)) + more


def _rename(found: dict[str, list[Change]]) -> tuple[str, str] | None:
    """(old path, new path) if one object went and a very similar one appeared."""
    gone = [p for p, c in found.items() if _whole(c) == "removed"]
    came = [p for p, c in found.items() if _whole(c) == "added"]
    if len(gone) != 1 or len(came) != 1 or _object(gone[0])[0] != _object(came[0])[0]:
        return None
    old, new = found[gone[0]][0].old, found[came[0]][0].new
    alike = SequenceMatcher(None, old, new, autojunk=False).ratio() > 0.6
    return (gone[0], came[0]) if alike else None


def _subject(found: dict[str, list[Change]]) -> str:
    if not found:
        return "Save the define tree"
    files = f" ({len(found)} files)" if len(found) > 1 else ""
    rename = _rename(found)
    if rename:
        kind, old = _object(rename[0])
        text = f"Rename {kind} {old} to {_object(rename[1])[1]}"
        return _clip(text, _SUBJECT - len(files)) + files
    kinds = {_whole(c) for c in found.values()}
    if kinds == {"added"} and any(
        path == tree.KIND_SPECS["study"].filename for path in found
    ):  # a new or imported tree, not a list of 150 names
        return f"Add the define tree ({len(found)} files)"
    verb = {"added": "Add", "removed": "Delete"}.get(
        kinds.pop() if len(kinds) == 1 else "", "Edit"
    )
    if len(found) == 1:
        ((path, changed),) = found.items()
        head = f"{verb} {_named(path)}"
        parts = _parts(changed)
        if not parts:
            return _clip(head, _SUBJECT)
        head += ": "
        return _listed(head, parts.split(", "))
    return _listed(f"{verb} ", [_named(path) for path in found])


def _bullet(path: str, changed: list[Change]) -> str:
    if _whole(changed) != "changed" and changed[0].where == "":
        return f"- {_named(path)}: {changed[0].what}"
    said = []
    for c in changed:
        detail = f" ({c.old} -> {c.new})" if c.what == "changed" and c.old else ""
        said.append(f"{_line(c.where) or 'content'} {c.what}{_clip(detail, 60)}")
    return _clip(f"- {_named(path)}: {'; '.join(said) or 'changed'}")


def message(
    changes_by_path: dict[str, list[Change]],
    action: str | None = None,
    user: str = "",
) -> str:
    """A commit message: subject, a bullet per object, and who and what made it."""
    found = {p: c for p, c in changes_by_path.items() if c}
    if action and action.strip():
        files = f" ({len(found)} files)" if len(found) > 1 else ""
        subject = _clip(_line(action), _SUBJECT - len(files)) + files
    else:
        subject = _subject(found)
    bullets = [_bullet(path, changed) for path, changed in found.items()]
    if len(bullets) > _BODY_LINES:
        rest = len(bullets) - _BODY_LINES
        bullets = [*bullets[:_BODY_LINES], f"and {rest} more"]
    body = "\n".join(bullets)
    return "\n\n".join(filter(None, [subject, body, trailers(user)]))
