"""Linked codelists (XMLYAML.md, "Linked codelists"): a DefineYAML-only `linked_to:`
whose terms are derived from another codelist's decodes at load time, so a paired
CDISC TESTCD/TEST is edited in one place. Nothing of the link reaches define.xml.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from lxml import etree

from defineyaml.fmt import format_tree
from defineyaml.linker import LinkError, build_symbol_table, load_tree
from defineyaml.lint import run_lint
from defineyaml.models import parse_codelist
from defineyaml.xml_emit import build_odm

REPO = Path(__file__).resolve().parents[2]
EXAMPLE_TREE = REPO / "defineyaml" / "examples" / "define"
ODM = "{http://www.cdisc.org/ns/odm/v1.3}"

SOURCE = """\
name: XTESTCD
label: Lab Test Code
nci_code: C65047
terms:
  - code: ALB
    decode: Albumin
    nci_code: C64431
  - code: SPONSOR
    decode: Sponsor Test
    extended: true
    description: Only in this study.
"""
LINKED = """\
name: XTEST
label: Lab Test Name
nci_code: C67154
linked_to: XTESTCD
"""


@pytest.fixture
def tree(tmp_path) -> Path:
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE_TREE, root)
    (root / "codelists" / "xtestcd.yaml").write_text(SOURCE)
    (root / "codelists" / "xtest.yaml").write_text(LINKED)
    return root


def _codelist_el(root: Path, name: str):
    tree = load_tree(root)
    odm = build_odm(tree, build_symbol_table(tree))
    return next(e for e in odm.iter(f"{ODM}CodeList") if e.get("Name") == name)


def test_linked_codelist_emits_the_source_decodes_as_enumerated_items(tree):
    el = _codelist_el(tree, "XTEST")
    items = el.findall(f"{ODM}EnumeratedItem")
    assert [i.get("CodedValue") for i in items] == ["Albumin", "Sponsor Test"]
    assert [i.get("OrderNumber") for i in items] == ["1", "2"]
    assert items[0].find(f"{ODM}Alias").get("Name") == "C64431"
    assert items[1].get("{http://www.cdisc.org/ns/def/v2.1}ExtendedValue") == "Yes"
    assert items[1].find(f"{ODM}Description") is None  # describes the code, not decode
    assert el.find(f"{ODM}CodeListItem") is None
    assert b"linked" not in etree.tostring(el).lower()


def test_editing_the_source_decode_updates_the_linked_codelist(tree):
    path = tree / "codelists" / "xtestcd.yaml"
    path.write_text(path.read_text().replace("decode: Albumin", "decode: Albumin X"))
    items = _codelist_el(tree, "XTEST").findall(f"{ODM}EnumeratedItem")
    assert items[0].get("CodedValue") == "Albumin X"


def test_linked_codelist_cannot_also_store_terms():
    with pytest.raises(ValueError, match="derives its terms"):
        parse_codelist({**_plain(LINKED), "terms": [{"code": "A"}]})


def test_unlinked_codelist_still_requires_terms():
    with pytest.raises(ValueError, match="terms: required"):
        parse_codelist({"name": "X", "label": "X"})


def test_linked_to_is_rejected_on_an_external_codelist():
    with pytest.raises(ValueError):
        parse_codelist(
            {
                "name": "X",
                "label": "X",
                "linked_to": "Y",
                "external": {"dictionary": "MedDRA", "version": "1"},
            }
        )


@pytest.mark.parametrize(
    ("linked_to", "source_patch", "message"),
    [
        ("NOPE", None, "no codelist with that name"),
        ("XTEST", None, "linked to itself"),
        ("MEDDRA", None, "external dictionary"),
        ("XTESTCD", ("decode: Albumin", "decode: Sponsor Test"), "duplicate code"),
    ],
)
def test_bad_links_fail_the_build_naming_the_file(
    tree, linked_to, source_patch, message
):
    (tree / "codelists" / "xtest.yaml").write_text(
        LINKED.replace("linked_to: XTESTCD", f"linked_to: {linked_to}")
    )
    if source_patch:
        path = tree / "codelists" / "xtestcd.yaml"
        path.write_text(path.read_text().replace(*source_patch))
    with pytest.raises(LinkError, match=message) as exc:
        load_tree(tree)
    assert "xtest.yaml" in str(exc.value)


def test_source_that_is_itself_linked_is_rejected(tree):
    (tree / "codelists" / "xtest2.yaml").write_text(
        "name: XTEST2\nlabel: X\nlinked_to: XTEST\n"
    )
    with pytest.raises(LinkError, match="itself linked"):
        load_tree(tree)


def test_source_without_decodes_is_rejected(tree):
    (tree / "codelists" / "xcodes.yaml").write_text(
        'name: XCODES\nlabel: X\nterms:\n  - code: "A"\n'
    )
    (tree / "codelists" / "xtest2.yaml").write_text(
        "name: XTEST2\nlabel: X\nlinked_to: XCODES\n"
    )
    with pytest.raises(LinkError, match="no decodes"):
        load_tree(tree)


def test_lint_reports_a_bad_link_and_fmt_keeps_the_file_link_only(tree):
    findings = run_lint(tree)
    # The link itself resolves and validates (the example tree's own spec findings,
    # e.g. missing lengths, are not this test's subject).
    assert not [f for f in findings if f.rule in ("xref", "schema")]
    format_tree(tree)
    text = (tree / "codelists" / "xtest.yaml").read_text()
    assert "linked_to: XTESTCD" in text and "terms" not in text
    (tree / "codelists" / "xtest.yaml").write_text(LINKED.replace("XTESTCD", "MISSING"))
    assert any(
        f.rule == "xref" and "no codelist with that name" in f.message
        for f in run_lint(tree)
    )


def _plain(text: str) -> dict:
    from ruamel.yaml import YAML

    return dict(YAML(typ="safe").load(text))
