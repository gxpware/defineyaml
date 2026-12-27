# SETUP - development and binaries

## Prerequisites

- **[uv](https://docs.astral.sh/uv/)** - the only manual install; it manages Python,
  the venv and the lockfile.
- **Python 3.12** (`.python-version`; CI and releases use it). `>=3.11` is the declared
  floor but untested.
- No C toolchain: `lxml`, `pydantic-core`, `duckdb` ship wheels.

## Development

```sh
uv sync --all-packages        # venv + all packages + dev tools
uv run pre-commit install     # once per clone: run the hooks on every commit
```

The hooks (ruff, formatting, file checks, workflow linters) are what CI's `lint` job runs.
`pre-commit run --all-files` skips files git doesn't track: `git add` new ones first.

| Part | Package | Depends on |
|---|---|---|
| `define-xml/` | - (data) | - |
| `defineyaml/` | `defineyaml` | `ruamel.yaml`, `pydantic`, `lxml`, `typer` |
| `defineyaml-editor/` | `defineyaml-editor` | `defineyaml`, `duckdb` |
| `defineyaml-ui/` | `defineyaml-ui` | `defineyaml`, `defineyaml-editor`, `fastapi`, `uvicorn` |
| `defineyaml-qt/` | `defineyaml-qt` | `defineyaml`, `defineyaml-editor`, `PySide6-Essentials` |
| root `dev` group | - | `pytest`, `pyinstaller`, `pre-commit` |

`uv sync --package defineyaml` installs core only (`define edit` then says how to add
the editor).

```sh
uv run define                                  # editor launcher
uv run define edit --source path/to/define     # editor on a tree; opens the link it prints
uv run pytest                                  # all packages, ~1.5 min
uv run pytest defineyaml/tests/test_roundtrip.py -q   # import→build gate
uv run pre-commit run --all-files
```

`uv run define gui` starts the desktop editor. Its tests run Qt offscreen; on a minimal
Linux they need `libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3`.

Tests are self-contained: CDISC examples + XSDs in `define-xml/`, an example tree in
`defineyaml/examples/define/`, trimmed CSV exports in `defineyaml-editor/tests/fixtures/cl-dsb/`.
The CDISC prose specs aren't vendored; nothing depends on them.

**CDISC rules engine** (optional; needs a set-up checkout of
[cdisc-rules-engine](https://github.com/cdisc-org/cdisc-rules-engine)). Runs offline. What
it does and doesn't cover: [`DEFINEXML.md`](define-xml/DEFINEXML.md) §4.

```sh
E="--engine ~/cdisc-rules-engine"
uv run python defineyaml/tools/core_check.py $E --data sdtm/ define.xml        # its rules, on the data
uv run python defineyaml/tools/core_check.py $E original.xml rebuilt.xml       # same metadata in both?
```

Browser UAT (124 cases, ~15 min, system Chromium, not in pytest):
`uv run --with playwright python -I defineyaml-ui/uat/run_all.py /tmp/uat-out` - see
[`defineyaml-ui/uat/README.md`](defineyaml-ui/uat/README.md).

**YAML autocomplete** (optional): export a model's JSON Schema and reference it from a file.

```sh
uv run python -c "import json, defineyaml.models as m; \
  print(json.dumps(m.Dataset.model_json_schema(), indent=2))" > dataset.schema.json
# then in a dataset file:  # yaml-language-server: $schema=./dataset.schema.json
```

## Binaries

One self-contained executable, so a locked-down laptop runs `define` without an approved
Python. PyInstaller doesn't cross-compile: build on each target OS.

```sh
uv sync --all-packages                    # PyInstaller must see every dependency
uv run pyinstaller packaging/define.spec  # from the repo root -> dist/define
uv run python packaging/smoke_test.py dist/define  # import, build, serve
```

[`packaging/define.spec`](packaging/define.spec) bundles both packages' data files
(static assets, XSLT; found via `Path(__file__).parent`) and uvicorn's lazily imported
submodules. No XSD is bundled; `DEFINEYAML_SCHEMA_DIR` points it at a copy (the smoke
tests do).

| OS | Notes |
|---|---|
| Linux | Built in `debian:12` (glibc 2.36); runs on newer Debian/Ubuntu/Arch. No musl/Alpine build. |
| macOS | Unsigned: `xattr -dr com.apple.quarantine ./define`, or sign/notarize. Separate arm64 / x86_64 builds. |
| Windows | SmartScreen/AV may flag unsigned onefile builds - sign, or ship `--onedir`. MSI: `packaging/windows/define.wxs`. |

### Desktop editor binaries

`define-gui` is a second program, so the CLI binary carries no Qt. It is a folder, not one
file: Qt, PySide6 and Shiboken are LGPL-3.0 and must stay replaceable
([why](defineyaml-qt/CLAUDE.md)). Nothing is signed.

```sh
uv sync --all-packages --python-preference only-managed
uv run --no-sync pyinstaller packaging/define-gui.spec   # -> dist/define-gui/ (macOS: also dist/DefineYAML.app)
uv run --no-sync python packaging/smoke_test_gui.py dist/define-gui/define-gui
```

[`packaging/define-gui.spec`](packaging/define-gui.spec) keeps only the Qt plugins the
editor uses and writes `THIRD_PARTY_NOTICES` ([`gui_notices.py`](packaging/gui_notices.py):
licences read from the installed packages; texts no package ships are copies in
`packaging/licenses/`). The smoke test edits, saves, checks and exports the example tree
offscreen, then checks the notices and that Qt is separate files. As with `define`, no XSD
is bundled, so Check doesn't validate against the schema.

On Linux the user's system provides what every desktop has (libEGL, libGL, fontconfig,
freetype, D-Bus, GLib, X11, Wayland, zlib, zstd, libstdc++); the xcb, xkbcommon and (aarch64) SM/ICE
libraries are copied from the build machine, with their licences. Build on Debian or Ubuntu
(or Arch): the notices come from `dpkg` or `pacman`.

### CI/CD (`.github/workflows/`)

- **`ci.yml`** (push to `main`, PRs): pre-commit (incl. `actionlint` and `zizmor` over the
  workflows), then pytest on Linux, macOS, Windows, plus Python 3.11 and 3.14 on Linux.
  Require the single `ci-ok` check in branch protection.
- **`release.yml`** (a `v*` tag; manual runs and PRs touching packaging = dry run):

| Job | Produces |
|---|---|
| `linux` x86_64/aarch64 (`debian:12` container) | `define-linux-<arch>.tar.gz`, `.deb`, Arch `.pkg.tar.zst` |
| `macos` arm64 | `define-macos-arm64.tar.gz` |
| `windows` | `define-windows-x86_64.zip`, `DefineYAML-<v>-x64.msi` |
| `gui` (the same four platforms) | `define-gui-<platform>.tar.gz` / `.zip` |
| `release` | `SHA256SUMS`, build provenance, attaches everything to a draft release |

**To release**: `git tag v0.2.0 && git push origin v0.2.0`, wait for the run, then review and
publish the draft on the Releases page. A tag with a suffix (`v0.2.0-rc.1`) makes a
pre-release. Check a download with `sha256sum -c SHA256SUMS --ignore-missing` or
`gh attestation verify <file> --repo gxpware/defineyaml`.

Every binary runs its smoke test ([`smoke_test.py`](packaging/smoke_test.py),
[`smoke_test_gui.py`](packaging/smoke_test_gui.py)) before it is packaged. Actions are pinned to commit SHAs; `.github/dependabot.yml` proposes updates
weekly. Not covered by Dependabot, bump by hand in `release.yml`: nfpm (version and both
checksums), the `debian:12` and `ubuntu:24.04` digests, WiX (6+ needs its maintenance-fee EULA).

aarch64 uses the free `ubuntu-24.04-arm` runner (public repos only). The MSI installs to
`%ProgramFiles%\DefineYAML` and adds it to `PATH`; pre-release suffixes are stripped from
its version (must be numeric).

### Linux packages

[nfpm](https://nfpm.goreleaser.com/) from [`packaging/nfpm.yaml`](packaging/nfpm.yaml):
the binary at `/usr/bin/define` plus docs, no dependencies.

```sh
VERSION=0.1.0 ARCH=amd64 nfpm package -f packaging/nfpm.yaml -p deb -t dist/
```

AUR (not published yet): two packages that repackage the release's Linux tarballs.

| Package | Files | From | Installs |
|---|---|---|---|
| `defineyaml-bin` | [`packaging/PKGBUILD`](packaging/PKGBUILD), `.SRCINFO` | `define-linux-<arch>.tar.gz` | `/usr/bin/define` |
| `defineyaml-gui-bin` | [`packaging/defineyaml-gui-bin/`](packaging/defineyaml-gui-bin/PKGBUILD) | `define-gui-linux-<arch>.tar.gz` | `/opt/defineyaml-gui-bin`, `/usr/bin/define-gui`, a menu entry |

After publishing a release, in each PKGBUILD's folder set `pkgver` (and `pkgrel=1`), run
`updpkgsums` and `makepkg --printsrcinfo > .SRCINFO`, and delete the tarballs it downloaded.
The GUI package's `depends` follow `SYSTEM_LIBRARIES` in `packaging/gui_notices.py`: when
that changes, check them.

**Alpine**: not packaged (glibc binary; no guaranteed musl `duckdb` wheel). Use
`pipx install ./defineyaml && pipx inject defineyaml ./defineyaml-editor ./defineyaml-ui`, or the glibc binary
under `gcompat`.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `FileNotFoundError: …/defineyaml_ui/static/index.html` | Data files not collected - build from `define.spec`. |
| `ModuleNotFoundError: uvicorn.protocols…` | uvicorn submodules missing - build from `define.spec`. |
| `ModuleNotFoundError: fastapi` | Built without `defineyaml-ui`; run `uv sync --all-packages`. |
| ~45-60 MB binary | Expected (CPython + lxml + duckdb + uvicorn). |
| macOS "define is damaged" | `xattr -dr com.apple.quarantine ./define`. |
