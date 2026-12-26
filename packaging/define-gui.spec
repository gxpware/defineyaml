# PyInstaller one-folder build of the desktop editor (`define gui`).
# Build from the repo root:  uv run pyinstaller packaging/define-gui.spec
# One folder, not one file: Qt stays in separate libraries the user can replace
# (LGPL-3.0 §4, defineyaml-qt/CLAUDE.md).

import re
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.hooks.qt import pyside6_library_info
from PySide6.QtCore import qVersion

sys.path.insert(0, SPECPATH)  # noqa: F821 - set by PyInstaller
from gui_notices import SYSTEM_LIBRARIES, notices

# Only these plugin kinds, and of those no Virtual Keyboard (GPL only) or gtk3 theme
# (all of GTK). The rest (images, TLS, QML, SQL, printing, embedded) is not used.
PLUGINS = {
    "platforms": r"q(xcb|wayland.*|offscreen|windows|cocoa)",
    "platforminputcontexts": r"(compose|ibus)platforminputcontextplugin",
    "platformthemes": r"qxdgdesktopportal",
    "styles": r".*",
    "xcbglintegrations": r".*",
    "wayland-decoration-client": r"bradient",
    "wayland-graphics-integration-client": r".*",
    "wayland-shell-integration": r"(xdg|wl)-shell.*",
}

collect_plugins = pyside6_library_info.collect_plugins


def wanted_plugins(kind):
    name = PLUGINS.get(kind)
    return [
        (source, target)
        for source, target in collect_plugins(kind)
        if name and re.fullmatch(rf"(lib)?({name})\.(so|dll|dylib)", Path(source).name)
    ]


pyside6_library_info.collect_plugins = wanted_plugins

a = Analysis(
    ["define_gui_entry.py"],
    datas=collect_data_files("defineyaml"),
    hiddenimports=["_ruamel_yaml"],  # see define.spec
    excludes=[
        "pytest",
        "PyInstaller",
        "defineyaml_ui",
        "fastapi",
        "uvicorn",
        "tkinter",
        "PySide6.QtNetwork",
        # pulled in by optional imports, never used
        "setuptools",
        "_distutils_hack",
        "rich",
        "pygments",
        "markdown_it",
        "mdurl",
        "readline",
        "_uuid",
    ],
    # their .py files on disk, not packed into the executable: replaceable, like Qt
    module_collection_mode={"PySide6": "py", "shiboken6": "py"},
)

# No Qt translations (the program installs none) and no software OpenGL (widgets only).
unused = re.compile(r"(^|[/\\])translations([/\\]|$)|opengl32sw")
a.binaries = [entry for entry in a.binaries if not unused.search(entry[0])]
a.datas = [entry for entry in a.datas if not unused.search(entry[0])]


def from_system(source):
    ours = (Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve())
    path = Path(source).resolve()
    return path.parts[:2] in (("/", "usr"), ("/", "lib"), ("/", "lib64")) and not any(
        path.is_relative_to(folder) for folder in ours
    )


system = []
if sys.platform == "linux":
    a.binaries = [
        entry
        for entry in a.binaries
        if not (SYSTEM_LIBRARIES.fullmatch(Path(entry[0]).name) and from_system(entry[1]))
    ]
    system = [
        source
        for _, source, kind in a.binaries
        if kind != "SYMLINK" and from_system(source)
    ]

qt_files = [
    target.replace("\\", "/")
    for target, _, kind in a.binaries
    if kind != "SYMLINK" and re.match(r"(PySide6|shiboken6)[/\\]", target)
]
modules = {name.split(".")[0] for name, _, _ in a.pure}
modules |= {
    Path(target).parts[0].split(".")[0]
    for target, _, kind in a.binaries
    if kind == "EXTENSION"
}
written = Path(workpath) / "THIRD_PARTY_NOTICES"  # noqa: F821 - set by PyInstaller
written.write_text(notices(qVersion(), qt_files, modules, system), encoding="utf-8")
licence = Path(SPECPATH).parent / "LICENSE"  # noqa: F821
a.datas += [(written.name, str(written), "DATA"), ("LICENSE", str(licence), "DATA")]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="define-gui",
    console=False,
    upx=False,
)
folder = COLLECT(exe, a.binaries, a.datas, name="define-gui", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(folder, name="DefineYAML.app", bundle_identifier="org.defineyaml.gui")
else:  # where a user looks; a macOS bundle can't be changed once signed
    for name in (written, licence):
        shutil.copy(name, Path(DISTPATH) / "define-gui")  # noqa: F821
