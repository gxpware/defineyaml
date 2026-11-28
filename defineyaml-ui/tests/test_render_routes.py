"""The webui's define.xml / define.html render routes (`/api/render/*`) - thin HTTP
wrappers over defineyaml.html_render, whose own behaviour is tested in the core package.
"""

from __future__ import annotations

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
