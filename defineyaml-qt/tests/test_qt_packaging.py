"""The built desktop editor's own code: entry script, notices, bundle checks."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PACKAGING = REPO / "packaging"


@pytest.fixture
def packaging_path(monkeypatch):
    monkeypatch.syspath_prepend(str(PACKAGING))


def test_the_smoke_run_saves_checks_and_exports(tree_dir, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    subprocess.run(
        [sys.executable, PACKAGING / "define_gui_entry.py", tree_dir],
        env=os.environ | {"DEFINE_GUI_SMOKE": str(out)},
        check=True,
        timeout=120,
        capture_output=True,
    )
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["opened"] and report["saved"] and not report["errors"]
    assert "findings" in report
    assert b"<ItemGroupDef" in (out / "define.xml").read_bytes()


def test_notices(packaging_path, monkeypatch):
    import gui_notices

    # not every system Python ships its licence; the ones releases are built with do
    monkeypatch.setattr(gui_notices, "_python", lambda: "PYTHON LICENSE\n")
    text = gui_notices.notices(
        "6.9.2",
        ["PySide6/Qt/lib/libQt6Core.so.6"],
        {"PySide6", "ruamel", "pydantic", "defineyaml", "json"},
        [],
    )
    assert "  PySide6/Qt/lib/libQt6Core.so.6\n" in text
    assert "https://download.qt.io/official_releases/qt/6.9/6.9.2/" in text
    assert "--- pydantic " in text and "--- defineyaml" not in text
    for name in ("LGPL-3.0", "GPL-3.0"):
        licence = (gui_notices.LICENSES / f"{name}.txt").read_text(encoding="utf-8")
        assert licence.strip() in text


def test_system_libraries_are_not_shipped(packaging_path):
    from gui_notices import SYSTEM_LIBRARIES

    assert SYSTEM_LIBRARIES.fullmatch("libfontconfig.so.1")
    for shipped in ("libxcb-cursor.so.0", "libQt6Core.so.6", "libzip.so"):
        assert not SYSTEM_LIBRARIES.fullmatch(shipped)


def test_a_bundle_without_replaceable_qt_fails(packaging_path, tmp_path):
    from smoke_test_gui import check_bundle

    folder = tmp_path / "define-gui"
    folder.mkdir()
    (folder / "define-gui").write_bytes(b"")
    with pytest.raises(SystemExit, match="QtCore is not a separate file"):
        check_bundle(folder / "define-gui")
