"""Entry point of the built desktop editor: `define-gui [TREE]`."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def prepare() -> None:
    # Windows builds have no console: anything printed must still have somewhere to go.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115
    # PyInstaller points the loader at the bundled libraries; the browser and git that
    # the program starts must get the user's setting back. ORIG stays for defineyaml.vcs.
    if getattr(sys, "frozen", False) and sys.platform == "linux":
        original = os.environ.get("LD_LIBRARY_PATH_ORIG")
        os.environ.pop("LD_LIBRARY_PATH", None)
        if original:
            os.environ["LD_LIBRARY_PATH"] = original


def smoke(source: Path, out: Path) -> int:
    """For packaging/smoke_test_gui.py only: edit and save the tree at `source`, check
    it, export define.xml into `out`, and report there."""
    import json

    from PySide6.QtCore import QSettings, QThreadPool

    from defineyaml_editor import config, state
    from defineyaml_qt import tasks
    from defineyaml_qt.app import create_application, open_window

    # leave the user's recent list and settings alone
    config.CONFIG_PATH = out / "config.json"
    state.STATE_PATH = out / "state.json"
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(out / "settings")
    )
    report: dict = {"errors": []}
    app = create_application()
    window = open_window(None)
    window.show_error = lambda title, text: report["errors"].append(f"{title}: {text}")
    window.ask_save_changes = lambda names: "cancel"  # never a dialog nobody sees

    def wait() -> None:
        while tasks.RUNNING:
            QThreadPool.globalInstance().waitForDone()
            app.processEvents()

    report["opened"] = window.open_tree(source)
    editor = window.open_object("datasets", "adsl")
    if editor:
        cell = editor.listing.model.index(0, 1)
        report["edited"] = editor.listing.model.setData(cell, "Smoke test label")
        report["saved"] = window.save_all() and not editor.document.dirty
    window.run_check()
    wait()
    if window.checks.result is not None:
        report["findings"] = window.checks.totals()
        report["xsd_ran"] = window.checks.result.xsd_ran
    window.export(out / "define.xml")
    wait()
    window.remove_previews()
    window.close()
    (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return 0


def main() -> int:
    prepare()
    args = sys.argv[1:]
    source = Path(args[0]) if args else None
    out = os.environ.get("DEFINE_GUI_SMOKE")
    if out:
        return smoke(source, Path(out))

    from defineyaml_qt.app import NoDisplayError, run

    try:
        return run(source)
    except NoDisplayError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
