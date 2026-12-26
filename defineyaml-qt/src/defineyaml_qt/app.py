"""Start the desktop editor. No server, no port: files are read and written directly."""

from __future__ import annotations

import os
import sys
import traceback
from collections.abc import Mapping
from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from .mainwindow import MainWindow
from .theme import theme


class NoDisplayError(RuntimeError):
    pass


def check_display(env: Mapping[str, str] | None = None, platform: str = "") -> None:
    """Qt aborts the process when it finds no display; say so instead."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    if platform.startswith(("win", "darwin", "cygwin")):
        return
    if not any(env.get(v) for v in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")):
        raise NoDisplayError(
            "no display (neither DISPLAY nor WAYLAND_DISPLAY is set) - run `define gui` "
            "in a desktop session, or use `define edit` for the web editor"
        )


def create_application() -> QApplication:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    QCoreApplication.setOrganizationName("defineyaml")
    QCoreApplication.setApplicationName("defineyaml-qt")
    app.setApplicationDisplayName("DefineYAML")
    if not theme.name:
        theme.start(app)
    return app


def _report_crash(kind, value, tb) -> None:
    """An error nothing handled: show it, keep the program and its edits alive."""
    traceback.print_exception(kind, value, tb)
    if QApplication.instance() is not None:
        QMessageBox.critical(
            QApplication.activeWindow(), "Unexpected error", f"{kind.__name__}: {value}"
        )


def open_window(source: Path | None) -> MainWindow:
    window = MainWindow()
    window.show()
    if source is not None:
        window.open_tree(source)
    return window


def run(source: Path | None = None) -> int:
    check_display()
    app = create_application()
    sys.excepthook = _report_crash
    window = open_window(source)
    code = app.exec()
    window.remove_previews()
    return code
