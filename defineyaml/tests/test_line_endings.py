"""A save keeps the file's own line endings, so one edit is a one-line diff on every
platform."""

import shutil
from pathlib import Path

import pytest

from defineyaml import tree
from defineyaml.fmt import format_tree
from defineyaml.io import yaml_io

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "define"


@pytest.fixture(params=[b"\r\n", b"\n"], ids=["crlf", "lf"])
def end(request) -> bytes:
    return request.param


@pytest.fixture
def file(tmp_path, end) -> Path:
    root = Path(shutil.copytree(EXAMPLE, tmp_path / "define"))
    file = root / "datasets" / "adsl.yaml"
    file.write_bytes(file.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", end))
    return file


def test_an_edit_changes_one_line(file):
    root, before = file.parents[1], file.read_bytes().split(b"\n")
    data = tree.read_object(root, "datasets", "adsl")
    data["variables"][0]["label"] = "Another"
    tree.save_object(root, "datasets", "adsl", data)
    after = file.read_bytes().split(b"\n")
    assert sum(a != b for a, b in zip(before, after, strict=True)) == 1


def test_fmt_keeps_them(file, end):
    assert file in format_tree(file.parents[1]).changed
    data = file.read_bytes()
    assert data.count(end) == data.count(b"\n")
    assert (b"\r" in data) == (end == b"\r\n")


def test_a_new_file_has_lf(tmp_path):
    yaml_io.dump({"a": 1, "b": 2}, tmp_path / "new.yaml")
    assert (tmp_path / "new.yaml").read_bytes() == b"a: 1\nb: 2\n"
