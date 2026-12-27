"""stylesheets/define2-1-periodic.xsl: nothing in the define.xml gets lost on the page,
every internal link lands, and a file can't put script into the HTML."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote

import pytest
from lxml import etree

from defineyaml.html_render import STYLESHEET_DIR

ROOT = Path(__file__).resolve().parents[2]
FILES = {
    "sdtm": ROOT / "define-xml" / "examples" / "sdtm.xml",
    "adam-arm": ROOT / "define-xml" / "examples" / "adam.xml",
    "adam": ROOT / "define-xml" / "examples" / "adam.xml",
    "maximal": Path(__file__).parent / "data" / "maximal.xml",
}
NS = {
    "odm": "http://www.cdisc.org/ns/odm/v1.3",
    "def": "http://www.cdisc.org/ns/def/v2.1",
    "arm": "http://www.cdisc.org/ns/arm/v1.0",
    "xlink": "http://www.w3.org/1999/xlink",
}
HREF = f"{{{NS['xlink']}}}href"


def _load(name: str) -> etree._ElementTree:
    doc = etree.parse(str(FILES[name]))
    if name == "adam":  # the same study without Analysis Results Metadata
        for arm in doc.findall(".//arm:AnalysisResultDisplays", NS):
            arm.getparent().remove(arm)
    return doc


def _render(doc: etree._ElementTree) -> etree._Element:
    sheet = etree.XSLT(etree.parse(str(STYLESHEET_DIR / "define2-1-periodic.xsl")))
    return etree.fromstring(bytes(sheet(doc)), etree.HTMLParser(encoding="utf-8"))


def _squash(text: str) -> str:
    return " ".join(text.split())


@pytest.fixture(scope="module", params=FILES)
def rendered(request):
    doc = _load(request.param)
    return request.param, doc, _render(doc)


def test_every_text_and_term_is_on_the_page(rendered):
    _name, doc, html = rendered
    page = _squash(" ".join(html.xpath("//main//text()")))
    wanted = [
        *doc.xpath("//odm:TranslatedText[1]/text()", namespaces=NS),
        *doc.xpath("//odm:CheckValue/text()", namespaces=NS),
        *doc.xpath("//odm:FormalExpression/text() | //arm:Code/text()", namespaces=NS),
        *doc.xpath("//def:leaf/def:title/text()", namespaces=NS),
        *doc.xpath("//@CodedValue | //odm:Alias/@Name", namespaces=NS),
        *doc.xpath("//odm:ItemDef/@Name | //odm:CodeList/@Name", namespaces=NS),
        *doc.xpath("//def:Standard/@Version | //@def:Structure", namespaces=NS),
        *doc.xpath("//@AnalysisReason | //@AnalysisPurpose", namespaces=NS),
    ]
    assert [t for t in wanted if _squash(t) not in page] == []


def test_every_variable_has_one_row_and_one_origin_category(rendered):
    _name, doc, html = rendered
    for group in doc.iterfind(".//odm:ItemGroupDef", NS):
        section = html.xpath("//section[@id=$id]", id=f"ds-{group.get('OID')}")[0]
        rows = section.xpath("./table/tbody")
        assert len(rows) == len(group.findall("odm:ItemRef", NS))
        counts = section.xpath(".//div[@class='legend']/button/b/text()")
        assert sum(map(int, counts)) == len(rows)


def test_internal_links_land_and_ids_are_unique(rendered):
    _name, _doc, html = rendered
    ids = html.xpath("//@id")
    assert len(ids) == len(set(ids))
    targets = {unquote(h[1:]) for h in html.xpath("//a/@href") if h.startswith("#")}
    assert targets - set(ids) == set()
    assert not html.xpath("//*[@class='missing']")


def test_analysis_results_only_when_there_are_some(rendered):
    name, _doc, html = rendered
    assert bool(html.xpath("//*[@id='analyses']")) == (name in {"adam-arm", "maximal"})


def test_page_loads_nothing_from_outside(rendered):
    _name, _doc, html = rendered
    assert not html.xpath("//link | //img | //iframe | //script[@src]")
    assert "url(" not in html.xpath("string(//style)")


def test_an_undefined_reference_is_named(rendered):
    _name, doc, _html = rendered
    ref = doc.find(".//odm:ItemGroupDef/odm:ItemRef", NS)
    old = ref.get("ItemOID")
    ref.set("ItemOID", "IT.NOWHERE")
    try:
        missing = _render(doc).xpath("//*[@class='missing']")
    finally:
        ref.set("ItemOID", old)
    assert any("IT.NOWHERE" in "".join(m.itertext()) for m in missing)


@pytest.mark.parametrize(
    ("href", "linked"),
    [
        ("adsl.xpt", True),
        ("../m5/a:b.pdf", True),
        ("https://example.org/a.pdf", True),
        ("javascript:alert(1)", False),
        (" JavaScript:alert(1)//x", False),
        ("java\nscript:alert(1)", False),
        ("data:text/html,x", False),
    ],
)
def test_only_document_urls_become_links(href, linked):
    doc = _load("maximal")
    leaf = doc.find(".//odm:ItemGroupDef/def:leaf", NS)
    leaf.set(HREF, href)
    links = _render(doc).xpath("//section[@id='ds-IG.ADSL']//a[@class='ext']/text()")
    assert ("adsl.xpt" in links) == linked


def test_markup_in_text_stays_text():
    doc = _load("maximal")
    doc.find(".//odm:StudyName", NS).text = "</title><script>alert(1)</script>"
    html = _render(doc)
    assert "<script>alert(1)" in html.xpath("string(//h1)")
    assert not [s for s in html.xpath("//script/text()") if s.startswith("alert")]
