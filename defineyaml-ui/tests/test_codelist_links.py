"""codelist_links.py: finding a link source, previewing, linking and unlinking - for a
sponsor pair with no CT (TRT01P / TRT01PN) and a CT-style pair sharing NCI term codes
(TEST / TESTCD), each checked by a real build of a copy of the example tree."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from defineyaml import tree
from defineyaml.xml_emit import render_xml_bytes
from defineyaml_editor import codelist_links, rename, usages
from defineyaml_ui.server import create_app

EXAMPLE = Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"
EDITOR_FIXTURES = (
    Path(__file__).resolve().parents[2] / "defineyaml-editor/tests/fixtures"
)

TRT01PN = """\
name: TRT01PN
label: Planned Treatment (N)
type: integer
is_non_standard: true
terms:
  - code: "1"
    decode: Placebo
  - code: "2"
    decode: Drug X 10 mg
"""
TRT01P = """\
name: TRT01P
label: Planned Treatment
is_non_standard: true
terms:
  - code: Drug X 10 mg
  - code: Placebo
"""
TESTCD = """\
name: XTESTCD
label: Test Code
terms:
  - code: ALB
    decode: Albumin Measurement
    nci_code: C64431
  - code: ALT
    decode: Alanine Aminotransferase Measurement
    nci_code: C64433
"""
TEST = """\
name: XTEST
label: Test Name
terms:
  - code: Albumin
    nci_code: C64431
  - code: Alanine Aminotransferase
    nci_code: C64433
"""


@pytest.fixture
def root(tmp_path):
    dst = tmp_path / "define"
    shutil.copytree(EXAMPLE, dst)
    for key, text in (
        ("trt01pn", TRT01PN),
        ("trt01p", TRT01P),
        ("xtestcd", TESTCD),
        ("xtest", TEST),
    ):
        (dst / "codelists" / f"{key}.yaml").write_text(text)
    return dst


def test_sponsor_pair_is_found_by_name_and_values_and_links_in_source_order(root):
    best = codelist_links.candidates(root, "trt01p")["candidates"][0]
    assert (best["key"], best["name_pair"], best["value_matches"]) == (
        "trt01pn",
        True,
        2,
    )
    pv = codelist_links.preview(root, "trt01p", "trt01pn")
    assert [r["state"] for r in pv["rows"]] == ["same", "same"]
    assert pv["adoptable"] == 0 and pv["dropped"] == []

    codelist_links.link(root, "trt01p", "trt01pn")
    saved = tree.read_object(root, "codelists", "trt01p")
    assert saved["linked_to"] == "TRT01PN" and "terms" not in saved
    st = codelist_links.status(root, "trt01p")
    assert [t["code"] for t in st["linked_to"]["terms"]] == ["Placebo", "Drug X 10 mg"]
    assert codelist_links.status(root, "trt01pn")["linked_from"] == [
        {"key": "trt01p", "name": "TRT01P"}
    ]
    xml = render_xml_bytes(root).decode()
    assert '<EnumeratedItem CodedValue="Placebo" OrderNumber="1"' in xml


def test_ct_pair_adopts_test_values_into_testcd_decodes_by_nci_code(root):
    best = codelist_links.candidates(root, "xtest")["candidates"][0]
    assert (best["key"], best["nci_matches"]) == ("xtestcd", 2)
    pv = codelist_links.preview(root, "xtest", "xtestcd")
    assert pv["adoptable"] == 2
    result = codelist_links.link(root, "xtest", "xtestcd", adopt=True)
    assert result["adopted"] == 2
    source = tree.read_object(root, "codelists", "xtestcd")
    assert [t["decode"] for t in source["terms"]] == [
        "Albumin",
        "Alanine Aminotransferase",
    ]
    assert 'CodedValue="Albumin"' in render_xml_bytes(root).decode()


def test_link_without_adopt_keeps_source_decodes(root):
    codelist_links.link(root, "xtest", "xtestcd", adopt=False)
    assert tree.read_object(root, "codelists", "xtestcd")["terms"][0]["decode"] == (
        "Albumin Measurement"
    )


def test_unlink_writes_the_derived_terms_back(root):
    codelist_links.link(root, "trt01p", "trt01pn")
    assert codelist_links.unlink(root, "trt01p") == {"ok": True, "terms": 2}
    saved = tree.read_object(root, "codelists", "trt01p")
    assert "linked_to" not in saved
    assert [t["code"] for t in saved["terms"]] == ["Placebo", "Drug X 10 mg"]
    with pytest.raises(codelist_links.LinkError, match="isn't linked"):
        codelist_links.unlink(root, "trt01p")


def test_a_link_source_cannot_itself_be_linked(root):
    codelist_links.link(root, "trt01p", "trt01pn")
    with pytest.raises(codelist_links.LinkError, match="unlink them first"):
        codelist_links.preview(root, "trt01pn", "xtestcd")


def test_a_source_needs_decodes(root):
    with pytest.raises(codelist_links.LinkError, match="needs decodes"):
        codelist_links.preview(root, "trt01pn", "trt01p")


def test_renaming_the_source_rewrites_linked_to_and_usages_show_the_link(root):
    codelist_links.link(root, "trt01p", "trt01pn")
    used = usages.usages_for(root, "codelists", "trt01pn")["used_by"]
    assert any(u["key"] == "trt01p" and u["field"] == "linked_to" for u in used)
    rename.rename_object(root, "codelists", "trt01pn", new_name="TRTPN")
    assert tree.read_object(root, "codelists", "trt01p")["linked_to"] == "TRTPN"
    render_xml_bytes(root)


def test_link_routes(root):
    app = create_app(root)
    routes = {
        (r.path, next(iter(r.methods))): r.endpoint
        for r in app.routes
        if hasattr(r, "methods")
    }
    assert routes[("/api/codelist-links/link", "POST")](
        {"key": "trt01p", "source": "trt01pn"}
    )["ok"]
    st = routes[("/api/codelist-links/status", "GET")]("trt01p")
    assert st["linked_to"]["key"] == "trt01pn"
    assert routes[("/api/codelist-links/unlink", "POST")]({"key": "trt01p"})["ok"]


# A CDISC-style TEST/TESTCD pair, appended to a copy of the committed CT CSV fixture:
# the TESTCD decode is the NCI preferred term, the TEST value the submission value.
PAIR_ROWS = """\
"C66741","","Yes","Vital Signs Test Code","VSTESTCD","Vital Signs Test Code","x","CDISC SDTM Vital Sign Test Code Terminology","SDTM CT 2026-03-27"
"C25298","C66741","","Vital Signs Test Code","SYSBP","Systolic Blood Pressure","x","Systolic Blood Pressure Measurement","SDTM CT 2026-03-27"
"C25299","C66741","","Vital Signs Test Code","DIABP","Diastolic Blood Pressure","x","Diastolic Blood Pressure Measurement","SDTM CT 2026-03-27"
"C67153","","Yes","Vital Signs Test Name","VSTEST","Vital Signs Test Name","x","CDISC SDTM Vital Sign Test Name Terminology","SDTM CT 2026-03-27"
"C25298","C67153","","Vital Signs Test Name","Systolic Blood Pressure","Systolic Blood Pressure","x","Systolic Blood Pressure Measurement","SDTM CT 2026-03-27"
"C25299","C67153","","Vital Signs Test Name","Diastolic Blood Pressure","Diastolic Blood Pressure","x","Diastolic Blood Pressure Measurement","SDTM CT 2026-03-27"
"""


def test_ct_pair_created_together_is_linked_with_submission_values(root, tmp_path):
    from defineyaml_editor import standard_scaffold

    folder = tmp_path / "ct"
    shutil.copytree(EDITOR_FIXTURES / "cl-dsb", folder)
    csv = folder / "terminology" / "sdtm" / "SDTM_CT_2026-03-27.csv"
    csv.write_text(csv.read_text().rstrip("\n") + "\n" + PAIR_ROWS)
    std = tree.read_object(root, "standards", "standards")
    std["standards_folder"] = str(folder)
    std["standards"].append(
        {
            "name": "SDTMCT",
            "type": "CT",
            "version": "2026-03-27",
            "standards_file": "terminology/sdtm/SDTM_CT_2026-03-27.csv",
        }
    )
    tree.save_object(root, "standards", "standards", std)

    r = standard_scaffold.create_codelists(
        root,
        "SDTMCT",
        [
            {"value": "VSTEST", "link_to": "VSTESTCD"},
            {"value": "VSTESTCD"},
        ],
    )
    assert sorted(r["created"]) == ["vstest", "vstestcd"]
    assert r["linked"] == [
        {"key": "vstest", "source": "VSTESTCD", "ok": True, "adopted": 2, "dropped": []}
    ]
    assert tree.read_object(root, "codelists", "vstest")["linked_to"] == "VSTESTCD"
    decodes = [
        t["decode"] for t in tree.read_object(root, "codelists", "vstestcd")["terms"]
    ]
    assert decodes == ["Systolic Blood Pressure", "Diastolic Blood Pressure"]
    xml = render_xml_bytes(root).decode()
    assert '<EnumeratedItem CodedValue="Systolic Blood Pressure" OrderNumber="1"' in xml
