"""where_values.py: the where clause builder's value lookup - a variable's codelist in
the tree, a linked codelist's source decodes, the attached standard's CT codelist when
the tree has none, and nothing for external dictionaries or unknown variables."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from defineyaml_editor.where_values import value_options
from defineyaml_ui.server import create_app

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "defineyaml" / "examples" / "define"
CT_FIXTURE = REPO / "defineyaml-editor" / "tests" / "fixtures" / "cl-dsb"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    # The example tree's standards_folder is ../cl-dsb - put the fixture there.
    shutil.copytree(EXAMPLE, tmp_path / "define")
    shutil.copytree(CT_FIXTURE, tmp_path / "cl-dsb")
    return tmp_path / "define"


def _codes(result) -> list[str]:
    return [t["code"] for t in result["terms"]]


def test_tree_codelist_terms_with_decodes(root):
    r = value_options(root, "ADSL.SAFFL")
    assert r["found"] and r["type"] == "text"
    assert r["codelist"] == {"name": "NY", "source": "tree"}
    assert {"code": "Y", "decode": "Yes"} in r["terms"]


def test_names_match_like_a_build(root):
    # Case-insensitive dataset/variable names, as the linker slugs them.
    assert _codes(value_options(root, "adsl.saffl")) == _codes(
        value_options(root, "ADSL.SAFFL")
    )


def test_linked_codelist_offers_its_source_decodes(root):
    (root / "codelists" / "nyname.yaml").write_text(
        'name: "NYNAME"\ntype: text\nlinked_to: NY\n'
    )
    adsl = root / "datasets" / "adsl.yaml"
    adsl.write_text(
        re.sub(
            r'(name: "SAFFL"(?:\n  [^\n]*)*?\n  codelist:) NY',
            r"\1 NYNAME",
            adsl.read_text(),
            count=1,
        )
    )
    r = value_options(root, "ADSL.SAFFL")
    assert r["codelist"] == {"name": "NYNAME", "source": "tree", "linked_to": "NY"}
    assert _codes(r) == ["No", "Yes"]


def test_external_dictionary_has_no_list(root):
    r = value_options(root, "ADAE.AEDECOD")
    assert r["codelist"]["external"]["dictionary"] == "MedDRA"
    assert r["terms"] == [] and "external dictionary" in r["message"]


def test_value_level_item_uses_its_own_codelist_else_the_variable_s(root):
    vl = root / "valuelists" / "adlb__aval.yaml"
    vl.write_text(
        vl.read_text().replace(
            "    type: float\n", "    type: float\n    codelist: ny\n", 1
        )
    )
    assert _codes(value_options(root, "ADLB.AVAL.ALT")) == ["N", "Y"]
    assert value_options(root, "ADLB.AVAL.ALT")["type"] == "float"


def test_standard_ct_when_the_tree_has_no_codelist(root):
    dm = root / "datasets" / "dm.yaml"
    dm.write_text(re.sub(r"\n  codelist: sex\b", "", dm.read_text(), count=1))
    r = value_options(root, "DM.SEX")
    assert r["codelist"]["source"] == "standard"
    assert r["codelist"]["name"] == "SEX" and r["codelist"]["nci_code"] == "C66731"
    assert set(_codes(r)) >= {"F", "M"}
    assert "values from" in r["message"]


def test_no_codelist_and_no_standard_is_free_text(root):
    r = value_options(root, "ADLB.PARAMCD")
    assert r["found"] and r["terms"] == [] and "no codelist" in r["message"]


@pytest.mark.parametrize(
    "ref,message",
    [
        ("NOPE.X", "No dataset NOPE"),
        ("ADSL.NOPE", "has no variable NOPE"),
        ("ADSL", "DATASET.VARIABLE"),
        ("", "DATASET.VARIABLE"),
    ],
)
def test_unknown_references_say_why(root, ref, message):
    r = value_options(root, ref)
    assert not r["found"] and message in r["message"]


def test_alias_variable_uses_its_target(root):
    adsl = root / "datasets" / "adsl.yaml"
    adsl.write_text(
        adsl.read_text().replace(
            "variables:\n",
            'variables:\n- name: "SAFFL2"\n  label: Alias\n  type: text\n  same_as: ADSL.SAFFL\n',
            1,
        )
    )
    assert _codes(value_options(root, "ADSL.SAFFL2")) == ["N", "Y"]


def test_route(root):
    app = create_app(root)
    endpoint = next(
        r for r in app.routes if getattr(r, "path", None) == "/api/where/values"
    ).endpoint
    assert _codes(endpoint(variable="ADSL.SAFFL")) == ["N", "Y"]
