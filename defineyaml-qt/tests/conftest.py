"""Qt tests run offscreen and never see the user's settings or recent list."""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # never a window on a real display

import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings, QThreadPool
from qt_window import Window

from defineyaml.xml_import import import_define_xml
from defineyaml_editor import config, state
from defineyaml_qt.app import create_application

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "defineyaml" / "examples" / "define"


@pytest.fixture(scope="session")
def qapp():
    return create_application()


@pytest.fixture(autouse=True)
def _no_widgets_left(qapp):
    """Left-over editors would be restyled by every later theme change."""
    yield
    QThreadPool.globalInstance().waitForDone()
    for widget in qapp.topLevelWidgets():
        if widget.parent() is None:
            widget.hide()
            widget.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setattr(config, "CONFIG_PATH", home / "config.json")
    monkeypatch.setattr(state, "STATE_PATH", home / "editor-state.json")
    (home / "gitconfig").write_text(
        "[user]\nname=Anna\nemail=a@example.invalid\n"
        "[maintenance]\nauto=false\n"  # else a process of its own, after the commit
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(home / "settings")
    )


@pytest.fixture
def tree_dir(tmp_path) -> Path:
    return Path(shutil.copytree(EXAMPLE, tmp_path / "define"))


@pytest.fixture(scope="session")
def imported_trees(tmp_path_factory) -> dict[str, Path]:
    """The CDISC examples as imported trees. Read them, or copy before writing."""
    out = {}
    for name in ("sdtm", "adam"):
        out[name] = tmp_path_factory.mktemp(name) / "define"
        import_define_xml(REPO / "define-xml" / "examples" / f"{name}.xml", out[name])
    return out


@pytest.fixture
def window(qapp, tree_dir):
    window = Window()
    window.show()
    assert window.open_tree(tree_dir)
    yield window
    QThreadPool.globalInstance().waitForDone()
    for editor in list(window.editors.values()):
        window.drop_editor(editor)
    window.close()
    window.deleteLater()
    qapp.processEvents()
