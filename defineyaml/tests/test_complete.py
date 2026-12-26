"""Every element and attribute the specs list survives import -> build (XMLYAML.md §1).

TABLE is what Define-XML 2.1 §5.3 (pp.61-90) and ARM 1.0 §5.3 (pp.21-33) list per
element; data/maximal.xml uses all of it, and must come back as the same document.
"""

from __future__ import annotations

import difflib
import shutil
from pathlib import Path
from typing import get_args

import pytest
import test_roundtrip as rt
from lxml import etree

from defineyaml import ct
from defineyaml.fmt import format_tree
from defineyaml.html_render import available_stylesheets, render_html
from defineyaml.io.yaml_io import dumps, load
from defineyaml.linker import LinkError, load_tree
from defineyaml.lint import run_lint
from defineyaml.models.whereclause import Comparator
from defineyaml.xml_emit import XML_LANG, XSI_NS, write_define_xml
from defineyaml.xml_import import ImportError_, import_define_xml

MAXIMAL = Path(__file__).parent / "data" / "maximal.xml"
NS = {
    "odm": rt.ODM_NS,
    "def": rt.DEF_NS,
    "arm": rt.ARM_NS,
    "xlink": rt.XLINK_NS,
    "xsi": XSI_NS,
    "xml": "http://www.w3.org/XML/1998/namespace",
}

# element: (attributes, child elements); unprefixed names are ODM's
TABLE = {
    "ODM": (
        (
            "xsi:schemaLocation ODMVersion FileType FileOID CreationDateTime AsOfDateTime "
            "Originator SourceSystem SourceSystemVersion def:Context"
        ),
        "Study",
    ),
    "Study": ("OID", "GlobalVariables MetaDataVersion"),
    "GlobalVariables": ("", "StudyName StudyDescription ProtocolName"),
    "StudyName": ("", ""),
    "StudyDescription": ("", ""),
    "ProtocolName": ("", ""),
    "MetaDataVersion": (
        "OID Name Description def:DefineVersion def:CommentOID",
        (
            "def:Standards def:AnnotatedCRF def:SupplementalDoc def:ValueListDef "
            "def:WhereClauseDef ItemGroupDef ItemDef CodeList MethodDef def:CommentDef "
            "def:leaf arm:AnalysisResultDisplays"
        ),
    ),
    "def:Standards": ("", "def:Standard"),
    "def:Standard": ("OID Name Type PublishingSet Version Status def:CommentOID", ""),
    "def:AnnotatedCRF": ("", "def:DocumentRef"),
    "def:SupplementalDoc": ("", "def:DocumentRef"),
    "def:DocumentRef": ("leafID", "def:PDFPageRef"),
    "def:PDFPageRef": ("Type PageRefs FirstPage LastPage Title", ""),
    "def:ValueListDef": ("OID", "Description ItemRef"),
    "Description": ("", "TranslatedText"),
    "TranslatedText": ("xml:lang", ""),
    "ItemRef": (
        (
            "ItemOID OrderNumber Mandatory KeySequence Role RoleCodeListOID MethodOID "
            "def:IsNonStandard def:HasNoData"
        ),
        "def:WhereClauseRef",
    ),
    "def:WhereClauseRef": ("WhereClauseOID", ""),
    "def:WhereClauseDef": ("OID def:CommentOID", "RangeCheck"),
    "RangeCheck": ("Comparator SoftHard def:ItemOID", "CheckValue"),
    "CheckValue": ("", ""),
    "ItemGroupDef": (
        (
            "OID Name Domain Purpose SASDatasetName Repeating IsReferenceData "
            "def:Structure def:ArchiveLocationID def:CommentOID def:IsNonStandard "
            "def:StandardOID def:HasNoData"
        ),
        "Description ItemRef Alias def:Class def:leaf",
    ),
    "Alias": ("Context Name", ""),
    "def:Class": ("Name", "def:SubClass"),
    "def:SubClass": ("Name ParentClass", ""),
    "ItemDef": (
        (
            "OID Name DataType Length SignificantDigits SASFieldName def:DisplayFormat "
            "def:CommentOID"
        ),
        "Description CodeListRef def:Origin def:ValueListRef Alias",
    ),
    "CodeListRef": ("CodeListOID", ""),
    "def:ValueListRef": ("ValueListOID", ""),
    "def:Origin": ("Type Source", "def:DocumentRef Description"),
    "CodeList": (
        (
            "OID Name DataType def:IsNonStandard def:StandardOID SASFormatName "
            "def:CommentOID"
        ),
        "EnumeratedItem CodeListItem ExternalCodeList Alias Description",
    ),
    "EnumeratedItem": (
        "CodedValue Rank OrderNumber def:ExtendedValue",
        "Alias Description",
    ),
    "CodeListItem": (
        "CodedValue OrderNumber Rank def:ExtendedValue",
        "Decode Alias Description",
    ),
    "Decode": ("", "TranslatedText"),
    "ExternalCodeList": ("Dictionary Version ref href", ""),
    "MethodDef": ("OID Name Type", "Description def:DocumentRef FormalExpression"),
    "FormalExpression": ("Context", ""),
    "def:CommentDef": ("OID", "Description def:DocumentRef"),
    "def:leaf": ("ID xlink:href", "def:title"),
    "def:title": ("", ""),
    "arm:AnalysisResultDisplays": ("", "arm:ResultDisplay"),
    "arm:ResultDisplay": (
        "OID Name",
        "Description def:DocumentRef arm:AnalysisResult",
    ),
    "arm:AnalysisResult": (
        "OID ParameterOID AnalysisReason AnalysisPurpose",
        "Description arm:AnalysisDatasets arm:Documentation arm:ProgrammingCode",
    ),
    "arm:AnalysisDatasets": ("def:CommentOID", "arm:AnalysisDataset"),
    "arm:AnalysisDataset": (
        "ItemGroupOID",
        "def:WhereClauseRef arm:AnalysisVariable",
    ),
    "arm:AnalysisVariable": ("ItemOID", ""),
    "arm:Documentation": ("", "Description def:DocumentRef"),
    "arm:ProgrammingCode": ("Context", "arm:Code def:DocumentRef"),
    "arm:Code": ("", ""),
}

# The element paths under which the specs allow text in several languages (p.70-71,
# ARM p.22) and page references (pp.67-68, ARM p.23-24).
TEXT_PARENTS = (
    "def:ValueListDef/Description",
    "ItemGroupDef/Description",
    "ItemDef/Description",
    "def:Origin/Description",
    "CodeListItem/Decode",
    "CodeList/Description",
    "CodeListItem/Description",
    "EnumeratedItem/Description",
    "MethodDef/Description",
    "def:CommentDef/Description",
    "arm:ResultDisplay/Description",
    "arm:AnalysisResult/Description",
    "arm:Documentation/Description",
)
PAGE_PARENTS = (
    "def:Origin",
    "MethodDef",
    "def:CommentDef",
    "arm:ResultDisplay",
    "arm:Documentation",
    "arm:ProgrammingCode",
)


def _xpath(doc: etree._ElementTree, path: str) -> list:
    steps = [s if ":" in s else f"odm:{s}" for s in path.split("/")]
    return doc.xpath("//" + "/".join(steps), namespaces=NS)


def _qname(name: str) -> str:
    prefix, _, local = name.rpartition(":")
    return f"{{{NS[prefix]}}}{local}" if prefix else local


@pytest.fixture(scope="module")
def maximal(tmp_path_factory) -> tuple[rt.RoundTrip, str]:
    base = tmp_path_factory.mktemp("maximal")
    with pytest.MonkeyPatch.context() as mp:
        printed: list[str] = []
        mp.setattr(
            "builtins.print", lambda *a, **k: printed.append(" ".join(map(str, a)))
        )
        import_define_xml(MAXIMAL, base / "define")
    write_define_xml(base / "define", base / "define.xml")
    trip = rt.RoundTrip(
        "maximal",
        MAXIMAL,
        etree.parse(str(MAXIMAL)),
        etree.parse(str(base / "define.xml")),
        base / "define",
    )
    return trip, "\n".join(printed)


def test_maximal_document_is_valid_and_uses_the_whole_table():
    doc = etree.parse(str(MAXIMAL))
    rt._SCHEMA.assertValid(doc)
    unused = []
    for name, (attributes, children) in TABLE.items():
        elements = _xpath(doc, name)
        unused += [] if elements else [name]
        unused += [
            f"{name}/@{a}"
            for a in attributes.split()
            if not any(_qname(a) in e.attrib for e in elements)
        ]
        unused += [
            f"{name}/{c}" for c in children.split() if not _xpath(doc, f"{name}/{c}")
        ]
    unused += [
        f"{p}: one language"
        for p in TEXT_PARENTS
        if not any(len(e) > 1 for e in _xpath(doc, p))
    ]
    unused += [
        f"{p}: no page reference"
        for p in PAGE_PARENTS
        if not _xpath(doc, f"{p}/def:DocumentRef/def:PDFPageRef")
    ]
    assert not unused


@pytest.mark.parametrize(
    ("path", "attribute", "values"),
    [
        ("def:Origin", "Type", ct.ORIGIN_TYPES),
        ("def:Origin", "Source", ct.ORIGIN_SOURCES),
        ("RangeCheck", "Comparator", get_args(Comparator)),
        ("def:Standard", "Type", ct.STANDARD_TYPES),
        ("def:Standard", "Status", ct.STANDARD_STATUSES),
        ("def:PDFPageRef", "Type", ("PhysicalRef", "NamedDestination")),
        ("MethodDef", "Type", ct.DEFINE_METHOD_TYPES),
    ],
)
def test_every_closed_value_appears(path, attribute, values):
    found = {e.get(attribute) for e in _xpath(etree.parse(str(MAXIMAL)), path)}
    assert set(values) <= found


def test_import_drops_nothing(maximal):
    trip, printed = maximal
    assert "not implemented" not in printed
    assert not format_tree(trip.dest_tree, check=True).changed


def _canonical(doc: etree._ElementTree) -> str:
    """The whole document, stylesheet PI included, without comments and indentation."""
    parser = etree.XMLParser(remove_blank_text=True, remove_comments=True)
    clean = etree.fromstring(etree.tostring(doc), parser).getroottree()
    return etree.tostring(clean, method="c14n").decode().replace("><", ">\n<")


def test_the_rebuilt_document_is_the_same(maximal):
    trip, _ = maximal
    old, new = _canonical(trip.original), _canonical(trip.rebuilt)
    assert old == new, "\n".join(
        difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="")
    )


def test_it_passes_the_round_trip_gate(maximal):
    trip, _ = maximal
    for name, check in vars(rt).items():
        if not name.startswith("test_"):
            continue
        cases = [
            m.args[1]
            for m in getattr(check, "pytestmark", [])
            if m.name == "parametrize"
        ]
        for values in cases[0] if cases else [()]:
            check(trip, *values)


# -- languages ------------------------------------------------------------------------


def test_translations_are_in_the_tree(maximal):
    trip, _ = maximal
    tree = load_tree(trip.dest_tree)
    age = next(v for v in tree.datasets["ADSL"][1].variables if v.name == "AGE")
    assert age.label == "Age"
    assert age.translations == {"label": {"lt": "Amžius"}}
    # "no" is a language here, not YAML 1.1's false
    assert tree.datasets["ADLB"][1].translations["label"] == {"no": "Laboratorium"}


@pytest.mark.parametrize("language", ["de", "en-GB"])
def test_a_file_wholly_in_another_language_round_trips(tmp_path, language):
    doc = etree.parse(str(rt.EXAMPLES["adam"]))
    for text in doc.iter(rt._o("TranslatedText")):
        text.set(XML_LANG, language)
    doc.write(tmp_path / "in.xml")
    import_define_xml(tmp_path / "in.xml", tmp_path / "define")
    assert load_tree(tmp_path / "define").study.odm.language == language
    write_define_xml(tmp_path / "define", tmp_path / "out.xml")
    out = etree.parse(str(tmp_path / "out.xml"))
    assert {t.get(XML_LANG) for t in out.iter(rt._o("TranslatedText"))} == {language}
    rules = {f.rule for f in run_lint(tmp_path / "define")}
    assert ("submission-language" in rules) == (language == "de")


@pytest.fixture
def tree(maximal, tmp_path) -> Path:
    return Path(shutil.copytree(maximal[0].dest_tree, tmp_path / "define"))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"translations": {"label": {"en": "x"}}}, "odm.language"),
        ({"translations": {"label": {"EN": "x"}}}, "odm.language"),
        ({"translations": {"label": {"not a tag": "x"}}}, "language tag"),
        ({"translations": {"label": {"lt": "a", "LT": "b"}}}, "one text per language"),
        ({"translations": {"length": {"lt": "x"}}}, "not one of"),
        ({"label": ""}, "no text to translate"),
    ],
)
def test_bad_translations_fail_build_and_lint(tree, tmp_path, change, message):
    path = tree / "datasets" / "adsl.yaml"
    data = load(path)
    next(v for v in data["variables"] if v["name"] == "AGE").update(change)
    path.write_text(dumps(data), encoding="utf-8")
    with pytest.raises(LinkError, match=message):
        write_define_xml(tree, tmp_path / "out.xml")
    assert any(f.severity == "error" and message in f.message for f in run_lint(tree))


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ('<TranslatedText xml:lang="lt">x</TranslatedText>', "more than one lt"),
        ('<TranslatedText xml:lang="en">x</TranslatedText>', "more than one en"),
    ],
)
def test_a_repeated_language_stops_the_import(tmp_path, capsys, extra, message):
    text = MAXIMAL.read_text(encoding="utf-8")
    old = '<TranslatedText xml:lang="lt">Amžius</TranslatedText>'
    (tmp_path / "in.xml").write_text(text.replace(old, old + extra), encoding="utf-8")
    with pytest.raises(ImportError_):
        import_define_xml(tmp_path / "in.xml", tmp_path / "define")
    assert message in capsys.readouterr().out


@pytest.mark.parametrize("stylesheet", available_stylesheets())
def test_stylesheets_show_the_plain_text_only(maximal, stylesheet):
    html = render_html(maximal[0].dest_tree, stylesheet).decode()
    assert "Amžius" not in html and "Moteris" not in html
    assert "Female" in html


def test_force_lang_en_keeps_what_it_can(tmp_path, capsys):
    text = MAXIMAL.read_text(encoding="utf-8")
    old = '<TranslatedText xml:lang="en">Female</TranslatedText>'
    (tmp_path / "in.xml").write_text(text.replace(old, ""), encoding="utf-8")
    with pytest.raises(ImportError_):
        import_define_xml(tmp_path / "in.xml", tmp_path / "define")
    assert "xml:lang='lt' without 'en'" in capsys.readouterr().out
    import_define_xml(tmp_path / "in.xml", tmp_path / "define", force_lang_en=True)
    tree = load_tree(tmp_path / "define")
    female = tree.codelists["SEX"][1].terms[0]
    assert female.decode == "Moteris"
    assert female.translations == {"description": {"lt": "Moteriškoji lytis"}}
