"""What goes into THIRD_PARTY_NOTICES of the built desktop editor, and which of the
build machine's libraries stay out of it. Used by define-gui.spec at build time."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

LICENSES = Path(__file__).parent / "licenses"

# Linux: every desktop has these, so they are used from the system, not shipped.
SYSTEM_LIBRARIES = re.compile(
    r"lib(stdc\+\+|gcc_s|fontconfig|freetype|X11|X11-xcb|dbus-1|systemd|glib-2\.0"
    r"|gthread-2\.0|pcre2-8|z|zstd|bz2|lzma|lz4|expat|png16|brotlicommon|brotlidec|ffi"
    r"|cap|gcrypt|gpg-error|bsd|md)\.so(\..*)?"
)

# Statically linked into, or shipped with, the Python builds uv installs
# (python-build-standalone). The texts in licenses/ are copies of the upstream files.
PYTHON_LIBRARIES = (
    "OpenSSL",
    "SQLite",
    "zlib",
    "bzip2",
    "xz-liblzma",
    "libffi",
    "expat",
    "mpdecimal",
)

QT_PACKAGES = ("pyside6-essentials", "shiboken6")


def _rule(title: str) -> str:
    return f"\n\n{'=' * 78}\n{title}\n{'=' * 78}\n\n"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip() + "\n"


def _qt(files: list[str], version: str) -> str:
    series = version.rsplit(".", 1)[0]
    pyside = metadata.version("pyside6-essentials")
    listed = "\n".join(f"  {name}" for name in sorted(files))
    return f"""Qt {version}, PySide6 {pyside} and Shiboken6 {metadata.version("shiboken6")}
are used under the GNU Lesser General Public License version 3 (LGPL-3.0). Its text,
and that of the GPL-3.0 it builds on, are at the end of this file. DefineYAML itself is
MIT. No GPL-only Qt module is included.

The Qt, PySide6 and Shiboken files, relative to the folder holding the program's files
(`_internal`; on macOS `DefineYAML.app/Contents/Frameworks`):

{listed}

and the Python sources of PySide6 and Shiboken in the `PySide6` and `shiboken6` folders.

You may replace any of them with your own modified build: overwrite the file with one of
the same name. A modified build of the same version can replace a single file. For another
version, replace the files of Qt, PySide6 and Shiboken together, all from one release:
PySide6 uses private functions of Qt that are tied to its exact version. On macOS sign the
application again afterwards: codesign --force --deep --sign - DefineYAML.app

Corresponding source, unmodified as built by the Qt Company:
  Qt:       https://download.qt.io/official_releases/qt/{series}/{version}/
  PySide6 and Shiboken6:
            https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{pyside}-src/

Qt contains third-party code under further licences, listed with their texts at
https://doc.qt.io/qt-{version.split(".")[0]}/licenses-used-in-qt.html
"""


def _package(name: str) -> str:
    dist = metadata.distribution(name)
    info = dist.metadata
    licence = info.get("License-Expression") or (info.get("License") or "").strip()
    head = f"{info['Name']} {dist.version}"
    if licence and "\n" not in licence:
        head += f" - {licence}"
    texts = [
        _text(Path(dist.locate_file(f)))
        for f in dist.files or []
        if ".dist-info" in str(f)
        and re.match(r"(?i)(licen[cs]e|copying|notice|authors)", f.name)
    ]
    if not texts:
        raise SystemExit(f"{name}: no licence file in the installed package")
    return f"--- {head} ---\n\n" + "\n".join(texts)


def _python() -> str:
    for folder in (sys.base_prefix, sysconfig.get_path("stdlib")):
        path = Path(folder) / "LICENSE.txt"
        if path.is_file():
            return _text(path)
    raise SystemExit("Python's LICENSE.txt not found")


def _system(library: str) -> str:
    """The licence file of the distribution package a bundled system library is from."""
    path = Path(library).resolve()

    def ask(*command: str) -> str:
        return subprocess.run(
            command, check=True, capture_output=True, text=True
        ).stdout.strip()

    if shutil.which("dpkg"):
        package = ask("dpkg", "-S", f"*/{path.name}").split(":")[0]
        found = [Path("/usr/share/doc") / package / "copyright"]
    else:
        package = ask("pacman", "-Qoq", str(path))
        found = sorted((Path("/usr/share/licenses") / package).iterdir())
    return f"--- {path.name} ({package}) ---\n\n" + "\n".join(map(_text, found))


def notices(
    qt_version: str,
    qt_files: list[str],
    modules: set[str],
    system_libraries: list[str],
) -> str:
    """`modules`: top-level names of every bundled Python module. `system_libraries`:
    paths on the build machine of the other libraries copied in."""
    by_module = metadata.packages_distributions()
    packages = {
        re.sub(r"[-_.]+", "-", name).lower()
        for module in modules
        for name in by_module.get(module, [])
        if not name.lower().startswith("defineyaml")
    } - set(QT_PACKAGES)

    out = "THIRD_PARTY_NOTICES - software bundled with the DefineYAML desktop editor\n"
    out += _rule("Qt, PySide6, Shiboken") + _qt(qt_files, qt_version)
    out += _rule("ICU, shipped with Qt on Linux") + _text(LICENSES / "ICU.txt")
    out += _rule("Python") + _python()
    out += _rule("Libraries built into, or shipped with, Python")
    out += "\n".join(
        f"--- {name} ---\n\n{_text(LICENSES / f'{name}.txt')}"
        for name in PYTHON_LIBRARIES
    )
    if sys.platform == "win32":
        out += _rule("Microsoft Visual C++ runtime")
        out += (
            "The msvcp*.dll and vcruntime*.dll files are Microsoft's, redistributed "
            "under the\nVisual Studio terms for redistributable code.\n"
        )
    out += _rule("PyInstaller bootloader") + _package("pyinstaller")
    out += _rule("Python packages")
    out += "\n".join(_package(name) for name in sorted(packages - {"pyinstaller"}))
    out += (
        "\nlxml's wheels contain zlib, libxml2, libxslt, libexslt and iconv; iconv is "
        "under the\nLGPL-2.1:\n\n" + _text(LICENSES / "LGPL-2.1.txt")
    )
    if system_libraries:
        out += _rule("System libraries")
        out += "\n".join(_system(path) for path in sorted(system_libraries))
    out += _rule("GNU Lesser General Public License version 3")
    out += _text(LICENSES / "LGPL-3.0.txt")
    out += _rule("GNU General Public License version 3")
    out += _text(LICENSES / "GPL-3.0.txt")
    return out
