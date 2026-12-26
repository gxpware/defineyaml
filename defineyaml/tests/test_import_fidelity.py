"""Valid Define-XML survives `define import` -> `define build`; what can't is reported,
never silently changed or dropped. Also: names and OIDs from an XML file never become
paths outside the tree. One test or group per finding of the 2026-12 audit.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest
from lxml import etree

from defineyaml import oid as oidmod
from defineyaml.io.yaml_io import dump, load
from defineyaml.linker import LinkError
from defineyaml.lint import run_lint
from defineyaml.tree import NotFoundError, read_object, save_object, validate
from defineyaml.xml_emit import render_xml_bytes, write_define_xml
from defineyaml.xml_import import import_define_xml

FIXTURES = Path(__file__).resolve().parents[2] / "define-xml"
NATIVE = Path(__file__).resolve().parents[1] / "examples" / "define"
SCHEMA = etree.XMLSchema(
    etree.parse(str(FIXTURES / "schema" / "cdisc-arm-1.0" / "arm1-0-0.xsd"))
)
ODM = "http://www.cdisc.org/ns/odm/v1.3"
DEF = "http://www.cdisc.org/ns/def/v2.1"
ARM = "http://www.cdisc.org/ns/arm/v1.0"
XML = "http://www.w3.org/XML/1998/namespace"


def _o(t: str) -> str:
    return f"{{{ODM}}}{t}"


def _d(t: str) -> str:
    return f"{{{DEF}}}{t}"


def _a(t: str) -> str:
    return f"{{{ARM}}}{t}"


def _example(name: str = "sdtm") -> etree._Element:
    return etree.parse(str(FIXTURES / "examples" / f"{name}.xml")).getroot()


def _mdv(root: etree._Element) -> etree._Element:
    return root.find(f".//{_o('MetaDataVersion')}")


def _item(root, oid: str) -> etree._Element:
    return _mdv(root).find(f"{_o('ItemDef')}[@OID='{oid}']")


def _valid(xml: bytes) -> etree._Element:
    doc = etree.fromstring(xml)
    assert SCHEMA.validate(doc), [e.message for e in SCHEMA.error_log][:3]
    return doc


def _import(root: etree._Element, tmp_path: Path, **kw) -> Path:
    source = tmp_path / "in.xml"
    source.write_bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
    import_define_xml(source, tmp_path / "out" / "define", **kw)
    return tmp_path / "out" / "define"


def _round_trip(root, tmp_path: Path, **kw) -> etree._Element:
    _valid(etree.tostring(root))  # the input must be what the test claims: valid
    return _valid(render_xml_bytes(_import(root, tmp_path, **kw)))


def _native(tmp_path: Path) -> Path:
    return Path(shutil.copytree(NATIVE, tmp_path / "define"))


def _edit(tree: Path, rel: str, change) -> None:
    data = load(tree / rel)
    change(data)
    dump(data, tree / rel)


def _rename_ids(root, old: str, new: str) -> None:
    for el in root.iter(etree.Element):
        for attr, value in el.attrib.items():
            if value == old:
                el.set(attr, new)


# -- 1. names and OIDs never become paths outside the tree ----------------------


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("name", "../../escaped"),
        ("name", "..\\..\\escaped"),
        ("name", "/escaped"),
        ("name", "C:\\escaped"),
        ("comment", "COM./../escaped"),
        ("comment", "COM.a/../../../../escaped"),
        ("dataset", "../../escaped"),
    ],
)
def test_hostile_names_stay_inside_the_destination(tmp_path, kind, text):
    root = _example()
    mdv = _mdv(root)
    if kind == "name":
        mdv.find(_o("CodeList")).set("Name", text)
    elif kind == "dataset":
        mdv.findall(_o("ItemGroupDef"))[1].set("Name", text)
    else:
        _rename_ids(root, mdv.find(_d("CommentDef")).get("OID"), text)
    out = _import(root, tmp_path)
    written = [p for p in tmp_path.rglob("*escaped*") if p.is_file()]
    assert written
    assert all(p.is_relative_to(out) for p in written)
    assert not list(out.parent.glob("*escaped*"))


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("Planned Arm Code", "planned arm code"),
        ("Severity/Intensity (x)", "severity/intensity (x)"),
        ("../../x", "x"),
        ("con", "con_"),
        ("NUL.x", "nul_.x"),
        ("com1/a", "com1_/a"),
        ('a:b*c?"<>|', "a-b-c-"),
        ("Étude", "etude"),
    ],
)
def test_file_key(text, key):
    assert oidmod.file_key(text) == key


def test_file_key_of_a_name_without_ascii_is_deterministic_and_sluggable():
    key = oidmod.file_key("単位")
    assert key == oidmod.file_key("単位") != oidmod.file_key("量")
    assert oidmod.path_to_slug(key)
    assert oidmod.slugify("単位") == oidmod.slugify("単位") != oidmod.slugify("量")
    with pytest.raises(ValueError, match="empty"):
        oidmod.slugify("--")


@pytest.mark.parametrize("key", ["/tmp/x", "../x", "a/../../x", "a\\..\\x", ""])
def test_tree_rejects_keys_that_leave_their_folder(tmp_path, key):
    tree = _native(tmp_path)
    (tmp_path / "x.yaml").write_text("description: outside\n")
    with pytest.raises(NotFoundError):
        read_object(tree, "comments", key)
    with pytest.raises(NotFoundError):
        save_object(tree, "comments", key, {"description": "written"})


# -- 2. two objects, one file key -----------------------------------------------


@pytest.mark.parametrize("second", ["COM.X-Y", "COM.x.y", "C1.X.Y", "COM.X__Y"])
def test_comments_with_one_file_key_are_both_kept(tmp_path, second):
    root = _example()
    a, b = (el.get("OID") for el in _mdv(root).findall(_d("CommentDef"))[:2])
    _rename_ids(root, a, "COM.X.Y")
    _rename_ids(root, b, second)
    before = {
        el.get("OID"): el.findtext(f"{_o('Description')}/{_o('TranslatedText')}")
        for el in _mdv(root).findall(_d("CommentDef"))
    }
    used = [el.get(_d("CommentOID")) for el in root.iter(etree.Element)]
    out = _round_trip(root, tmp_path)
    after = {
        el.get("OID"): el.findtext(f"{_o('Description')}/{_o('TranslatedText')}")
        for el in _mdv(out).findall(_d("CommentDef"))
    }
    assert after == before
    assert sorted(filter(None, used)) == sorted(
        filter(None, (el.get(_d("CommentOID")) for el in out.iter(etree.Element)))
    )


def test_where_clauses_and_methods_with_one_file_key(tmp_path):
    root = _example()
    mdv = _mdv(root)
    wc = [el.get("OID") for el in mdv.findall(_d("WhereClauseDef"))[:2]]
    mt = [el.get("OID") for el in mdv.findall(_o("MethodDef"))[:2]]
    for old, new in zip(wc + mt, ["WC.A__B", "WC.A.B", "MT.A.B", "MT.a-b"]):
        _rename_ids(root, old, new)
    out = _mdv(_round_trip(root, tmp_path))
    oids = {el.get("OID") for el in out}
    assert {"WC.A__B", "WC.A.B", "MT.A.B", "MT.a-b"} <= oids


# -- 3. names that share a slug --------------------------------------------------


def _two_codelists(root, first: str, second: str) -> list[str]:
    lists = _mdv(root).findall(_o("CodeList"))[:2]
    for cl, name in zip(lists, (first, second)):
        cl.set("Name", name)
    return [cl.get("OID") for cl in lists]


@pytest.mark.parametrize(
    ("first", "second"),
    [("Unit", "UNIT"), ("Unit (mg)", "Unit mg"), ("単位", "量")],
)
def test_codelists_sharing_a_slug_survive(tmp_path, first, second):
    root = _example()
    oids = _two_codelists(root, first, second)

    def refs(doc):
        return {
            el.get("OID"): el.find(_o("CodeListRef")).get("CodeListOID")
            for el in doc.iter(_o("ItemDef"))
            if el.find(_o("CodeListRef")) is not None
        }

    out = _round_trip(root, tmp_path)
    names = {el.get("OID"): el.get("Name") for el in _mdv(out).findall(_o("CodeList"))}
    assert [names[o] for o in oids] == [first, second]
    assert refs(out) == refs(root)
    lint = run_lint(tmp_path / "out" / "define")
    assert not [f for f in lint if f.rule in ("xref", "slug-collision")]
    assert not [f for f in lint if f.rule == "orphan" and "UNIT" in f.message]


def test_a_reference_by_a_shared_name_is_an_error(tmp_path):
    tree = _native(tmp_path)
    data = load(tree / "codelists" / "sex.yaml")
    for stem, name, oid in (("u1", "Unit (mg)", "CL.U1"), ("u2", "Unit mg", "CL.U2")):
        dump({**data, "name": name, "oid": oid}, tree / "codelists" / f"{stem}.yaml")
    _edit(
        tree, "datasets/dm.yaml", lambda d: d["variables"][0].update(codelist="unit mg")
    )
    with pytest.raises(LinkError, match=r"ambiguous.*oid"):
        render_xml_bytes(tree)


@pytest.mark.parametrize(
    "rel", ["codelists/sex.yaml", "datasets/dm.yaml", "valuelists/adlb__aval.yaml"]
)
def test_two_files_with_one_name_are_an_error_naming_both(tmp_path, rel):
    tree = _native(tmp_path)
    copy_rel = rel.replace(".yaml", "-copy.yaml")
    shutil.copy(tree / rel, tree / copy_rel)
    with pytest.raises(LinkError) as exc:
        render_xml_bytes(tree)
    assert Path(rel).name in str(exc.value)
    assert Path(copy_rel).name in str(exc.value)


# -- 4. XSD-invalid output --------------------------------------------------------

_INLINE = [{"variable": "DM.SEX", "comparator": "EQ", "values": ["M"]}]


def test_inline_where_clauses_follow_the_last_value_list(tmp_path):
    tree = _native(tmp_path)
    for variable in ("SEX", "ARMCD"):
        item = {"name": variable, "label": variable, "type": "text", "length": 1}
        dump(
            {
                "dataset": "DM",
                "variable": variable,
                "entries": [
                    {"name": "A", "where": copy.deepcopy(_INLINE), "item": item}
                ],
            },
            tree / "valuelists" / f"dm__{variable.lower()}.yaml",
        )
    _edit(
        tree,
        "analysis-results/t14-2-1.yaml",
        lambda d: d["results"][1]["datasets"][0].update(
            where=[{"variable": "ADLB.PARAMCD", "comparator": "EQ", "values": ["ALT"]}]
        ),
    )
    _valid(render_xml_bytes(tree))


def test_same_as_within_one_dataset_is_an_error(tmp_path):
    tree = _native(tmp_path)
    _edit(
        tree,
        "datasets/dm.yaml",
        lambda d: d["variables"].append(
            {"name": "SEX2", "label": "x", "type": "text", "same_as": "DM.SEX"}
        ),
    )
    with pytest.raises(LinkError, match="twice"):
        render_xml_bytes(tree)


def test_import_reports_a_repeated_item_ref(tmp_path, capsys):
    root = _example()
    group = _mdv(root).find(_o("ItemGroupDef"))
    ref = group.find(_o("ItemRef"))
    ref.addnext(copy.deepcopy(ref))
    _valid(render_xml_bytes(_import(root, tmp_path)))
    assert "second ItemRef" in capsys.readouterr().out


def test_sas_names_are_omitted_where_the_name_is_not_one(tmp_path):
    root = _example()
    item = _item(root, "IT.DM.AGE")
    item.set("Name", "SODIUM_NRIND")
    del item.attrib["SASFieldName"]
    group = _mdv(root).find(f"{_o('ItemGroupDef')}[@Name='TS']")
    group.set("Name", "TRIAL_SUMMARY")
    del group.attrib["SASDatasetName"]
    out = _round_trip(root, tmp_path)
    assert "SASFieldName" not in _item(out, "IT.DM.AGE").attrib
    group = _mdv(out).find(f"{_o('ItemGroupDef')}[@Name='TRIAL_SUMMARY']")
    assert "SASDatasetName" not in group.attrib


# -- 5. def:PDFPageRef/@Type -------------------------------------------------------


def _birth_page(root) -> etree._Element:
    return _item(root, "IT.DM.BRTHDTC").find(
        f"{_d('Origin')}/{_d('DocumentRef')}/{_d('PDFPageRef')}"
    )


@pytest.mark.parametrize(
    "attrs",
    [
        {"Type": "NamedDestination", "PageRefs": "12"},
        {"Type": "PhysicalRef", "PageRefs": "7,8"},
        {"Type": "PhysicalRef", "PageRefs": "3-5 9"},
        {"Type": "PhysicalRef", "PageRefs": "007"},
        {"Type": "NamedDestination", "FirstPage": "2", "LastPage": "5"},
    ],
)
@pytest.mark.parametrize("copies", [1, 2])
def test_page_reference_type_survives(tmp_path, attrs, copies):
    root = _example()
    page = _birth_page(root)
    page.attrib.clear()
    page.attrib.update(attrs)
    if copies == 2:
        page.addnext(copy.deepcopy(page))
    out = _round_trip(root, tmp_path)
    ref = _item(out, "IT.DM.BRTHDTC").find(f"{_d('Origin')}/{_d('DocumentRef')}")
    assert [dict(p.attrib) for p in ref] == [attrs] * copies


@pytest.mark.parametrize(
    ("attrs", "reported"),
    [
        ({"Type": "PhysicalRef", "FirstPage": "2"}, "FirstPage='2'"),
        ({"Type": "PhysicalRef", "Title": "only title"}, "only title"),
        (
            {"Type": "PhysicalRef", "PageRefs": "9", "FirstPage": "2", "LastPage": "5"},
            "PageRefs='9'",
        ),
    ],
)
def test_page_reference_data_that_cannot_be_kept_is_reported(
    tmp_path, capsys, attrs, reported
):
    root = _example()
    page = _birth_page(root)
    page.attrib.clear()
    page.attrib.update(attrs)
    _valid(render_xml_bytes(_import(root, tmp_path)))
    assert reported in capsys.readouterr().out


# -- 6. shared definitions ---------------------------------------------------------


@pytest.mark.parametrize("owner", ["value list", "dataset"])
def test_an_item_def_shared_with_a_value_list_survives(tmp_path, owner):
    root = _example()
    first, second = _mdv(root).findall(_d("ValueListDef"))[:2]
    if owner == "value list":
        extra = copy.deepcopy(first.find(_o("ItemRef")))
        extra.set("OrderNumber", "99")
        second.append(extra)
        shared, holder = extra.get("ItemOID"), second.get("OID")
    else:
        first.find(_o("ItemRef")).set("ItemOID", "IT.DM.AGE")
        shared, holder = "IT.DM.AGE", first.get("OID")
    out = _mdv(_round_trip(root, tmp_path))
    refs = out.find(f"{_d('ValueListDef')}[@OID='{holder}']")
    assert shared in [r.get("ItemOID") for r in refs.findall(_o("ItemRef"))]
    assert len(out.findall(f"{_o('ItemDef')}[@OID='{shared}']")) == 1


def test_split_datasets_sharing_item_defs_need_no_join_comment(tmp_path):
    tree = _native(tmp_path)
    base = load(tree / "datasets" / "dm.yaml")
    shared = {"name": "SEX", "label": "Sex", "type": "text", "same_as": "DM.SEX"}
    own = {"name": "DMONLY", "label": "x", "type": "text", "length": 1}
    dump(
        {
            "name": "DMX",
            "label": "split",
            "structure": base["structure"],
            "purpose": "Tabulation",
            "variables": [shared, own],
        },
        tree / "datasets" / "dmx.yaml",
    )
    dump(
        {
            "conditions": [
                {"variable": "DM.SEX", "comparator": "EQ", "values": ["M"]},
                {"variable": "DMX.DMONLY", "comparator": "EQ", "values": ["1"]},
            ]
        },
        tree / "whereclauses" / "split.yaml",
    )
    _valid(render_xml_bytes(tree))


# -- 7. KeySequence on value-level items -------------------------------------------


def test_value_level_key_sequence_survives(tmp_path):
    root = _example()
    ref = _mdv(root).find(f"{_d('ValueListDef')}/{_o('ItemRef')}")
    ref.set("KeySequence", "9")
    out = _round_trip(root, tmp_path)
    found = _mdv(out).find(
        f"{_d('ValueListDef')}/{_o('ItemRef')}[@ItemOID='{ref.get('ItemOID')}']"
    )
    assert found.get("KeySequence") == "9"


# -- 8. language --------------------------------------------------------------------


def _decode(root) -> etree._Element:
    return _mdv(root).find(f"{_o('CodeList')}/{_o('CodeListItem')}/{_o('Decode')}")


def test_a_german_decode_is_refused(tmp_path):
    root = _example()
    _decode(root).find(_o("TranslatedText")).set(f"{{{XML}}}lang", "de")
    with pytest.raises(Exception, match="TranslatedText"):
        _import(root, tmp_path)


@pytest.mark.parametrize("where", ["decode", "description"])
def test_en_gb_is_imported_as_english_and_reported(tmp_path, capsys, where):
    root = _example()
    parent = (
        _decode(root)
        if where == "decode"
        else _item(root, "IT.DM.AGE").find(_o("Description"))
    )
    text = parent.find(_o("TranslatedText"))
    text.set(f"{{{XML}}}lang", "en-GB")
    expected = text.text
    out = _round_trip(root, tmp_path)
    log = capsys.readouterr().out
    assert "en-GB" in log
    assert "discarded" not in log
    assert expected in [t.text for t in out.iter(_o("TranslatedText"))]


# -- 9. Rank is not a display order ---------------------------------------------------


@pytest.mark.parametrize("ranks", ["descending", "tied"])
def test_rank_without_order_number_keeps_document_order(tmp_path, ranks):
    root = _example()
    cl = next(
        c
        for c in _mdv(root).findall(_o("CodeList"))
        if c.find(_o("CodeListItem")) is not None
    )
    terms = cl.findall(_o("CodeListItem"))
    for i, term in enumerate(terms):
        term.attrib.pop("OrderNumber", None)
        term.set("Rank", str(len(terms) - i) if ranks == "descending" else "1")
    out = _round_trip(root, tmp_path)
    result = _mdv(out).find(f"{_o('CodeList')}[@OID='{cl.get('OID')}']")
    assert [t.get("CodedValue") for t in result.findall(_o("CodeListItem"))] == [
        t.get("CodedValue") for t in terms
    ]


# -- 10. reported, not silently dropped ------------------------------------------------


def _orphan_item(root):
    item = copy.deepcopy(_item(root, "IT.DM.AGE"))
    item.set("OID", "IT.ORPHAN")
    _item(root, "IT.DM.AGE").addnext(item)


def _dataset_where_clause(root):
    ref = _mdv(root).find(f"{_o('ItemGroupDef')}/{_o('ItemRef')}")
    wc = _mdv(root).find(_d("WhereClauseDef")).get("OID")
    etree.SubElement(ref, _d("WhereClauseRef"), WhereClauseOID=wc)


def _acrf_pages(root):
    ref = _mdv(root).find(f"{_d('SupplementalDoc')}/{_d('DocumentRef')}")
    for page in "12":
        etree.SubElement(ref, _d("PDFPageRef"), Type="PhysicalRef", PageRefs=page)


def _outside_leaf(root):
    group = _mdv(root).find(_o("ItemGroupDef"))
    leaf = group.find(_d("leaf"))
    group.remove(leaf)
    _mdv(root).findall(_d("leaf"))[-1].addnext(leaf)


def _two_term_descriptions(root):
    term = _mdv(root).find(f"{_o('CodeList')}/{_o('EnumeratedItem')}")
    for text in ("first", "second"):
        description = etree.SubElement(term, _o("Description"))
        etree.SubElement(description, _o("TranslatedText")).text = text


@pytest.mark.parametrize(
    ("change", "reported"),
    [
        (_orphan_item, "IT.ORPHAN"),
        (_dataset_where_clause, "WhereClauseRef"),
        (_acrf_pages, "PDFPageRef"),
        (_outside_leaf, "ArchiveLocationID"),
        (_two_term_descriptions, "first of a term's"),
    ],
)
def test_dropped_content_is_reported(tmp_path, capsys, change, reported):
    root = _example()
    change(root)
    _valid(etree.tostring(root))
    _import(root, tmp_path)
    assert reported in capsys.readouterr().out


# -- 11. dataset leaf IDs -------------------------------------------------------------


def test_dataset_leaf_id_survives_with_the_references_to_it(tmp_path):
    root = _example()
    mdv = _mdv(root)
    group = mdv.find(f"{_o('ItemGroupDef')}[@Name='DM']")
    group.set(_d("ArchiveLocationID"), "leaf.dm")
    group.find(_d("leaf")).set("ID", "leaf.dm")
    etree.SubElement(mdv.find(_d("CommentDef")), _d("DocumentRef"), leafID="leaf.dm")
    out = _mdv(_round_trip(root, tmp_path))
    group = out.find(f"{_o('ItemGroupDef')}[@Name='DM']")
    assert group.get(_d("ArchiveLocationID")) == "leaf.dm"
    assert group.find(_d("leaf")).get("ID") == "leaf.dm"
    lint = run_lint(tmp_path / "out" / "define")
    assert not [f for f in lint if f.rule == "unresolved-oid-ref"]


# -- 12. optional elements -------------------------------------------------------------


def test_value_list_item_ref_without_where_clause(tmp_path):
    root = _example()
    ref = _mdv(root).find(f"{_d('ValueListDef')}/{_o('ItemRef')}")
    ref.remove(ref.find(_d("WhereClauseRef")))
    out = _round_trip(root, tmp_path)
    assert not [
        el for el in out.iter(_d("WhereClauseDef")) if el.find(_o("RangeCheck")) is None
    ]
    lint = run_lint(tmp_path / "out" / "define")
    assert [f for f in lint if f.rule == "valuelist-where"]


@pytest.mark.parametrize("tag", ["ItemDef", "ItemGroupDef"])
def test_a_missing_description_stays_missing(tmp_path, tag):
    root = _example()
    el = _mdv(root).find(_o(tag))
    el.remove(el.find(_o("Description")))
    out = _round_trip(root, tmp_path)
    result = _mdv(out).find(f"{_o(tag)}[@OID='{el.get('OID')}']")
    assert result.find(_o("Description")) is None


# -- 13. ARM ----------------------------------------------------------------------------


def test_two_analysis_datasets_on_one_dataset_need_no_join_comment(tmp_path):
    root = _example("adam")
    datasets = next(root.iter(_a("AnalysisDatasets")))
    datasets.attrib.pop(_d("CommentOID"), None)
    for extra in datasets[1:]:
        datasets.remove(extra)
    datasets.append(copy.deepcopy(datasets[0]))
    out = _round_trip(root, tmp_path)
    assert len(next(out.iter(_a("AnalysisDatasets")))) == 2


def test_analysis_variable_on_a_value_level_item_keeps_its_oid(tmp_path):
    root = _example("adam")
    item = _mdv(root).find(f"{_d('ValueListDef')}/{_o('ItemRef')}").get("ItemOID")
    next(root.iter(_a("AnalysisVariable"))).set("ItemOID", item)
    out = _round_trip(root, tmp_path)
    assert next(out.iter(_a("AnalysisVariable"))).get("ItemOID") == item


def test_programming_code_with_a_context_only(tmp_path):
    root = _example("adam")
    code = next(root.iter(_a("ProgrammingCode")))
    for child in list(code):
        code.remove(child)
    out = _round_trip(root, tmp_path)
    result = next(out.iter(_a("ProgrammingCode")))
    assert (result.get("Context"), len(result)) == (code.get("Context"), 0)


# -- 14. orphan warnings -------------------------------------------------------------


def test_inline_where_clauses_are_not_orphans(tmp_path, capsys):
    tree = _native(tmp_path)
    _edit(
        tree,
        "valuelists/adlb__aval.yaml",
        lambda d: d["entries"][0].update(
            where=copy.deepcopy(_INLINE), comment="adsl__usubjid"
        ),
    )
    write_define_xml(tree, tmp_path / "define.xml")
    assert "orphan whereclause 'ADLB" not in capsys.readouterr().out


# -- the editor's save keeps the new keys -------------------------------------------


def test_new_keys_validate_and_save(tmp_path):
    tree = _native(tmp_path)
    data = load(tree / "datasets" / "dm.yaml")
    data["leaf"] = {"href": "dm.xpt", "oid": "leaf.dm"}
    data["variables"][0]["origin"] = {
        "type": "Collected",
        "document": "acrf",
        "pages": [12],
        "pages_type": "NamedDestination",
    }
    save_object(tree, "datasets", "dm", data)
    saved = read_object(tree, "datasets", "dm")
    assert saved["leaf"]["oid"] == "leaf.dm"
    assert saved["variables"][0]["origin"]["pages_type"] == "NamedDestination"
    validate(
        "valuelists",
        {
            "dataset": "DM",
            "variable": "SEX",
            "entries": [
                {
                    "name": "A",
                    "item": {
                        "name": "A",
                        "label": "A",
                        "type": "text",
                        "same_as": "DM.SEX",
                        "key_sequence": 1,
                    },
                }
            ],
        },
    )
