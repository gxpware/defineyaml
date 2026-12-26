"""Differential test: `load_plain` (libyaml) must give what `load` (pure round-trip) gives."""

from __future__ import annotations

import datetime
from pathlib import Path

import pytest

from defineyaml.io import yaml_io
from defineyaml.io.yaml_io import LOAD_ERRORS, load, load_plain
from defineyaml.linker import LinkError, load_tree

REPO = Path(__file__).resolve().parents[2]


def _typed(value):
    """Value with its plain type, so 1 / True / 1.0 / "1" can't compare equal."""
    if isinstance(value, dict):
        return "map", [(_typed(k), _typed(v)) for k, v in value.items()]
    if isinstance(value, (list, tuple)):
        return [_typed(v) for v in value]
    if isinstance(value, datetime.datetime):
        return "datetime", value.isoformat()
    for kind in (bool, int, float, str, datetime.date):
        if isinstance(value, kind):
            return kind.__name__, repr(
                kind(value) if kind is not datetime.date else value
            )
    return type(value).__name__, repr(value)


def _outcome(loader, path: Path):
    try:
        return "ok", _typed(loader(path))
    # both loaders must fail alike, whatever they raise
    except Exception as exc:  # noqa: BLE001
        return "error", type(exc).__name__


def _assert_same(path: Path) -> None:
    assert _outcome(load_plain, path) == _outcome(load, path), path.read_bytes()


SCALARS = [
    *[
        "NO",
        "no",
        "on",
        "off",
        "y",
        "Y",
        "yes",
        "true",
        "True",
        "010",
        "0o10",
        "0x1F",
        "1_0",
        "+5",
        "1:20",
        "1:20:30",
        "1e3",
        ".5",
        "5.",
    ],
    *[
        "null",
        "Null",
        "NULL",
        "~",
        ".inf",
        "-.inf",
        ".nan",
        "2001-01-01",
        "2001-12-15T02:59:43Z",
        "=",
        "<<",
    ],
    "",
    "2001-12-14 21:59:43.10 -5",
    "é 😀 Demčenko",
    "a & b != c",
    "a:b",
]

DOCUMENTS = [
    *[f"k: {s}\n" for s in SCALARS],
    *[f"- {s}\n" for s in SCALARS],
    *[f"k: [{s}]\n" for s in SCALARS],
    *[f"{s}: 1\n" for s in SCALARS],
    "a: |\n  x\n\n\nb: |-\n  x\n\nc: |+\n  x\n\nd: >\n  x\n  y\n\n  z\ne: >-\n   x\n",
    "a: |2\n    indented\n",
    "a: |\n  x",
    "a: 1\r\nb: |\r\n  x\r\n  y\r\n",
    "a: 1\rb: 2\r",
    "﻿a: 1\n",
    "a: x y\n",
    "# c\na: 1  # c\n# c\nb:\n# c\n- 2\n",
    "a: &x {p: 1}\nb: *x\n",
    "a: &x {p: 1}\nb: {<<: *x, q: 2}\n",
    "a: &x {p: 1}\nb:\n  <<: *x\n  p: 3\n",
    "a: &x true\nb: *x\n",
    "a: !!str 1\n",
    "%YAML 1.1\n---\na: on\nb: 010\n",
    "a:\t1\n",
    "a: 1\t\n",
    "a: a\tb\n",
    "a: |\n  x\ty\n",
    "",
    "# only\n",
    "a: 1\na: 2\n",
    "a: {x: 1, x: 2}\n",
    "a: [\n",
    "a: 'x\n",
    "a: b: c\n",
    "a: 1\n b: 2\n",
    "a:\n\t- 1\n",
    "a: *nope\n",
    "a: 1\n---\nb: 2\n",
    "a: @\n",
    "a: |#\n",
]


def test_libyaml_is_available():
    assert yaml_io._HAS_LIBYAML


@pytest.mark.parametrize("text", DOCUMENTS)
def test_same_as_load(text, tmp_path):
    path = tmp_path / "x.yaml"
    path.write_bytes(text.encode("utf-8"))
    _assert_same(path)


@pytest.mark.parametrize("name", ["sdtm", "adam"])
def test_same_as_load_on_imported_cdisc_examples(name, imported_example):
    for path in sorted(imported_example(name).rglob("*.yaml")):
        _assert_same(path)


def test_same_as_load_on_the_example_tree():
    files = sorted((REPO / "defineyaml" / "examples" / "define").rglob("*.yaml"))
    assert files
    for path in files:
        _assert_same(path)


def test_without_libyaml_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(yaml_io, "_HAS_LIBYAML", False)
    path = tmp_path / "x.yaml"
    path.write_text("a: NO\n")
    assert load_plain(path) == {"a": "NO"}


@pytest.mark.parametrize("text", ["a: 1\na: 2\n", "a: [\n", "a:\n\t- 1\n"])
def test_bad_file_is_a_link_error_naming_it(text, tmp_path):
    path = tmp_path / "study.yaml"
    path.write_text(text)
    with pytest.raises(LOAD_ERRORS):
        load_plain(path)
    with pytest.raises(LinkError, match="study.yaml"):
        load_tree(tmp_path)
