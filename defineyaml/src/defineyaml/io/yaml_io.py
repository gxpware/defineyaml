"""Round-trip YAML I/O via ruamel.yaml, per CLAUDE.md §1.

Comments, key order and block style survive a load-modify-dump cycle, and
code-position scalars are always re-emitted in the style §1/§7.5 mandate -
quoted for short identifiers (`code:`, `name:`, `nci_code:`, `oid:`), block
literal (`|`) for anything multi-line (derivation/programming code) -
regardless of how the source file happened to write them.
"""

from __future__ import annotations

import re
from contextlib import suppress
from io import StringIO
from itertools import pairwise
from pathlib import Path
from typing import IO, Any

from ruamel.yaml import YAML
from ruamel.yaml import main as _ruamel_main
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


# Text on which libyaml is known to differ from the pure loader: more lenient (tabs, BOM,
# NEL/LS/PS, `|#`) or another result (%YAML 1.1, tags, anchors, `<<` merges). A false
# match only costs speed.
_NEEDS_PURE = re.compile(
    r"[\t\x85\u2028\u2029\ufeff]|<<|^%|[|>][0-9+-]*#|(?:^|[\s\[{,])(?:!|&(?=\S))",
    re.MULTILINE,
)
# None when ruamel.yaml.clib isn't installed (not CPython, or no wheel for it)
_HAS_LIBYAML = _ruamel_main.CParser is not None


def load_plain(path: Path) -> Any:
    """`load()` for read-only callers: same values, as plain dicts/lists with no comments
    or styles, several times faster through libyaml. Anything libyaml rejects goes to the
    pure loader, so errors (and the files only it accepts) are exactly `load()`'s.
    """
    if _HAS_LIBYAML:
        text = path.read_text(encoding="utf-8")
        if not _NEEDS_PURE.search(text):
            # any failure, whatever its type, is re-judged by the pure loader below
            with suppress(Exception):
                return YAML(typ="safe", pure=False).load(text)
    return load(path)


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


def write_text(path: Path, text: str) -> None:
    """Write with the line endings the file already has, LF for a new one. The platform's
    own would turn a one-word edit into a diff of the whole file."""
    try:
        with path.open("rb") as f:
            crlf = f.readline().endswith(b"\r\n")
    except FileNotFoundError:
        crlf = False
    path.write_text(text, encoding="utf-8", newline="\r\n" if crlf else "\n")


def dump(data: Any, path: Path, indented_sequences: bool = False) -> None:
    text = dumps(data, indented_sequences)
    write_text(path, text)
