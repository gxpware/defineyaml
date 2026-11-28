"""The webui's define.xml / define.html render routes (`/api/render/*`) - thin HTTP
wrappers over defineyaml.html_render, whose own behaviour is tested in the core package.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from defineyaml.html_render import (
    DEFAULT_STYLESHEET,
    available_stylesheets,
    stylesheet_label,
)
from defineyaml.xml_import import import_define_xml
from defineyaml_ui.server import create_app

EXAMPLES = {
    "adam": Path(__file__).resolve().parents[2] / "define-xml" / "examples" / "adam.xml"
}


def test_render_stylesheets_route_reports_names_and_default(tmp_path):
    import_define_xml(EXAMPLES["adam"], tmp_path / "tree")
    app = create_app(tmp_path / "tree")
    route = next(
        r for r in app.routes if getattr(r, "path", None) == "/api/render/stylesheets"
    )
    result = route.endpoint()
    names = [r["name"] for r in result]
    assert names == available_stylesheets()
    assert [r for r in result if r["default"]] == [
        {
            "name": DEFAULT_STYLESHEET,
            "label": stylesheet_label(DEFAULT_STYLESHEET),
            "default": True,
        }
    ]


def test_render_html_route_passes_the_stylesheet_through(tmp_path):
    import_define_xml(EXAMPLES["adam"], tmp_path / "tree")
    app = create_app(tmp_path / "tree")
    route = next(
        r
        for r in app.routes
        if getattr(r, "path", None) == "/api/render/html"
        and "GET" in getattr(r, "methods", set())
    )
    ok = route.endpoint(stylesheet=DEFAULT_STYLESHEET)
    assert b"ADSL" in ok.body
    with pytest.raises(Exception) as exc:  # HTTPException(400) for an unknown name
        route.endpoint(stylesheet="nope")
    assert getattr(exc.value, "status_code", None) == 400


def _route(app, path, method):
    return next(
        r
        for r in app.routes
        if getattr(r, "path", None) == path and method in getattr(r, "methods", set())
    ).endpoint


def test_value_list_inline_where_across_datasets_needs_join_comment(tmp_path):
    # The editor's "these conditions match" mode saves `where:` as a condition list and
    # the join comment as the entry's own `comment:`; "View define.xml" then enforces
    # the Define-XML cross-dataset rule exactly as `define build` does.
    root = tmp_path / "tree"
    shutil.copytree(
        Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define", root
    )
    app = create_app(root)
    get, put = (
        _route(app, "/api/kinds/{kind}/items/{key:path}", m) for m in ("GET", "PUT")
    )
    render = _route(app, "/api/render/xml", "GET")
    data = get(kind="valuelists", key="adlb__aval")["data"]
    entry = data["entries"][0]
    entry["where"] = [
        {"variable": "ADLB.PARAMCD", "comparator": "EQ", "values": ["ALT"]},
        {"variable": "ADSL.SAFFL", "comparator": "EQ", "values": ["Y"]},
    ]
    put(kind="valuelists", key="adlb__aval", data=data)
    with pytest.raises(Exception) as exc:  # HTTPException(422)
        render()
    assert getattr(exc.value, "status_code", None) == 422
    assert "2 datasets (ADLB, ADSL)" in exc.value.detail

    entry["comment"] = "join-adsl-adlb"
    put(kind="valuelists", key="adlb__aval", data=data)
    xml = render().body
    assert b'OID="WC.ADLB.AVAL.ALT" def:CommentOID="COM.JOIN.ADSL.ADLB"' in xml


def test_analysis_result_shapes_the_arm_form_saves_build(tmp_path):
    # The ARM form's "Code is: in a submitted program file" saves programming_code with
    # document: instead of code:, a blanked documentation document is dropped, and an
    # analysis dataset with "all records" has no where: at all.
    root = tmp_path / "tree"
    shutil.copytree(
        Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define", root
    )
    app = create_app(root)
    get, put = (
        _route(app, "/api/kinds/{kind}/items/{key:path}", m) for m in ("GET", "PUT")
    )
    data = get(kind="analysis_results", key="t14-2-1")["data"]
    result = data["results"][0]
    result["programming_code"] = {"context": "SAS 9.4", "document": {"ref": "sap"}}
    result["documentation"] = {"description": "See SAP section 9.2."}
    del result["datasets"][0]["where"]
    put(kind="analysis_results", key="t14-2-1", data=data)
    xml = _route(app, "/api/render/xml", "GET")().body.decode()
    assert '<arm:ProgrammingCode Context="SAS 9.4">' in xml
    assert '<def:DocumentRef leafID="LF.SAP"/>' in xml.split("<arm:ProgrammingCode")[1]
    assert (
        "<arm:Code>"
        not in xml.split("<arm:ProgrammingCode")[1].split("</arm:ProgrammingCode>")[0]
    )
