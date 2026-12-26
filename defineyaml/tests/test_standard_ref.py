"""`standard:` references that add the publishing set and/or version (XMLYAML.md §4)."""

import shutil
from pathlib import Path

import pytest
from lxml import etree

from defineyaml import standard_ref
from defineyaml.linker import LinkError
from defineyaml.lint import run_lint
from defineyaml.xml_emit import render_xml_bytes
from defineyaml.xml_import import import_define_xml

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "defineyaml" / "examples" / "define"
DEF = "{http://www.cdisc.org/ns/def/v2.1}"
ODM = "{http://www.cdisc.org/ns/odm/v1.3}"


def _std(name, version, publishing_set=None):
    return {"name": name, "version": version, "publishing_set": publishing_set}


SDTM_OLD = _std("CDISC/NCI", "2011-12-09", "SDTM")
SDTM_NEW = _std("CDISC/NCI", "2015-12-18", "SDTM")
ADAM = _std("CDISC/NCI", "2015-12-18", "ADaM")
IG = _std("SDTMIG", "3.2")
ALL = [SDTM_OLD, SDTM_NEW, ADAM, IG]


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("CDISC/NCI ADaM", [ADAM]),
        ("cdisc/nci adam", [ADAM]),
        ("CDISC/NCI SDTM", [SDTM_OLD, SDTM_NEW]),
        ("CDISC/NCI SDTM 2011-12-09", [SDTM_OLD]),
        ("CDISC/NCI 2011-12-09", [SDTM_OLD]),
        ("CDISC/NCI", [SDTM_OLD, SDTM_NEW, ADAM]),
        ("SDTMIG", [IG]),
        ("SDTMIG 3.2", [IG]),
        ("SDTMIG 3.3", []),
        ("", []),
    ],
)
def test_matching(ref, expected):
    assert standard_ref.matching(ALL, ref) == expected


def test_shortest_is_unique():
    forms = [standard_ref.shortest(ALL, s) for s in ALL]
    assert forms == [
        "CDISC/NCI 2011-12-09",
        "CDISC/NCI SDTM 2015-12-18",
        "CDISC/NCI ADaM",
        "SDTMIG",
    ]
    twins = [dict(ADAM), dict(ADAM)]
    assert standard_ref.shortest(twins, twins[0]) is None


def test_a_plain_name_wins_over_a_longer_form():
    odd = _std("SDTMIG 3.2", "1")
    assert standard_ref.matching([IG, odd], "SDTMIG 3.2") == [odd]


def _standard_oid(root: Path, codelist: str) -> str:
    doc = etree.fromstring(render_xml_bytes(root))
    return doc.find(f".//{ODM}CodeList[@Name='{codelist}']").get(DEF + "StandardOID")


def _write_standard(root: Path, ref: str) -> None:
    path = root / "codelists" / "datefl.yaml"
    text = path.read_text(encoding="utf-8")
    assert "standard: CDISC/NCI ADaM\n" in text
    path.write_text(
        text.replace("standard: CDISC/NCI ADaM\n", f"standard: {ref}\n"),
        encoding="utf-8",
    )


def test_example_builds_and_has_no_lint_errors():
    assert _standard_oid(EXAMPLE, "DATEFL") == "STD.CDISC.NCI.ADAM"
    assert _standard_oid(EXAMPLE, "SEX") == "STD.CDISC.NCI"
    assert [f for f in run_lint(EXAMPLE) if f.severity == "error"] == []


def test_the_bare_shared_name_is_an_error_that_says_what_to_write(tmp_path):
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE, root)
    _write_standard(root, "CDISC/NCI")
    with pytest.raises(LinkError, match=r"ambiguous.*CDISC/NCI ADaM"):
        render_xml_bytes(root)


def test_an_unknown_publishing_set_is_unresolved(tmp_path):
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE, root)
    _write_standard(root, "CDISC/NCI SEND")
    with pytest.raises(LinkError, match="unresolved reference: standard"):
        render_xml_bytes(root)


@pytest.mark.parametrize("name", ["adam", "sdtm"])
def test_import_writes_readable_references_that_build_back(name, tmp_path):
    source = REPO / "define-xml" / "examples" / f"{name}.xml"
    root = tmp_path / "define"
    import_define_xml(source, root)
    files = [*(root / "codelists").glob("*.yaml"), *(root / "datasets").glob("*.yaml")]
    assert not [
        f.name for f in files if "\nstandard: {oid" in f.read_text(encoding="utf-8")
    ]

    def used(doc):
        tags = (ODM + "CodeList", ODM + "ItemGroupDef")
        return {e.get("OID"): e.get(DEF + "StandardOID") for e in doc.iter(*tags)}

    built = etree.fromstring(render_xml_bytes(root))
    assert used(built) == used(etree.parse(source).getroot())
