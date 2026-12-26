"""`define fmt` (CLAUDE.md §1, build step 5): canonical key order, quoting, indent -
with comments landing where they were, values untouched, and the built define.xml
byte-identical before and after.
"""

from __future__ import annotations

import copy
import re
import shutil
from io import StringIO
from pathlib import Path
from textwrap import dedent

import pytest
from ruamel.yaml import YAML
from typer.testing import CliRunner

from defineyaml import cli
from defineyaml.fmt import format_data, format_text, format_tree
from defineyaml.io.yaml_io import dumps
from defineyaml.models import Dataset, MethodDef, parse_codelist
from defineyaml.scaffold import scaffold_tree
from defineyaml.xml_emit import render_xml_bytes

FIXTURE_TREE = (
    Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"
)
EXAMPLES = Path(__file__).resolve().parents[2] / "define-xml" / "examples"


def _fmt(text: str, parse=Dataset.model_validate) -> str:
    return format_text(dedent(text).lstrip("\n"), parse)


def _xml_without_timestamp(tree: Path) -> bytes:
    return re.sub(rb'CreationDateTime="[^"]*"', b"", render_xml_bytes(tree))


# --- key order -----------------------------------------------------------------


def test_keys_follow_model_field_order_including_aliases():
    out = _fmt(
        """
        variables:
        - type: text
          label: Study Identifier
          name: STUDYID
        structure: One record per subject
        class: SUBJECT LEVEL ANALYSIS DATASET
        label: Subject-Level
        name: ADSL
        """
    )
    assert out == dedent(
        """\
        name: "ADSL"
        label: Subject-Level
        class: SUBJECT LEVEL ANALYSIS DATASET
        structure: One record per subject
        variables:
        - name: "STUDYID"
          label: Study Identifier
          type: text
        """
    )


def test_discriminated_union_orders_by_the_concrete_model():
    out = _fmt(
        """
        external:
          version: "26.1"
          dictionary: MedDRA
        type: text
        label: MedDRA
        name: MEDDRA
        """,
        parse_codelist,
    )
    assert out.splitlines()[:4] == [
        'name: "MEDDRA"',
        "label: MedDRA",
        "type: text",
        "external:",
    ]
    assert out.splitlines()[4:] == ["  dictionary: MedDRA", '  version: "26.1"']


# --- comments ------------------------------------------------------------------


def test_comments_stay_with_the_line_they_describe():
    out = _fmt(
        """
        # yaml-language-server: $schema=dataset.json
        label: L   # eol on label
        name: ADSL
        # explains structure
        structure: S
        class: C
        variables:
        - label: a
          type: text
          name: A   # eol on A

          # comment before B
        - label: b
          type: text
          name: B
        """
    )
    # Every comment keeps its own line's company: the EOL comment follows `name`, the
    # header stays on top, "explains structure" still precedes structure (though class
    # moved above it), and A's trailing lead moves to A's new last key - still directly
    # before B.
    assert out == dedent(
        """\
        # yaml-language-server: $schema=dataset.json
        name: "ADSL"
        label: L   # eol on label
        class: C
        # explains structure
        structure: S
        variables:
        - name: "A" # eol on A
          label: a
          type: text

          # comment before B
        - name: "B"
          label: b
          type: text
        """
    )


def test_comment_trailing_a_nested_block_moves_with_the_position_not_the_key():
    out = _fmt(
        """
        name: ADSL
        label: L
        class: C
        structure: S
        variables:
        - name: A
          label: a
          type: text
          origin:
            type: Predecessor
            source: DM.A
          # about the next variable
        - name: B
          label: b
          type: text
          mandatory: true
        """
    )
    lines = out.splitlines()
    i = lines.index("  # about the next variable")
    assert lines[i + 1] == '- name: "B"'
    assert lines[i - 1] == "    source: DM.A"  # origin is still last on A: unchanged


# --- quoting -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("'adcm.xpt'", "adcm.xpt"),  # needless quotes dropped
        ('"Placebo"', "Placebo"),
        ("'2.1'", '"2.1"'),  # float-looking: double, never single
        ("'01'", '"01"'),
        ('"No"', '"No"'),  # YAML 1.1 bool - stays quoted for 1.1 readers
        ('"Y"', '"Y"'),
        ("''", '""'),
        ("' leading space'", '" leading space"'),
    ],
)
def test_quoting_is_minimal_and_always_double(raw, expected):
    out = _fmt(
        f"""
        name: A
        label: x
        class: C
        structure: S
        leaf:
          href: {raw}
        variables: []
        """
    )
    assert f"  href: {expected}\n" in out


def test_code_position_keys_stay_double_quoted():
    out = _fmt(
        """
        name: NY
        label: No Yes
        terms:
        - code: Y
          decode: 'Yes'
          nci_code: C49488
        """,
        parse_codelist,
    )
    assert '- code: "Y"\n  decode: "Yes"\n  nci_code: "C49488"\n' in out


def test_block_literal_code_is_byte_identical():
    code = "proc sql;\n  select * from x\n    where a < 1 & b > 2;\nquit;\n"
    text = (
        "name: M\ndescription: d\nexpressions:\n- code: |\n"
        + "".join(f"    {line}\n" for line in code.splitlines())
        + "  context: SAS\n"
    )
    out = format_text(text, MethodDef.model_validate)
    assert "- context: SAS\n  code: |\n" in out
    from io import StringIO

    from defineyaml.io.yaml_io import load

    assert load(StringIO(out))["expressions"][0]["code"] == code


# --- tree-level behaviour ------------------------------------------------------


@pytest.fixture
def tree(tmp_path) -> Path:
    dest = tmp_path / "define"
    shutil.copytree(FIXTURE_TREE, dest)
    return dest


def test_fixture_tree_is_idempotent_and_builds_identical_xml(tree):
    before = _xml_without_timestamp(tree)
    first = format_tree(tree)
    assert first.changed and not first.errors
    assert format_tree(tree).changed == []
    assert _xml_without_timestamp(tree) == before


def test_invalid_file_is_reported_and_left_untouched(tree):
    bad = tree / "codelists" / "broken.yaml"
    bad.write_text("label: no name\nbogus: 1\n")
    empty = tree / "methods" / "empty.yaml"
    empty.write_text("")
    syntax = tree / "comments" / "syntax.yaml"
    syntax.write_text("description: [unclosed\n")
    result = format_tree(tree)
    assert {p for p, _ in result.errors} == {bad, empty, syntax}
    assert bad.read_text() == "label: no name\nbogus: 1\n"
    assert empty.read_text() == ""


def test_cli_check_writes_nothing_and_exits_1(tree):
    snapshot = {p: p.read_bytes() for p in tree.rglob("*.yaml")}
    result = CliRunner().invoke(cli.app, ["fmt", "--source", str(tree), "--check"])
    assert result.exit_code == 1
    assert "would reformat" in result.output
    assert {p: p.read_bytes() for p in tree.rglob("*.yaml")} == snapshot

    assert CliRunner().invoke(cli.app, ["fmt", "--source", str(tree)]).exit_code == 0
    result = CliRunner().invoke(cli.app, ["fmt", "--source", str(tree), "--check"])
    assert result.exit_code == 0, result.output


def test_cli_missing_source_is_an_error(tmp_path):
    result = CliRunner().invoke(cli.app, ["fmt", "--source", str(tmp_path / "nope")])
    assert result.exit_code == 1


@pytest.mark.parametrize("name", ["adam", "sdtm"])
def test_imported_tree_is_already_canonical(tmp_path, name, imported_example):
    dest = tmp_path / "tree"
    imported_example(name, dest)
    assert format_tree(dest, check=True).changed == []


def test_scaffolded_tree_is_already_canonical(tmp_path):
    dest = tmp_path / "define"
    scaffold_tree(
        dest,
        file_oid="FILE.1",
        study_oid="STUDY.1",
        study_name="Test Study",
        protocol_name="PROTO-1",
        metadata_version_oid="MDV.1",
        metadata_version_name="MDV",
    )
    result = format_tree(dest, check=True)
    assert result.changed == [] and result.errors == []


@pytest.mark.parametrize("value", ["Is it ok?", "? x", "a?b"])
def test_value_with_a_question_mark_formats(value):
    text = f'name: DM\nlabel: "{value}"\nstructure: s\nvariables: []\n'
    assert YAML(typ="safe").load(StringIO(_fmt(text)))["label"] == value


def test_format_data_matches_dump_then_format():
    data = {
        "name": "MT.X",
        "type": "Computation",
        "description": "Is it\nok?",
        "documents": [{"ref": "a: b", "pages": [1, 2], "title": "No"}],
        "expressions": [{"context": "SAS", "code": "x = 1;\r\ny = 2;\n"}],
    }
    old = dumps(copy.deepcopy(data)).replace("\r\n", "\n")
    assert format_data(data, MethodDef.model_validate) == format_text(
        old, MethodDef.model_validate
    )
