"""tree.save_object keeps a file's own block-sequence indent (UAT finding F3): an edit, or
an untouched save, must not re-indent every list in the file - `define fmt` is what
canonicalises layout."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from defineyaml import tree
from defineyaml.io.yaml_io import uses_indented_sequences

EXAMPLE = Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"
KINDS = [
    "study",
    "standards",
    "documents",
    "datasets",
    "codelists",
    "methods",
    "comments",
    "whereclauses",
    "valuelists",
    "analysis_results",
]


@pytest.fixture
def root(tmp_path):
    dst = tmp_path / "define"
    shutil.copytree(EXAMPLE, dst)
    return dst


def test_detects_indent_style():
    assert uses_indented_sequences("conditions:\n  - variable: A\n  - variable: B\n")
    assert not uses_indented_sequences("conditions:\n- variable: A\n")
    # A key with a trailing comment still counts; a nested flush list too.
    assert uses_indented_sequences("where:   # c\n  - a: 1\nx:\n  y:\n    - 1\n")
    assert not uses_indented_sequences("a: 1\nb: [1, 2]\n")


def test_untouched_save_of_every_example_object_is_byte_identical(root):
    for kind in KINDS:
        for item in tree.list_items(root, kind):
            path = tree.object_path(root, kind, item["key"])
            before = path.read_bytes()
            tree.save_object(
                root, kind, item["key"], tree.read_object(root, kind, item["key"])
            )
            assert path.read_bytes() == before, f"{kind}/{item['key']} changed"


def test_an_edit_keeps_indented_lists_indented(root):
    path = root / "whereclauses" / "alt-week4.yaml"
    assert "\n  - variable:" in path.read_text()
    data = tree.read_object(root, "whereclauses", "alt-week4")
    data["conditions"][0].update(comparator="IN", values=["ALT", "AST"])
    tree.save_object(root, "whereclauses", "alt-week4", data)
    text = path.read_text()
    assert "\n  - variable: ADLB.PARAMCD" in text
    assert "\n  - variable: ADLB.AVISITN" in text


def test_an_edit_keeps_flush_lists_flush(root):
    path = root / "codelists" / "sex.yaml"
    assert "\n- code:" in path.read_text()
    data = tree.read_object(root, "codelists", "sex")
    data["label"] = "Sex (edited)"
    tree.save_object(root, "codelists", "sex", data)
    text = path.read_text()
    assert "\n- code:" in text and "\n  - code:" not in text


def test_rows_sharing_a_name_are_saved_apart(tmp_path):
    """Two CDISC/NCI standards (SDTM and ADaM CT): editing one used to save it twice."""
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE, root)
    data = tree.read_object(root, "standards", "standards")
    sdtm, adam = [s for s in data["standards"] if s["name"] == "CDISC/NCI"]
    adam["version"] = "2026-06-26"
    tree.save_object(root, "standards", "standards", data)
    saved = tree.read_object(root, "standards", "standards")["standards"]
    assert [s for s in saved if s["name"] == "CDISC/NCI"] == [sdtm, adam]
    text = (root / "standards.yaml").read_text(encoding="utf-8")
    assert "both CTs derive" in text  # its comment stays
    assert "&id" not in text


def test_a_new_row_may_repeat_a_saved_name(tmp_path):
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE, root)
    data = tree.read_object(root, "methods", "labaval")
    context = data["expressions"][0]["context"]
    data["expressions"].append({"context": context, "code": "y = 1;"})
    for _ in range(2):  # the second save finds both on disk
        tree.save_object(root, "methods", "labaval", data)
        assert tree.read_object(root, "methods", "labaval") == data
