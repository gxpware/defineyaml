# PyInstaller onefile build for the `define` CLI.
# Build from the repo root:  uv run pyinstaller packaging/define.spec
# See SETUP.md for the full guide (per-OS notes, CI matrix, troubleshooting).

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

a = Analysis(
    ["define_entry.py"],  # resolved relative to this spec file (packaging/)
    binaries=[],
    # defineyaml_ui/static/*.{html,js,css} and defineyaml/stylesheets/*.xsl - loaded at runtime
    # via Path(__file__).parent, so they must land in the mirrored package layouts.
    datas=collect_data_files("defineyaml") + collect_data_files("defineyaml_ui"),
    # uvicorn imports its protocol/loop backends lazily by string.
    # _ruamel_yaml: libyaml parser (ruamel.yaml.clib), a top-level C module imported in
    # a try block - without it the binary silently falls back to the slow pure loader.
    hiddenimports=collect_submodules("uvicorn") + ["_ruamel_yaml"],
    # The desktop editor (`define gui`) is left out: Qt would multiply the binary's size,
    # and PySide6 is LGPL (defineyaml-qt/CLAUDE.md). The command says so when run.
    excludes=["pytest", "PyInstaller", "defineyaml_qt", "PySide6", "shiboken6"],
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,  # binaries + datas passed into EXE(...) -> onefile
    a.datas,
    [],
    name="define",
    console=True,
    upx=False,
)
