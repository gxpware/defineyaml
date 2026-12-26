"""list_items() labels for the kinds with no name of their own (the editor's sidebar)."""

from __future__ import annotations

from pathlib import Path

from defineyaml import tree


def _label(root: Path, kind: str, text: str, key: str = "x") -> str:
    path = root / kind / f"{key}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    (item,) = tree.list_items(root, kind)
    return item["label"]


def test_comment_label_is_a_one_line_description_snippet(tmp_path: Path):
    label = _label(
        tmp_path, "comments", "description: |\n  Always\n  " + "long " * 30 + "\n"
    )
    assert label.startswith("x - Always long")
    assert label.endswith("…")
    assert len(label) == len("x - ") + 61


def test_where_clause_label_summarises_its_conditions(tmp_path: Path):
    label = _label(
        tmp_path,
        "whereclauses",
        "conditions:\n"
        "- {variable: ADLB.PARAMCD, comparator: EQ, values: [ALT]}\n"
        '- {variable: ADLB.AVISITN, comparator: IN, values: ["4", "8"]}\n',
    )
    assert label == "x - PARAMCD = ALT, AVISITN in (4, 8)"


def test_value_list_label_names_its_variable(tmp_path: Path):
    label = _label(tmp_path, "valuelists", "dataset: ADLB\nvariable: AVAL\n")
    assert label == "x - ADLB.AVAL"


def test_half_written_entries_fall_back_to_the_key(tmp_path: Path):
    assert _label(tmp_path, "whereclauses", "conditions: [oops]\n") == "x"
    assert _label(tmp_path, "comments", "description:\n") == "x"
