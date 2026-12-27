"""Preferences, Help and About over HTTP."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from fastapi import HTTPException

from defineyaml.html_render import render_html
from defineyaml_editor import config
from defineyaml_ui.server import create_app

EXAMPLE = Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"
STATIC = Path(__file__).resolve().parents[1] / "src" / "defineyaml_ui" / "static"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "home" / "config.json")


def endpoint(app, path, method="GET"):
    return next(
        r.endpoint
        for r in app.routes
        if getattr(r, "path", None) == path and method in r.methods
    )


def test_the_chosen_stylesheet_renders_define_html(tmp_path):
    root = Path(shutil.copytree(EXAMPLE, tmp_path / "define"))
    app = create_app(root)
    render = endpoint(app, "/api/render/html")
    classic = render_html(root, "define2-1")
    assert render().body == render_html(root) != classic
    endpoint(app, "/api/preferences", "PUT")({"stylesheet": "define2-1"})
    assert render().body == classic
    assert render(stylesheet="define2-1-periodic").body == render_html(root)


def test_preferences_work_without_a_tree_and_refuse_nonsense():
    app = create_app(None)
    put = endpoint(app, "/api/preferences", "PUT")
    with pytest.raises(HTTPException) as refused:
        put({"stylesheet": "nope"})
    assert refused.value.status_code == 422
    put({"appearance": "dark"})
    assert endpoint(app, "/api/preferences")()["appearance"] == "dark"
    for page in ("/", "/cdisc-viewer"):
        html = endpoint(app, page)().body.decode()
        assert '<html lang="en" data-appearance="dark">' in html
        # before the stylesheet, or the page flashes in the other one
        assert html.index("appearance.js") < html.index("style.css")


def test_an_unwritable_config_is_reported(tmp_path, monkeypatch):
    (tmp_path / "file").write_text("")
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "file" / "config.json")
    with pytest.raises(HTTPException, match="not saved"):
        endpoint(create_app(None), "/api/preferences", "PUT")({"appearance": "dark"})


def test_the_manual_names_the_web_editors_controls():
    manual = endpoint(create_app(None), "/api/manual")
    assert "F5" not in str(manual()["sections"])
    assert manual()["about"]["jokes"] and not manual(plain=True)["about"]["jokes"]


def test_dark_mode_is_decided_in_one_place():
    for css in STATIC.glob("*.css"):
        assert not re.search("prefers-color-scheme", css.read_text(encoding="utf-8"))
