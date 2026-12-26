"""Starting the program: `define gui`, the display check, and no server at all."""

import subprocess
import sys

import pytest
from typer.testing import CliRunner

from defineyaml.cli import app
from defineyaml_qt.app import NoDisplayError, check_display


def test_no_display_is_said_not_crashed():
    with pytest.raises(NoDisplayError, match="define edit"):
        check_display({}, "linux")
    check_display({"WAYLAND_DISPLAY": "wayland-0"}, "linux")
    check_display({"QT_QPA_PLATFORM": "offscreen"}, "linux")
    check_display({}, "win32")
    check_display({}, "darwin")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux display variables")
def test_cli_exits_1_without_a_display(monkeypatch):
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        monkeypatch.delenv(name, raising=False)
    result = CliRunner().invoke(app, ["gui"])
    assert result.exit_code == 1 and "no display" in result.output


def test_cli_refuses_a_missing_source(tmp_path):
    result = CliRunner().invoke(app, ["gui", "--source", str(tmp_path / "nope")])
    assert result.exit_code == 1 and "not a directory" in result.output


def test_cli_without_the_package_says_how_to_get_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "defineyaml_qt.app", None)
    result = CliRunner().invoke(app, ["gui"])
    assert result.exit_code == 1 and "uv sync --all-packages" in result.output


_PROBE = """
import socket, sys
from pathlib import Path
listening = []
socket.socket.listen = lambda *a: listening.append(a)
socket.socket.bind = lambda *a: listening.append(a)
from defineyaml_qt import app
from defineyaml_ui import config
config.CONFIG_PATH = Path(sys.argv[2])
application = app.create_application()
window = app.open_window(Path(sys.argv[1]))
window.open_object("datasets", "adsl")
application.processEvents()
banned = ("fastapi", "uvicorn", "starlette", "defineyaml_ui.server",
          "defineyaml_ui.serve", "defineyaml_ui.access", "PySide6.QtNetwork",
          "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets")
print([m for m in banned if m in sys.modules], listening)
"""


def test_no_server_modules_and_no_listening_socket(tree_dir, tmp_path):
    out = subprocess.run(
        [sys.executable, "-c", _PROBE, str(tree_dir), str(tmp_path / "config.json")],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert out.stdout.strip() == "[] []"
