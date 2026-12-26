"""`define fmt` - canonical formatting for a define/ tree (CLAUDE.md §1, build step 5).

The `black` of the define: every file is rewritten with
- mapping keys in the owning pydantic model's field-declaration order,
- 2-space indent,
- code-position scalars (`code:`/`name:`/`nci_code:`/`oid:`) double-quoted and
  multi-line text as `|` block literals (both via `io.yaml_io`'s style rules),
so that any conflict git reports is a semantic one, not whitespace or key order.

Comments survive. That's the hard part: ruamel attaches the comment lines that sit
*before* a key to the end-of-line token of the key *preceding* it, so naively moving
keys would drag a "# explains RACE" comment along with whichever key happened to be
above it. `_reorder` splits every such token into "this key's own EOL comment" and
"lines leading whatever comes next", reorders, then reattaches each lead to whatever
now precedes its key.

A file that fails model validation is reported and left byte-for-byte untouched -
canonical order is defined by the model, so there is nothing to normalise against.
Values are never changed (block-literal chomping included: `|` vs `|-` encodes
whether the text ends in a newline, which reaches the XML).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.compat import ordereddict
from ruamel.yaml.emitter import Emitter
from ruamel.yaml.error import CommentMark, YAMLError
from ruamel.yaml.nodes import ScalarNode
from ruamel.yaml.resolver import VersionedResolver
from ruamel.yaml.scalarstring import DoubleQuotedScalarString
from ruamel.yaml.tokens import CommentToken

from .io import yaml_io
from .io.yaml_io import dumps, load
from .models import (
    CommentDef,
    Dataset,
    DocumentsFile,
    MethodDef,
    ResultDisplay,
    StandardsFile,
    StudyFile,
    ValueListDef,
    WhereClauseDef,
    parse_codelist,
    rename_legacy_keys,
)

# Same file -> model mapping linker.load_tree uses.
_SINGLETONS: dict[str, Callable[[Any], BaseModel]] = {
    "study.yaml": StudyFile.model_validate,
    "standards.yaml": StandardsFile.model_validate,
    "documents.yaml": DocumentsFile.model_validate,
}
_DIRS: dict[str, Callable[[Any], BaseModel]] = {
    "datasets": Dataset.model_validate,
    "codelists": parse_codelist,
    "methods": MethodDef.model_validate,
    "comments": CommentDef.model_validate,
    "whereclauses": WhereClauseDef.model_validate,
    "valuelists": ValueListDef.model_validate,
    "analysis-results": ResultDisplay.model_validate,
}


class FmtError(Exception):
    """A file `fmt` can't normalise (not a mapping at the top level)."""


@dataclass
class FmtResult:
    changed: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    errors: list[tuple[Path, str]] = field(default_factory=list)


def tree_files(root: Path) -> list[tuple[Path, Callable[[Any], BaseModel]]]:
    files = [(root / name, parse) for name, parse in _SINGLETONS.items()]
    files = [(p, parse) for p, parse in files if p.is_file()]
    for subdir, parse in _DIRS.items():
        directory = root / subdir
        if directory.is_dir():
            files.extend((p, parse) for p in sorted(directory.rglob("*.yaml")))
    return files


def format_text(text: str, parse: Callable[[Any], BaseModel]) -> str:
    """Canonical form of one file's text. Raises ValidationError if it doesn't validate."""
    data = load(StringIO(text))
    if not isinstance(data, CommentedMap):
        raise FmtError("not a YAML mapping")
    instance = parse(data)
    _canonicalise(data, instance)
    _unquote(data)
    return dumps(data)


def format_data(data: dict, parse: Callable[[Any], BaseModel]) -> str:
    """`format_text(dumps(data), parse)` without the dump and re-parse, for freshly
    built plain data (import). Data that doesn't validate is dumped as it is.
    """
    # A dump/re-read normalises these line breaks, so take that route when there is one.
    if _has_exotic_break(data):
        text = dumps(data).replace("\r\n", "\n").replace("\r", "\n")
        try:
            return format_text(text, parse)
        except (ValidationError, YAMLError, FmtError):
            return text
    commented = _commented(data)
    try:
        instance = parse(commented)
    except ValidationError:
        return dumps(data)
    _canonicalise(commented, instance)
    _unquote(commented)
    return dumps(commented)


def parser_for(relative: Path) -> Callable[[Any], BaseModel]:
    """The model a tree file validates against, by its path under the tree root."""
    if len(relative.parts) == 1:
        return _SINGLETONS[relative.name]
    return _DIRS[relative.parts[0]]


def _commented(node: Any) -> Any:
    """Plain dicts/lists as the containers `load()` would give back."""
    if isinstance(node, dict):
        return CommentedMap((k, _commented(v)) for k, v in node.items())
    if isinstance(node, list):
        return CommentedSeq([_commented(v) for v in node])
    return node


def _has_exotic_break(node: Any) -> bool:
    if isinstance(node, str):
        return any(c in node for c in "\r\x85\u2028\u2029\ufeff")
    if isinstance(node, dict):
        return any(map(_has_exotic_break, node.values()))
    if isinstance(node, list):
        return any(map(_has_exotic_break, node))
    return False


def format_tree(root: Path, *, check: bool = False) -> FmtResult:
    """Reformat every file in the tree in place (or, with `check`, only report)."""
    result = FmtResult()
    for path, parse in tree_files(root):
        original = path.read_text(encoding="utf-8")
        try:
            formatted = format_text(original, parse)
        except ValidationError as exc:
            result.errors.append((path, _short_error(exc)))
            continue
        except (YAMLError, FmtError) as exc:
            result.errors.append((path, str(exc).strip()))
            continue
        if formatted == original:
            result.unchanged.append(path)
            continue
        result.changed.append(path)
        if not check:
            yaml_io.write_text(path, formatted)
    return result


def _short_error(exc: ValidationError) -> str:
    first = exc.errors()[0]
    loc = ".".join(str(p) for p in first["loc"])
    more = f" (+{exc.error_count() - 1} more)" if exc.error_count() > 1 else ""
    return f"{loc}: {first['msg']}{more}" if loc else f"{first['msg']}{more}"


# --- walking raw YAML alongside the validated model --------------------------


def _canonicalise(raw: Any, inst: Any) -> None:
    if isinstance(raw, CommentedMap) and isinstance(inst, BaseModel):
        # a renamed key (the model accepts the old spelling) is rewritten in place
        rename_legacy_keys(raw, getattr(type(inst), "legacy_keys", {}))
        fields = type(inst).model_fields
        key_to_field = {(f.alias or name): name for name, f in fields.items()}
        for key in list(raw):
            name = key_to_field.get(key)
            if name is not None:
                _canonicalise(raw[key], getattr(inst, name, None))
        order = [f.alias or name for name, f in fields.items()]
        rank = {k: i for i, k in enumerate(order)}
        new_order = sorted(raw, key=lambda k: rank.get(k, len(rank)))
        _reorder(raw, new_order)
    elif isinstance(raw, CommentedMap) and isinstance(inst, dict):
        for key in raw:
            if key in inst:
                _canonicalise(raw[key], inst[key])
    elif isinstance(raw, CommentedSeq) and isinstance(inst, (list, tuple)):
        for r, i in zip(raw, inst):
            _canonicalise(r, i)


def _unquote(node: Any) -> None:
    """Make scalar quoting consistent tree-wide: plain where plain is unambiguous,
    double quotes everywhere else - never single quotes, never a hand-written quote
    that isn't needed.

    "Unambiguous" is ruamel's own judgement, not a reimplementation of it: the
    resolvers (YAML 1.2 *and* 1.1) say the plain text would still load as a string
    (not `01` -> int, `No` -> bool, `26.1` -> float), and the emitter says plain style is allowed in
    this context (block vs flow - `Age, years` is fine bare in a block mapping but
    not inside `[...]`). yaml_io's `_enforce_style` later re-applies the mandatory
    double quotes on code-position keys and `|` on multi-line text.
    """
    flow = node.fa.flow_style()
    items = node.items() if isinstance(node, CommentedMap) else enumerate(node)
    for key, value in list(items):
        if isinstance(value, (CommentedMap, CommentedSeq)):
            _unquote(value)
        elif isinstance(value, str) and "\n" not in value:
            styled = (
                str(value)
                if _plain_ok(value, flow)
                else DoubleQuotedScalarString(value)
            )
            # ruamel's own __setitem__ re-wraps a plain str in the old value's quote
            # style (style preservation); go through the base container instead.
            base = ordereddict if isinstance(node, CommentedMap) else list
            base.__setitem__(node, key, styled)


# Both: the tree is YAML 1.2, but a contractor's editor or a `yq` in CI may be 1.1,
# where bare Yes/No/Y/N/NO are booleans (CLAUDE.md §1's belt-and-braces rule).
_RESOLVERS = (VersionedResolver(version=(1, 2)), VersionedResolver(version=(1, 1)))
_EMITTER = Emitter(StringIO())
# analyze_scalar() reads this for any value with a `?`, and only a full dumper sets it
_EMITTER.use_version = (1, 2)


def _plain_ok(value: str, flow: bool) -> bool:
    if not value:
        return False
    for resolver in _RESOLVERS:
        if (
            resolver.resolve(ScalarNode, value, (True, False))
            != "tag:yaml.org,2002:str"
        ):
            return False
    analysis = _EMITTER.analyze_scalar(value)
    return analysis.allow_flow_plain if flow else analysis.allow_block_plain


# --- comment-aware key reordering ---------------------------------------------
#
# A trailing token's value is "<eol comment or ''>\n<lines leading the next line>".


def _split(token: CommentToken | None) -> tuple[str, str]:
    if token is None:
        return "", ""
    eol, _, lead = token.value.partition("\n")
    return eol, lead


def _leaf_slot(node: Any, key: Any) -> tuple[Any, Any, int]:
    """(owner, key, index) of the comment slot holding what trails `node[key]`."""
    value = node[key]
    if (
        isinstance(value, (CommentedMap, CommentedSeq))
        and len(value)
        and not (value.fa.flow_style())
    ):
        last = list(value)[-1] if isinstance(value, CommentedMap) else len(value) - 1
        return _leaf_slot(value, last)
    return node, key, (2 if isinstance(node, CommentedMap) else 0)


def _take_tail(node: Any, key: Any) -> str:
    owner, k, idx = _leaf_slot(node, key)
    entry = owner.ca.items.get(k)
    token = entry[idx] if entry else None
    eol, lead = _split(token)
    if token is not None and lead:
        if eol:
            token.value = eol + "\n"
        else:
            entry[idx] = None
    return lead


def _put_tail(node: Any, key: Any, lead: str) -> None:
    if not lead:
        return
    owner, k, idx = _leaf_slot(node, key)
    entry = owner.ca.items.setdefault(k, [None, None, None, None])
    token = entry[idx]
    if token is None:
        entry[idx] = CommentToken("\n" + lead, CommentMark(0), None)
    else:
        eol, existing = _split(token)
        token.value = eol + "\n" + existing + lead


def _reorder(m: CommentedMap, new_order: list[Any]) -> None:
    old_order = list(m)
    if old_order == new_order:
        return
    # lead text that sat immediately before each key (the first key's lives in the parent)
    leads: dict[Any, str] = {}
    final_tail = ""
    for i, key in enumerate(old_order):
        tail = _take_tail(m, key)
        if i + 1 < len(old_order):
            leads[old_order[i + 1]] = tail
        else:
            final_tail = tail
    for key in new_order:
        m.move_to_end(key)
    for i, key in enumerate(new_order):
        if i + 1 < len(new_order):
            _put_tail(m, key, leads.get(new_order[i + 1], ""))
        else:
            _put_tail(m, key, final_tail)
    # a lead that belonged before the old first key has no home in this map (it lives
    # in the parent), so nothing is lost: leads[old_order[0]] was never populated.
