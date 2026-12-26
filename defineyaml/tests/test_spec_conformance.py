"""Define-XML 2.1 features neither CDISC example uses, injected into them: each must stay
XSD-valid in, survive `define import` -> `define build`, and come out XSD-valid.

Each case names the spec section (Define-XML v2.1 PDF) or XSD fact that allows it. The
importer's recurring trap (core design log §8) is a "known" attribute that is never read;
this suite is the guard for every feature it lists.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from lxml import etree

from defineyaml.xml_emit import write_define_xml
from defineyaml.xml_import import import_define_xml

FIXTURES = Path(__file__).resolve().parents[2] / "define-xml"
SCHEMA = etree.XMLSchema(
    etree.parse(str(FIXTURES / "schema" / "cdisc-arm-1.0" / "arm1-0-0.xsd"))
)
ODM = "http://www.cdisc.org/ns/odm/v1.3"
DEF = "http://www.cdisc.org/ns/def/v2.1"
ARM = "http://www.cdisc.org/ns/arm/v1.0"
XML = "http://www.w3.org/XML/1998/namespace"
NS = {"o": ODM, "d": DEF, "a": ARM}


def _o(t: str) -> str:
    return f"{{{ODM}}}{t}"


def _d(t: str) -> str:
    return f"{{{DEF}}}{t}"


def _a(t: str) -> str:
    return f"{{{ARM}}}{t}"


def _description(text: str) -> etree._Element:
    el = etree.Element(_o("Description"))
    tt = etree.SubElement(el, _o("TranslatedText"))
    tt.set(f"{{{XML}}}lang", "en")
    tt.text = text
    return el


def _mdv(root: etree._Element) -> etree._Element:
    return root.find(f".//{_o('MetaDataVersion')}")


@dataclass
class Case:
    id: str
    example: str
    mutate: Callable[[etree._Element], None]
    xpath: str  # count must match before and after


def _status_provisional(root):  # StandardStatus enum (define-enumerations.xsd)
    root.find(f".//{_d('Standard')}").set("Status", "Provisional")


def _origin_other(root):  # OriginType enum includes "Other"
    for org in root.iter(_d("Origin")):
        if org.get("Type") == "Assigned":
            org.set("Type", "Other")
            return


def _itemdef_alias(root):  # §4.3.3.6, §5.3.11.1: ItemDef/Alias Context="SAS"
    item = _mdv(root).find(f"{_o('ItemDef')}[@OID='IT.DM.AGE']")
    origin = item.find(_d("Origin"))
    item.insert(
        list(item).index(origin),
        etree.Element(_o("Alias"), Context="SAS", Name="AGE_LONG_NAME"),
    )


def _collected_origin(root) -> etree._Element:
    return _mdv(root).find(f"{_o('ItemDef')}[@OID='IT.DM.BRTHDTC']/{_d('Origin')}")


def _origin_two_documents(root):  # def:Origin/def:DocumentRef maxOccurs=unbounded
    org = _collected_origin(root)
    dr = org.find(_d("DocumentRef"))
    dr2 = etree.SubElement(org, _d("DocumentRef"), leafID=dr.get("leafID"))
    etree.SubElement(dr2, _d("PDFPageRef"), Type="PhysicalRef", PageRefs="77")


def _two_page_refs(root):  # def:DocumentRef/def:PDFPageRef maxOccurs=unbounded
    dr = _collected_origin(root).find(_d("DocumentRef"))
    etree.SubElement(
        dr, _d("PDFPageRef"), Type="NamedDestination", PageRefs="dm", Title="DM page"
    )


def _vld_description(root):  # §5.3.9.1
    _mdv(root).find(_d("ValueListDef")).insert(
        0, _description("Value list description")
    )


def _second_where_clause_ref(root):  # §4.5.1, §5.3.9.2.1: several = logical OR
    mdv = _mdv(root)
    ir = mdv.find(f"{_d('ValueListDef')}/{_o('ItemRef')}")
    used = ir.find(_d("WhereClauseRef")).get("WhereClauseOID")
    other = next(
        w.get("OID") for w in mdv.findall(_d("WhereClauseDef")) if w.get("OID") != used
    )
    etree.SubElement(ir, _d("WhereClauseRef"), WhereClauseOID=other)


def _codelist_description(root):  # §5.3.13: CodeList/Description
    cl = _mdv(root).find(f"{_o('CodeList')}[@OID='CL.AGEU']")
    cl.insert(0, _description("Age units"))


def _external_href_ref(root):  # §5.3.13.4: ExternalCodeList @ref, @href
    ext = root.find(f".//{_o('ExternalCodeList')}")
    ext.set("href", "https://www.iso.org/iso-3166-country-codes.html")
    ext.set("ref", "iso3166-local")


def _external_alias(root):  # CodeList/Alias applies to every CodeList kind
    cl = root.find(f".//{_o('ExternalCodeList')}").getparent()
    etree.SubElement(cl, _o("Alias"), Context="Sponsor", Name="COUNTRY")


def _role_codelist(root):  # §5.3.9.2 ItemRef/@RoleCodeListOID
    ir = next(r for r in root.iter(_o("ItemRef")) if r.get("Role"))
    ir.set("RoleCodeListOID", "CL.AGEU")


def _no_class(root):  # §4.1, §5.3.11.2: no def:Class on a non-standard dataset
    ig = _mdv(root).find(f"{_o('ItemGroupDef')}[@OID='IG.SUPPVS']")
    ig.remove(ig.find(_d("Class")))


def _result_display_two_documents(root):  # arm-ns.xsd: DocumentRef maxOccurs=unbounded
    rd = root.find(f".//{_a('ResultDisplay')}")
    dr = rd.find(_d("DocumentRef"))
    rd.insert(list(rd).index(dr) + 1, copy.deepcopy(dr))


def _result_display_no_document(root):  # arm-ns.xsd: DocumentRef minOccurs=0
    rd = root.findall(f".//{_a('ResultDisplay')}")[1]
    rd.remove(rd.find(_d("DocumentRef")))


def _documentation_two_documents(root):
    doc = root.find(f".//{_a('Documentation')}")
    doc.append(copy.deepcopy(doc.find(_d("DocumentRef"))))


def _programming_code_and_document(root):  # arm-ns.xsd: Code 0..1 + DocumentRef 0..*
    pc = root.find(f".//{_a('ProgrammingCode')}[{_a('Code')}]")
    pc.append(copy.deepcopy(root.find(f".//{_a('Documentation')}/{_d('DocumentRef')}")))


def _dataset_without_variables(root):  # ARM §5.3.7.2: AnalysisVariable 0..*
    ad = next(
        ad
        for datasets in root.iter(_a("AnalysisDatasets"))
        if len(datasets) > 1
        for ad in datasets
    )
    for variable in ad.findall(_a("AnalysisVariable")):
        ad.remove(variable)


CASES = [
    Case(
        "programming-code-and-document",
        "adam",
        _programming_code_and_document,
        "//a:ProgrammingCode[a:Code]/d:DocumentRef",
    ),
    Case(
        "analysis-dataset-without-variables",
        "adam",
        _dataset_without_variables,
        "//a:AnalysisVariable",
    ),
    Case(
        "standard-status-provisional",
        "sdtm",
        _status_provisional,
        "//d:Standard[@Status='Provisional']",
    ),
    Case("origin-type-other", "sdtm", _origin_other, "//d:Origin[@Type='Other']"),
    Case(
        "itemdef-alias", "sdtm", _itemdef_alias, "//o:ItemDef[@OID='IT.DM.AGE']/o:Alias"
    ),
    Case(
        "origin-two-documents",
        "sdtm",
        _origin_two_documents,
        "//o:ItemDef[@OID='IT.DM.BRTHDTC']/d:Origin/d:DocumentRef",
    ),
    Case(
        "two-page-refs",
        "sdtm",
        _two_page_refs,
        "//o:ItemDef[@OID='IT.DM.BRTHDTC']//d:PDFPageRef",
    ),
    Case(
        "valuelist-description",
        "sdtm",
        _vld_description,
        "//d:ValueListDef/o:Description",
    ),
    Case(
        "where-clause-or",
        "sdtm",
        _second_where_clause_ref,
        "//d:ValueListDef/o:ItemRef/d:WhereClauseRef",
    ),
    Case(
        "codelist-description",
        "sdtm",
        _codelist_description,
        "//o:CodeList/o:Description",
    ),
    Case(
        "external-href-ref",
        "sdtm",
        _external_href_ref,
        "//o:ExternalCodeList[@href][@ref]",
    ),
    Case(
        "external-codelist-comment",
        "sdtm",
        lambda r: None,
        "//o:CodeList[o:ExternalCodeList][@d:CommentOID]",
    ),
    Case(
        "external-codelist-alias",
        "sdtm",
        _external_alias,
        "//o:CodeList[o:ExternalCodeList]/o:Alias",
    ),
    Case("role-codelist", "sdtm", _role_codelist, "//o:ItemRef[@RoleCodeListOID]"),
    Case("no-class", "sdtm", _no_class, "//o:ItemGroupDef[@OID='IG.SUPPVS']/d:Class"),
    Case(
        "result-display-two-documents",
        "adam",
        _result_display_two_documents,
        "//a:ResultDisplay/d:DocumentRef",
    ),
    Case(
        "result-display-no-document",
        "adam",
        _result_display_no_document,
        "//a:ResultDisplay/d:DocumentRef",
    ),
    Case(
        "documentation-two-documents",
        "adam",
        _documentation_two_documents,
        "//a:Documentation/d:DocumentRef",
    ),
]


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_feature_survives_import_and_build(case: Case, tmp_path, capsys):
    source = etree.parse(str(FIXTURES / "examples" / f"{case.example}.xml"))
    case.mutate(source.getroot())
    assert SCHEMA.validate(source), f"probe input is not XSD-valid: {SCHEMA.error_log}"
    source_path = tmp_path / "in.xml"
    source.write(str(source_path), xml_declaration=True, encoding="UTF-8")

    tree = tmp_path / "tree"
    import_define_xml(source_path, tree)
    assert "not implemented" not in capsys.readouterr().out
    out_path = tmp_path / "out.xml"
    write_define_xml(tree, out_path)
    rebuilt = etree.parse(str(out_path))

    assert SCHEMA.validate(rebuilt), str(SCHEMA.error_log)
    before = len(source.xpath(case.xpath, namespaces=NS))
    after = len(rebuilt.xpath(case.xpath, namespaces=NS))
    assert after == before, f"{case.xpath}: {before} in source, {after} rebuilt"


@pytest.mark.parametrize("example", ["sdtm", "adam"])
def test_cdisc_example_imports_with_nothing_unmodelled(example, tmp_path, capsys):
    """Both CDISC examples import with no "not implemented" report and build without any
    hand patch (MT.BMISN's repeated FormalExpression Context is valid Define-XML)."""
    import_define_xml(FIXTURES / "examples" / f"{example}.xml", tmp_path / "tree")
    assert "not implemented" not in capsys.readouterr().out
    write_define_xml(tmp_path / "tree", tmp_path / "out.xml")
    assert SCHEMA.validate(etree.parse(str(tmp_path / "out.xml"))), str(
        SCHEMA.error_log
    )


def test_soft_hard_is_reported_not_silently_rewritten(tmp_path, capsys):
    """RangeCheck/@SoftHard has no meaning in Define-XML (§5.3.10.1) and isn't modelled:
    build always writes Soft, so import says so for a Hard one."""
    source = etree.parse(str(FIXTURES / "examples" / "sdtm.xml"))
    source.getroot().find(f".//{_o('RangeCheck')}").set("SoftHard", "Hard")
    source_path = tmp_path / "in.xml"
    source.write(str(source_path))
    import_define_xml(source_path, tmp_path / "tree")
    assert "SoftHard='Hard'" in capsys.readouterr().out
