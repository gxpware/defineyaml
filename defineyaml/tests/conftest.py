"""Importing a CDISC example takes seconds, so do it once per session (per xdist worker)
and hand tests that only need an imported tree a private copy of it.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from functools import cache
from pathlib import Path

import pytest

from defineyaml.xml_import import import_define_xml

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "define-xml" / "examples"


@pytest.fixture(scope="session")
def pristine_example(tmp_path_factory) -> Callable[[str], Path]:
    """`pristine_example("sdtm")`: the session's shared import. Never write into it."""

    @cache
    def get(name: str) -> Path:
        dest = tmp_path_factory.mktemp(f"pristine-{name}") / "tree"
        import_define_xml(EXAMPLES_DIR / f"{name}.xml", dest)
        return dest

    return get


@pytest.fixture
def imported_example(pristine_example, tmp_path) -> Callable[..., Path]:
    """`imported_example("adam")`: a private, writable copy of the imported example."""

    def get(name: str, dest: Path | None = None) -> Path:
        dest = dest or tmp_path / f"imported-{name}"
        shutil.copytree(pristine_example(name), dest, dirs_exist_ok=True)
        return dest

    return get
