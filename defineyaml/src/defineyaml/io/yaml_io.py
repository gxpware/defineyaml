"""Round-trip YAML I/O via ruamel.yaml, per CLAUDE.md §1.

Comments, key order and block style survive a load-modify-dump cycle, and
code-position scalars are always re-emitted in the style §1/§7.5 mandate -
quoted for short identifiers (`code:`, `name:`, `nci_code:`, `oid:`), block
literal (`|`) for anything multi-line (derivation/programming code) -
regardless of how the source file happened to write them.
"""

from __future__ import annotations

from io import StringIO
from itertools import pairwise
from pathlib import Path
from typing import IO, Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString, LiteralScalarString

_QUOTED_KEYS = {"code", "name", "nci_code", "oid"}


def _make_yaml(indented_sequences: bool = False) -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    if (
        indented_sequences
    ):  # `key:\n  - item` - kept when a file is already written that way
        yaml.indent(mapping=2, sequence=4, offset=2)
    else:  # canonical: `key:\n- item`
        yaml.indent(mapping=2, sequence=2, offset=0)
    yaml.width = 100
    return yaml


# Everything `load()` can raise for an unreadable or malformed file - for callers that
# tolerate one bad file instead of failing a whole tree scan.
LOAD_ERRORS: tuple[type[Exception], ...] = (OSError, UnicodeDecodeError, YAMLError)


def load(path: Path | IO[str]) -> Any:
    yaml = _make_yaml()
    if not isinstance(path, Path):
        return yaml.load(path)
    with path.open("r", encoding="utf-8") as f:
        return yaml.load(f)


def _enforce_style(node: Any) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, str):
                if "\n" in value:
                    node[key] = LiteralScalarString(value)
                elif key in _QUOTED_KEYS:
                    node[key] = DoubleQuotedScalarString(value)
            else:
                _enforce_style(value)
    elif isinstance(node, list):
        for item in node:
            _enforce_style(item)


def uses_indented_sequences(text: str) -> bool:
    """Whether a file mostly writes block sequences indented under their key (`key:` then
    `  - item`) rather than flush with it (`- item`). ruamel applies one sequence indent to
    a whole document, so a save keeps the file's majority style; `define fmt` doesn't ask.
    """
    indented = flush = 0
    lines = text.splitlines()
    for prev, line in pairwise(lines):
        body = prev.split(" #")[0].rstrip()
        if not body.endswith(":") or body.lstrip().startswith(("#", "- ")):
            continue
        dash = line.lstrip()
        if not dash.startswith("- ") and dash != "-":
            continue
        key_col = len(prev) - len(prev.lstrip())
        dash_col = len(line) - len(dash)
        if dash_col > key_col:
            indented += 1
        elif dash_col == key_col:
            flush += 1
    return indented > flush


def dumps(data: Any, indented_sequences: bool = False) -> str:
    _enforce_style(data)
    buf = StringIO()
    _make_yaml(indented_sequences).dump(data, buf)
    return buf.getvalue()


def dump(data: Any, path: Path, indented_sequences: bool = False) -> None:
    text = dumps(data, indented_sequences)
    with path.open("w", encoding="utf-8") as f:
        f.write(text)
