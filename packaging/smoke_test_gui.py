"""End-to-end check of the built desktop editor:
    python packaging/smoke_test_gui.py dist/define-gui/define-gui
(macOS: dist/DefineYAML.app/Contents/MacOS/define-gui). Standard library only.

Runs it offscreen on a copy of the example tree (edit, save, check, export; see
define_gui_entry.smoke), then checks the LGPL side: the notices, and Qt as separate
files the user can replace.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from gui_notices import SYSTEM_LIBRARIES

REPO = Path(__file__).resolve().parents[1]
TIMEOUT = 180
UNWANTED = re.compile(
    r"(lib)?Qt6?(Network|Qml|Quick|VirtualKeyboard|Pdf|WaylandCompositor)"
)
# what PyInstaller itself leaves to the system
BASE_LIBRARIES = re.compile(
    r"(lib(c|m|dl|pthread|rt|util|EGL|GL|GLX|GLdispatch|OpenGL|drm|xcb)\.so"
    r"|ld-linux|libwayland-|libxcb-dri).*"
)


def run_program(program: Path, tmp: Path) -> None:
    tree, out = tmp / "define", tmp / "out"
    out.mkdir()
    shutil.copytree(REPO / "defineyaml" / "examples" / "define", tree)
    home = {name: str(tmp / "home") for name in ("HOME", "USERPROFILE")}
    env = os.environ | home | {"QT_QPA_PLATFORM": "offscreen"}
    env["XDG_CONFIG_HOME"] = str(tmp / "home" / ".config")

    # the build carries no XSDs; the user can point it at a copy
    schemas = str(REPO / "define-xml" / "schema")
    smoke = env | {"DEFINE_GUI_SMOKE": str(out), "DEFINEYAML_SCHEMA_DIR": schemas}
    subprocess.run([program, tree], env=smoke, check=True, timeout=TIMEOUT)
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    print(report, flush=True)
    failed = [
        key for key in ("opened", "edited", "saved", "xsd_ran") if not report.get(key)
    ]
    if failed or report["errors"] or "findings" not in report:
        sys.exit(f"the program failed: {failed or report['errors'] or 'no check'}")
    if not any(
        "Smoke test label" in path.read_text(encoding="utf-8")
        for path in tree.rglob("*.yaml")
    ):
        sys.exit("the edit is not in the saved tree")
    if b"<ItemGroupDef" not in (out / "define.xml").read_bytes():
        sys.exit("the exported define.xml has no datasets")

    # the ordinary start, with a tree as argument: it must still be running
    process = subprocess.Popen([program, tree], env=env)
    try:
        code = process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    else:
        sys.exit(f"the program ended by itself with {code}")
    print("ok program", flush=True)


def check_bundle(program: Path) -> None:
    mac = program.parent.name == "MacOS"
    root = program.parents[1] if mac else program.parent
    files = [p for p in root.rglob("*") if p.is_file()]
    names = {p.name for p in root.rglob("*")}
    relative = [p.relative_to(root).as_posix() for p in files]

    for module in ("Core", "Gui", "Widgets"):
        library = re.compile(rf"libQt6{module}\.so\.6|Qt6{module}\.dll|Qt{module}")
        if not any(library.fullmatch(p.name) for p in files):
            sys.exit(f"Qt{module} is not a separate file")
    unwanted = sorted(p for p in relative if UNWANTED.match(p.rsplit("/", 1)[-1]))
    if unwanted:
        sys.exit(f"Qt modules that should not be shipped: {unwanted}")

    notices = next(p for p in files if p.name == "THIRD_PARTY_NOTICES")
    text = notices.read_text(encoding="utf-8")
    for expected in (
        "GNU LESSER GENERAL PUBLIC LICENSE",
        "GNU GENERAL PUBLIC LICENSE",
        "https://download.qt.io/official_releases/qt/",
        "PYTHON SOFTWARE FOUNDATION LICENSE",
    ):
        if expected not in text:
            sys.exit(f"THIRD_PARTY_NOTICES: {expected!r} is missing")
    listed = re.findall(r"^  ((?:PySide6|shiboken6)/\S+)$", text, re.MULTILINE)
    lost = [name for name in listed if name.rsplit("/", 1)[-1] not in names]
    if not listed or lost:
        sys.exit(f"THIRD_PARTY_NOTICES lists files that are not there: {lost}")

    if sys.platform == "linux":
        # a library missing from the build machine would only fail on the user's
        for path in files:
            if ".so" not in path.name:
                continue
            dynamic = subprocess.run(
                ["readelf", "-d", path], check=True, capture_output=True, text=True
            ).stdout
            for needed in re.findall(r"\(NEEDED\).*\[(.+)\]", dynamic):
                if not (
                    needed in names
                    or SYSTEM_LIBRARIES.fullmatch(needed)
                    or BASE_LIBRARIES.fullmatch(needed)
                ):
                    sys.exit(f"{path.name} needs {needed}, which is not shipped")

    size = sum(p.stat().st_size for p in files if not p.is_symlink())
    print(f"ok bundle, {len(files)} files, {size / 1e6:.0f} MB", flush=True)


def main() -> None:
    program = Path(sys.argv[1]).resolve()
    check_bundle(program)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        run_program(program, Path(tmp))


if __name__ == "__main__":
    main()
