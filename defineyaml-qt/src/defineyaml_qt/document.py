"""One open object of a tree, without any GUI: what is on disk, what is being edited,
whether they differ, validation errors by field path and a file fingerprint.

A path is a tuple of mapping keys and list indexes, e.g. ("variables", 3, "label").
`MISSING` means "no such key"; setting it removes the key.
"""

from __future__ import annotations

import copy
import hashlib
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from defineyaml import tree
from defineyaml.io import yaml_io

FieldPath = tuple[str | int, ...]


class _Missing:
    def __repr__(self) -> str:
        return "MISSING"

    def __deepcopy__(self, memo) -> _Missing:
        return self


MISSING: Any = _Missing()
_EMPTY = (None, "", [], {})


class ChangedOnDiskError(Exception):
    """The file is no longer what was opened; saving would discard someone's work."""


def lookup(data: Any, path: FieldPath) -> Any:
    for part in path:
        if (
            isinstance(data, dict)
            and part in data
            or (
                isinstance(data, list)
                and isinstance(part, int)
                and 0 <= part < len(data)
            )
        ):
            data = data[part]
        else:
            return MISSING
    return data


def same(a: Any, b: Any) -> bool:
    """Equality that doesn't take 1 for True or 1.0 for 1."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(v, b[k]) for k, v in a.items())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return type(a) is type(b) and a == b


def fingerprint(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


class Document:
    def __init__(self, root: Path, kind: str, key: str, data: Any, *, is_new=False):
        self.root, self.kind, self.key = root, kind, key
        self.data = data
        self.loaded = {} if is_new else copy.deepcopy(data)
        self.is_new = is_new
        self.fingerprint = None if is_new else fingerprint(self.path)

    @classmethod
    def open(cls, root: Path, kind: str, key: str) -> Document:
        """Raises tree.NotFoundError, yaml_io.LOAD_ERRORS, or ValueError for a file
        that isn't a mapping."""
        data = tree.read_object(root, kind, key)
        if not isinstance(data, dict):
            raise ValueError(f"{kind}/{key} is not a YAML mapping")  # noqa: TRY004
        return cls(root, kind, key, data)

    @classmethod
    def new(cls, root: Path, kind: str, key: str, data: dict) -> Document:
        """An object that exists only here until it is first saved."""
        if tree.object_path(root, kind, key).exists():
            raise ValueError(f"{kind}/{key} already exists")
        return cls(root, kind, key, data, is_new=True)

    @classmethod
    def absent_singleton(cls, root: Path, kind: str) -> Document:
        """standards.yaml / documents.yaml of a tree that has none yet: empty, not
        dirty until something is added."""
        return cls(root, kind, kind, {kind: []})

    @property
    def path(self) -> Path:
        return tree.object_path(self.root, self.kind, self.key)

    @property
    def dirty(self) -> bool:
        return self.is_new or not same(self.data, self.loaded)

    def get(self, path: FieldPath) -> Any:
        return lookup(self.data, path)

    def normalized(
        self, path: FieldPath, value: Any, default: Any = MISSING, required=False
    ) -> Any:
        """What to store for a value the user entered: an emptied or defaulted
        optional field drops its key, unless the file spelled it out."""
        base = lookup(self.loaded, path)
        if value is MISSING or value is None or value in _EMPTY:
            if base is not MISSING and base in _EMPTY:
                return copy.deepcopy(base)
            if required and isinstance(value, list):
                return value
            return MISSING
        if default is not MISSING and same(value, default) and not same(base, default):
            return MISSING
        return value

    def set(self, path: FieldPath, value: Any) -> None:
        """Store (or with MISSING remove) the value at `path`, creating the mappings
        on the way and dropping ones that end up empty and weren't in the file."""
        node = self.data
        for depth, part in enumerate(path[:-1]):
            child = lookup(node, (part,))
            if child is MISSING or not isinstance(child, (dict, list)):
                if value is MISSING:
                    return
                if isinstance(node, list):
                    raise KeyError(path[: depth + 1])
                child = node[part] = {}
            node = child
        last = path[-1]
        if value is not MISSING:
            node[last] = copy.deepcopy(value)
            return
        if lookup(node, (last,)) is not MISSING:
            del node[last]
        parent = path[:-1]
        if self.kind == "codelists" and parent == ("external",):
            return  # `external:` is what makes the codelist a dictionary one
        if (
            parent
            and node == {}
            and isinstance(parent[-1], str)
            and lookup(self.loaded, parent) is MISSING
        ):
            self.set(parent, MISSING)

    def errors(self) -> list[tuple[FieldPath, str]]:
        """Validation errors of the edited data as (field path, message)."""
        try:
            tree.validate(self.kind, self.data)
        except ValidationError as exc:
            found = exc.errors()
            # a union reports every branch it tried; keep the one that was meant
            meant = [e for e in found if _fits(self.data, e["loc"])]
            return list(
                dict.fromkeys(
                    (
                        _data_path(self.data, e["loc"]),
                        e["msg"].removeprefix("Value error, "),
                    )
                    for e in meant or found
                )
            )
        except (ValueError, TypeError) as exc:
            return [((), str(exc))]
        return []

    def changed_on_disk(self) -> bool:
        return fingerprint(self.path) != self.fingerprint

    def save(self, *, force: bool = False) -> None:
        """Write through defineyaml.tree (comments and layout kept). Raises
        pydantic.ValidationError or ChangedOnDiskError without touching the file."""
        if not self.dirty and not force:
            return
        if not force and self.changed_on_disk():
            name = self.path.relative_to(self.root).as_posix()
            raise ChangedOnDiskError(
                f"{name} was changed by someone else after it was opened"
                if self.path.exists()
                else f"{name} was deleted or moved after it was opened"
            )
        # save_object restyles the data it is given when the file is new
        tree.save_object(self.root, self.kind, self.key, copy.deepcopy(self.data))
        self.loaded = copy.deepcopy(self.data)
        self.is_new = False
        self.fingerprint = fingerprint(self.path)

    def reload(self) -> None:
        fresh = Document.open(self.root, self.kind, self.key)
        self.__dict__.update(fresh.__dict__)


def _fits(data: Any, loc: tuple) -> bool:
    """Whether the union branches named in an error location match the data."""
    for part in loc:
        child = lookup(data, (part,))
        if child is not MISSING:
            data = child
        elif not isinstance(part, str):
            continue
        elif part.startswith("list["):
            if not isinstance(data, list):
                return False
        elif part in ("str", "int", "float"):
            if type(data).__name__ != part:
                return False
        elif part[:1].isupper():  # a model
            if not isinstance(data, dict):
                return False
            keys = {"RefByOid": "oid", "WhereAny": "any", "PageRange": "first"}
            if part in keys and keys[part] not in data:
                return False
    return True


def _data_path(data: Any, loc: tuple) -> FieldPath:
    """A pydantic error location as a data path: union branch names are dropped,
    a missing key is kept."""
    out: list[str | int] = []
    for i, part in enumerate(loc):
        child = lookup(data, (part,))
        if child is not MISSING:
            out.append(part)
            data = child
        elif (
            i == len(loc) - 1
            and isinstance(data, dict)
            and isinstance(part, str)
            # "missing" / "extra" end on a key; a union tag is a type name
            and not part[:1].isupper()
            and "[" not in part
        ):
            out.append(part)
    return tuple(out)


def yaml_text(value: Any) -> str:
    """A value as the YAML the field editor shows."""
    if value is MISSING:
        return ""
    wrapped = yaml_io.dumps({"v": copy.deepcopy(value)})
    if wrapped.startswith("v: "):
        return wrapped[3:].removesuffix("\n...\n").rstrip("\n")
    return wrapped.removeprefix("v:\n").rstrip("\n")


def parse_yaml_text(text: str) -> Any:
    """The inverse of yaml_text; "" is MISSING. Raises ValueError on bad YAML."""
    from io import StringIO

    from ruamel.yaml.error import YAMLError

    if not text.strip():
        return MISSING
    try:
        return tree._to_plain(yaml_io.load(StringIO(text)))
    except YAMLError as exc:
        raise ValueError(str(exc).split("\n  in ")[0]) from exc
