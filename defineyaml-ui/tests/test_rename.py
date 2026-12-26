"""rename.py: renaming an object or a variable rewrites every reference, so the tree
still builds - checked by a real build (render_xml_bytes) of a copy of the example tree,
not just by inspecting strings - and comments in rewritten files survive."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi import HTTPException

from defineyaml import tree
from defineyaml.xml_emit import render_xml_bytes
from defineyaml_editor import rename
from defineyaml_ui.server import create_app

EXAMPLE = Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"


@pytest.fixture
def root(tmp_path):
    dst = tmp_path / "define"
    shutil.copytree(EXAMPLE, dst)
    render_xml_bytes(dst)  # the starting tree builds
    return dst


def test_rename_codelist_rewrites_codelist_refs(root):
    result = rename.rename_object(
        root, "codelists", "ny", new_name="NOYES", new_key="noyes"
    )
    assert result["key"] == "noyes"
    assert not (root / "codelists" / "ny.yaml").exists()
    assert tree.read_object(root, "codelists", "noyes")["name"] == "NOYES"
    assert (
        "# -> CL.NY" in (root / "codelists" / "noyes.yaml").read_text()
    )  # comment kept
    assert {u["key"] for u in result["updated"]} >= {"adsl", "ADAE"}
    adsl = (root / "datasets" / "adsl.yaml").read_text()
    assert "codelist: NOYES" in adsl and "codelist: NY" not in adsl
    xml = render_xml_bytes(root).decode()
    assert 'OID="CL.NOYES"' in xml and 'CL.NY"' not in xml


def test_move_method_rewrites_method_refs(root):
    result = rename.rename_object(
        root, "methods", "adsl/trtsdt", new_key="shared/trt-start"
    )
    assert (root / "methods" / "shared" / "trt-start.yaml").exists()
    assert not (root / "methods" / "adsl" / "trtsdt.yaml").exists()
    assert result["updated"]
    adsl = (root / "datasets" / "adsl.yaml").read_text()
    assert "method: shared/trt-start" in adsl and "adsl/trtsdt" not in adsl
    assert "MT.SHARED.TRT.START" in render_xml_bytes(root).decode()


def test_move_where_clause_and_comment(root):
    rename.rename_object(root, "whereclauses", "alt-week24", new_key="alt-wk24")
    rename.rename_object(root, "comments", "join-adsl-adlb", new_key="joins/adsl-adlb")
    text = (root / "analysis-results" / "t14-2-1.yaml").read_text()
    assert "where: alt-wk24" in text
    assert "join_comment: joins/adsl-adlb" in text
    assert (
        "# required whenever >1 dataset" in text
    )  # comment on a rewritten line survives
    render_xml_bytes(root)


def test_rename_dataset_rewrites_dotted_and_dataset_refs(root):
    rename.rename_object(root, "datasets", "adlb", new_name="ADLBC")
    vl = tree.read_object(root, "valuelists", "adlb__aval")
    assert vl["dataset"] == "ADLBC"
    ar = tree.read_object(root, "analysis_results", "t14-2-1")
    assert ar["results"][0]["parameter"] == "ADLBC.PARAMCD"
    assert ar["results"][0]["datasets"][0]["dataset"] == "ADLBC"
    wc = tree.read_object(root, "whereclauses", "alt-week24")
    assert all(c["variable"].startswith("ADLBC.") for c in wc["conditions"])
    xml = render_xml_bytes(root).decode()
    assert 'OID="IG.ADLBC"' in xml and "IT.ADLB." not in xml


def test_rename_dataset_updates_dataset_order_and_predecessors(root):
    study = tree.read_object(root, "study", "study")
    study["dataset_order"] = ["ADSL", "ADLB"]
    tree.save_object(root, "study", "study", study)
    rename.rename_object(root, "datasets", "adsl", new_name="ADSUBJ")
    assert tree.read_object(root, "study", "study")["dataset_order"] == [
        "ADSUBJ",
        "ADLB",
    ]
    adae = tree.read_object(root, "datasets", "ADAE")
    sources = [
        v["origin"]["source"]
        for v in adae["variables"]
        if isinstance(v.get("origin"), dict)
        and v["origin"].get("type") == "Predecessor"
    ]
    assert sources and all(s.startswith("ADSUBJ.") for s in sources)
    render_xml_bytes(root)


def test_rename_variable_rewrites_every_kind_of_ref(root):
    result = rename.rename_variable(root, "adlb", "PARAMCD", "PRMCD")
    ds = tree.read_object(root, "datasets", "adlb")
    assert "PRMCD" in [v["name"] for v in ds["variables"]]
    assert "PARAMCD" not in [v["name"] for v in ds["variables"]]
    assert {u["kind"] for u in result["updated"]} >= {"datasets", "analysis_results"}
    ar = tree.read_object(root, "analysis_results", "t14-2-1")
    assert ar["results"][0]["parameter"] == "ADLB.PRMCD"
    assert "IT.ADLB.PRMCD" in render_xml_bytes(root).decode()


def test_rename_value_list_variable_and_analysis_variables(root):
    rename.rename_variable(root, "adlb", "AVAL", "AVALN")
    assert tree.read_object(root, "valuelists", "adlb__aval")["variable"] == "AVALN"
    ds = tree.read_object(root, "datasets", "adlb")
    assert (
        next(v for v in ds["variables"] if v["name"] == "AVALN")["valuelist"] == "AVALN"
    )
    ar = tree.read_object(root, "analysis_results", "t14-2-1")
    assert "AVALN" in ar["results"][0]["datasets"][0]["variables"]
    render_xml_bytes(root)


@pytest.mark.parametrize(
    ("call", "match"),
    [
        (
            lambda r: rename.rename_object(r, "codelists", "ny", new_name="SEX"),
            "already exists",
        ),
        (
            lambda r: rename.rename_object(r, "codelists", "ny", new_key="sex"),
            "already exists",
        ),
        (
            lambda r: rename.rename_object(r, "methods", "labaval", new_name="x"),
            "file path",
        ),
        (
            lambda r: rename.rename_object(r, "study", "study", new_key="x"),
            "can't be renamed",
        ),
        (
            lambda r: rename.rename_object(
                r, "comments", "studyid_com", new_key="../x"
            ),
            "invalid",
        ),
        (lambda r: rename.rename_variable(r, "adlb", "PARAMCD", "AVAL"), "already has"),
        (lambda r: rename.rename_variable(r, "adlb", "NOPE", "X"), "no saved variable"),
    ],
)
def test_rename_refuses_collisions_and_bad_input(root, call, match):
    with pytest.raises(rename.RenameError, match=match):
        call(root)


def _route(app, path, method):
    return next(
        r.endpoint
        for r in app.routes
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ())
    )


def test_rename_routes(root):
    app = create_app(root)
    rename_route = _route(app, "/api/kinds/{kind}/items/{key:path}/rename", "POST")
    assert (
        rename_route("methods", "labaval", {"new_key": "adlb/aval"})["key"]
        == "adlb/aval"
    )
    with pytest.raises(HTTPException) as exc:
        rename_route("methods", "nope", {"new_key": "x"})
    assert exc.value.status_code == 404
    var_route = _route(
        app, "/api/kinds/datasets/items/{key:path}/rename-variable", "POST"
    )
    with pytest.raises(HTTPException) as exc:
        var_route("adlb", {"old": "AVAL", "new": "AVAL"})
    assert exc.value.status_code == 400
    refs = _route(app, "/api/refs", "GET")()
    adlb = next(d for d in refs["datasets"] if d["name"] == "ADLB")
    assert "PARAMCD" in adlb["variables"]
    assert refs["valuelists"][0]["dataset"] == "ADLB"
    assert {"name": "AGEU", "nci_code": "C66781"} in refs["codelists"]


def test_where_any_branches_and_role_codelist_are_references(root):
    """where: {any: [...]} branches name where clauses, and role_codelist: names a
    codelist - both are found by "Used by" and rewritten by a rename."""
    from defineyaml_editor.usages import build_usage_graph

    vl = (root / "valuelists" / "adlb__aval.yaml").read_text()
    (root / "valuelists" / "adlb__aval.yaml").write_text(
        vl.replace("  where: alt-week4 ", "  where: {any: [alt-week4, alt-week24]} ", 1)
    )
    adsl = (root / "datasets" / "adsl.yaml").read_text()
    (root / "datasets" / "adsl.yaml").write_text(
        adsl.replace("  codelist: NY\n", "  codelist: NY\n  role_codelist: NY\n", 1)
    )
    render_xml_bytes(root)
    graph = build_usage_graph(root)
    assert any(u.key == "adlb__aval" for u in graph[("whereclauses", "alt-week24")])
    assert any(u.field == "role_codelist" for u in graph[("codelists", "ny")])

    rename.rename_object(root, "whereclauses", "alt-week24", new_key="alt-wk24")
    rename.rename_object(root, "codelists", "ny", new_name="NOYES", new_key="noyes")
    assert (
        "any: [alt-week4, alt-wk24]"
        in (root / "valuelists" / "adlb__aval.yaml").read_text()
    )
    assert "role_codelist: NOYES" in (root / "datasets" / "adsl.yaml").read_text()
    xml = render_xml_bytes(root).decode()
    assert 'WhereClauseOID="WC.ALT.WK24"' in xml and 'RoleCodeListOID="CL.NOYES"' in xml


def test_rename_document_entry_rewrites_every_reference(root):
    result = rename.rename_entry(root, "documents", "acrf", "blankcrf")
    docs = tree.read_object(root, "documents", "documents")
    assert "blankcrf" in [d["name"] for d in docs["documents"]]
    assert docs["annotated_crf"] == ["blankcrf"]
    assert {u["kind"] for u in result["updated"]} >= {"documents", "datasets"}
    rename.rename_entry(root, "documents", "sap", "stat-plan")  # a DocumentRef `ref:`
    assert "ref: stat-plan" in (root / "analysis-results" / "t14-2-1.yaml").read_text()
    xml = render_xml_bytes(root).decode()
    assert 'leafID="LF.BLANKCRF"' in xml and "LF.ACRF" not in xml
    assert "LF.STAT.PLAN" in xml and "LF.SAP" not in xml


def test_rename_standard_entry_rewrites_standard_refs(root):
    rename.rename_entry(root, "standards", "SDTMIG", "SDTMIG-AP")
    assert "standard: SDTMIG-AP" in (root / "datasets" / "dm.yaml").read_text()
    assert "STD.SDTMIG.AP" in render_xml_bytes(root).decode()


def test_rename_standard_entry_keeps_the_version_in_references(root):
    dm = root / "datasets" / "dm.yaml"
    dm.write_text(dm.read_text().replace("standard: SDTMIG", "standard: SDTMIG 3.4"))
    rename.rename_entry(root, "standards", "SDTMIG", "SDTMIG-AP")
    assert "standard: SDTMIG-AP 3.4" in dm.read_text()
    assert "STD.SDTMIG.AP" in render_xml_bytes(root).decode()


def test_rename_entry_refusals(root):
    with pytest.raises(rename.RenameError, match="already exists"):
        rename.rename_entry(root, "documents", "acrf", "sap")
    with pytest.raises(rename.RenameError, match="no saved"):
        rename.rename_entry(root, "documents", "nope", "x")
    with pytest.raises(rename.RenameError, match="no named entries"):
        rename.rename_entry(root, "study", "a", "b")


def test_rename_value_rewrites_every_reference(root):
    """`parameter:` and `same_as:` name a value as DATASET.VARIABLE.ENTRY."""
    display = tree.read_object(root, "analysis_results", "t14-2-1")
    display["results"][0]["parameter"] = "ADLB.AVAL.ALT"
    tree.save_object(root, "analysis_results", "t14-2-1", display)
    key = tree.list_items(root, "valuelists")[0]["key"]
    adsl = tree.read_object(root, "datasets", "adsl")
    item = tree.read_object(root, "valuelists", key)["entries"][0]["item"]
    shared = {k: item[k] for k in ("label", "type", "length", "significant_digits")}
    adsl["variables"].append(
        {"name": "ALTBL", **shared, "method": "labaval", "same_as": "adlb.aval.alt"}
    )
    tree.save_object(root, "datasets", "adsl", adsl)
    render_xml_bytes(root)

    result = rename.rename_value(root, key, "ALT", "ALANINE")
    assert {u["kind"] for u in result["updated"]} == {
        "valuelists",
        "analysis_results",
        "datasets",
    }
    assert tree.read_object(root, "valuelists", key)["entries"][0]["name"] == "ALANINE"
    last = tree.read_object(root, "datasets", "adsl")["variables"][-1]
    assert last["same_as"] == "adlb.aval.ALANINE"
    # the variable itself and the comment on the renamed line are left alone
    assert "# -> IT.ADLB.AVAL.ALT" in tree.object_path(
        root, "valuelists", key
    ).read_text(encoding="utf-8")
    assert 'OID="IT.ADLB.AVAL.ALANINE"' in render_xml_bytes(root).decode()


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ("ALT", "ALT", "same"),
        ("NOPE", "X", "no saved value"),
        ("ALT", "a.b", "invalid"),
        ("ALT", " ", "invalid"),
    ],
)
def test_rename_value_refuses(root, old, new, why):
    key = tree.list_items(root, "valuelists")[0]["key"]
    before = tree.object_path(root, "valuelists", key).read_bytes()
    with pytest.raises(rename.RenameError, match=why):
        rename.rename_value(root, key, old, new)
    assert tree.object_path(root, "valuelists", key).read_bytes() == before
