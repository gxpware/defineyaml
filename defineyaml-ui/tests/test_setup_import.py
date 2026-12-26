"""The launcher's define.xml import (/api/setup/import), the define.xml route's
filename, and the bundled stylesheet served for its xml-stylesheet PI. Endpoints are
called directly (no httpx in the env); uat/s01_launcher.py drives the raw-body upload."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException

from defineyaml_editor import config as editor_config
from defineyaml_ui.server import create_app

ADAM = Path(__file__).resolve().parents[2] / "define-xml" / "examples" / "adam.xml"


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(editor_config, "CONFIG_PATH", tmp_path / "cfg" / "config.json")


def _route(app, path, method):
    return next(
        r.endpoint
        for r in app.routes
        if getattr(r, "path", None) == path and method in getattr(r, "methods", set())
    )


def _import(app, parent, name, data):
    return _route(app, "/api/setup/import", "POST")(
        parent=str(parent), name=name, data=data
    )


def _refused(fn, *args) -> str:
    with pytest.raises(HTTPException) as exc:
        fn(*args)
    assert exc.value.status_code == 400
    return exc.value.detail


def test_import_writes_the_tree_adopts_it_and_reports(tmp_path):
    app = create_app(None)
    r = _import(app, tmp_path, "adam", ADAM.read_bytes())
    assert (tmp_path / "adam" / "study.yaml").is_file()
    assert r["source"] == str((tmp_path / "adam").resolve())
    assert isinstance(r["report"], list)
    assert _route(app, "/api/setup/status", "GET")()["needs_setup"] is False


def test_import_refuses_an_existing_folder_and_bad_xml(tmp_path):
    app = create_app(None)
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "keep.txt").write_text("x")
    assert "already exists" in _refused(
        _import, app, tmp_path, "taken", ADAM.read_bytes()
    )
    assert (tmp_path / "taken" / "keep.txt").is_file()  # import would have cleared it
    assert "well-formed" in _refused(_import, app, tmp_path, "bad", b"<ODM")
    assert "not a define.xml" in _refused(_import, app, tmp_path, "x", b"<x/>")
    assert "folder name" in _refused(_import, app, tmp_path, "a/b", b"<x/>")


def test_define_xml_has_a_filename_and_its_stylesheet_resolves(tmp_path):
    app = create_app(None)
    _import(app, tmp_path, "adam", ADAM.read_bytes())
    r = _route(app, "/api/render/xml", "GET")()
    assert 'filename="define.xml"' in r.headers["content-disposition"]
    # adam.xml's PI is href="../../../stylesheets/define2-1.xsl"; from /api/render/xml
    # a browser resolves that to /stylesheets/define2-1.xsl.
    assert b'href="../../../stylesheets/define2-1.xsl"' in r.body
    xsl = _route(app, "/{prefix:path}.xsl", "GET")
    assert xsl("stylesheets/define2-1").path.name == "define2-1.xsl"
    with pytest.raises(HTTPException) as exc:
        xsl("stylesheets/sponsor")
    assert exc.value.status_code == 404
