"""Define-XML errata: a def:WhereClauseDef testing variables in more than one dataset
must carry a def:CommentOID describing the join (define-xml/DEFINEXML.md §3).
Enforced at build time in xml_emit._where_clause_def, for named, value-list-inline
and ARM-inline where clauses alike.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from test_roundtrip import _patch_known_source_data_issues

from defineyaml.linker import LinkError, build_symbol_table, load_tree
from defineyaml.xml_emit import build_odm
from defineyaml.xml_import import import_define_xml

REPO = Path(__file__).resolve().parents[2]
EXAMPLE_TREE = REPO / "defineyaml" / "examples" / "define"
SDTM = REPO / "define-xml" / "examples" / "sdtm.xml"

CROSS = """\
conditions:
  - variable: ADLB.PARAMCD
    comparator: EQ
    values: ["ALT"]
  - variable: ADSL.SAFFL
    comparator: EQ
    values: ["Y"]
"""


def _build(root: Path) -> None:
    tree = load_tree(root)
    build_odm(tree, build_symbol_table(tree))


@pytest.fixture
def tree(tmp_path) -> Path:
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE_TREE, root)
    return root


def test_single_dataset_where_clause_needs_no_comment(tree):
    _build(tree)  # the example tree's where clauses are all ADLB-only


def test_named_cross_dataset_where_clause_without_comment_fails(tree):
    (tree / "whereclauses" / "alt-week4.yaml").write_text(CROSS)
    with pytest.raises(LinkError, match=r"2 datasets \(ADLB, ADSL\).*no comment"):
        _build(tree)


def test_named_cross_dataset_where_clause_with_comment_builds(tree):
    (tree / "whereclauses" / "alt-week4.yaml").write_text(
        CROSS + "comment: join-adsl-adlb\n"
    )
    _build(tree)


def test_inline_value_list_where_spanning_datasets_without_comment_fails(tree):
    path = tree / "valuelists" / "adlb__aval.yaml"
    text = path.read_text()
    inline = (
        "where:\n"
        "    - {variable: ADLB.PARAMCD, comparator: EQ, values: [ALT]}\n"
        "    - {variable: ADSL.SAFFL, comparator: EQ, values: [Y]}\n"
        "  "
    )
    path.write_text(text.replace("where: alt-week4", inline, 1))
    with pytest.raises(LinkError, match="no comment"):
        _build(tree)
    path.write_text(
        text.replace("where: alt-week4", inline + "comment: join-adsl-adlb\n  ", 1)
    )
    _build(tree)


def test_imported_cdisc_cross_dataset_clause_requires_its_comment(tmp_path):
    # CDISC's SDTM example has four VS+DM where clauses, each with a join comment.
    root = tmp_path / "sdtm"
    import_define_xml(SDTM, root)
    _patch_known_source_data_issues("sdtm", root)
    _build(root)
    wc = next((root / "whereclauses").glob("vs-vstestcd-height-*-cmetric.yaml"))
    wc.write_text(
        "".join(
            line
            for line in wc.read_text().splitlines(keepends=True)
            if not line.startswith("comment:")
        )
    )
    with pytest.raises(LinkError, match=r"\(DM, VS\)"):
        _build(root)


def test_arm_inline_where_spanning_datasets_fails(tree):
    # ARM inline where: has no comment slot - a cross-dataset one must be named.
    path = tree / "analysis-results" / "t14-2-1.yaml"
    text = path.read_text()
    inline = (
        "where:\n"
        "    - {variable: ADLB.PARAMCD, comparator: EQ, values: [ALT]}\n"
        "    - {variable: ADSL.SAFFL, comparator: EQ, values: [Y]}"
    )
    path.write_text(text.replace("where: alt-week24", inline, 1))
    with pytest.raises(LinkError, match="no comment"):
        _build(tree)
