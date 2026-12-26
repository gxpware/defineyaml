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


def test_an_edited_row_keeps_quotes_flow_style_and_comments(tmp_path):
    path = tmp_path / "codelists" / "yn.yaml"
    path.parent.mkdir()
    before = (
        'name: "YN"\n'
        "label: 'Yes or no'\n"
        "terms:\n"
        '- {code: "Y", decode: "Yes"}   # flow\n'
        '- {code: "N", decode: "No"}\n'
    )
    path.write_text(before, encoding="utf-8")
    data = tree.read_object(tmp_path, "codelists", "yn")
    data["terms"][0]["code"] = "Y1"  # the row's identity changes
    data["label"] = "Yes / no"
    tree.save_object(tmp_path, "codelists", "yn", data)
    # the comment stays in its column, so the gap shrinks with the longer code
    assert path.read_text(encoding="utf-8") == before.replace(
        "'Yes or no'", "'Yes / no'"
    ).replace('code: "Y"', 'code: "Y1"').replace("}   # flow", "}  # flow")


def test_row_comments_survive_save_and_move_with_their_row(tmp_path):
    path = tmp_path / "codelists" / "yn.yaml"
    path.parent.mkdir()
    rows = ['- {code: "Y", decode: "Yes"}   # yes\n', '- {code: "N", decode: "No"}\n']
    head = 'name: "YN"\nterms:\n'
    path.write_text(head + "".join(rows), encoding="utf-8")
    data = tree.read_object(tmp_path, "codelists", "yn")
    tree.save_object(tmp_path, "codelists", "yn", data)
    assert path.read_text(encoding="utf-8") == head + "".join(rows)
    data["terms"].reverse()
    tree.save_object(tmp_path, "codelists", "yn", data)
    assert path.read_text(encoding="utf-8") == head + "".join(reversed(rows))


def test_emptying_a_list_under_a_commented_key_stays_readable(tmp_path):
    path = tmp_path / "methods" / "m.yaml"
    path.parent.mkdir()
    path.write_text(
        'name: "M"\ndescription: d\nexpressions:  # why\n- context: R  # x\n  code: a\n'
        "type: Computation\n",
        encoding="utf-8",
    )
    data = tree.read_object(tmp_path, "methods", "m")
    data["expressions"] = []
    tree.save_object(tmp_path, "methods", "m", data)
    assert tree.read_object(tmp_path, "methods", "m") == data
    assert "expressions: [] # why\n" in path.read_text(encoding="utf-8")


def test_a_save_that_would_not_read_back_leaves_the_file_alone(tmp_path, monkeypatch):
    path = tmp_path / "comments" / "c.yaml"
    path.parent.mkdir()
    path.write_text("description: old\n", encoding="utf-8")
    for broken in ("description:  # c\n[]\nx: 1\n", "description: other\n"):
        monkeypatch.setattr(tree, "dumps", lambda *_a, _t=broken, **_k: _t)
        with pytest.raises(ValueError, match="was not saved"):
            tree.save_object(tmp_path, "comments", "c", {"description": "new"})
        assert path.read_text(encoding="utf-8") == "description: old\n"
