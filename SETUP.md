# SETUP - development and binaries

## Prerequisites

- **[uv](https://docs.astral.sh/uv/)** - the only manual install; it manages Python,
  the venv and the lockfile.
- **Python 3.12** (`.python-version`; CI and releases use it). `>=3.11` is the declared
  floor but untested.
- No C toolchain: `lxml`, `pydantic-core`, `duckdb` ship wheels.

## Development

```sh
uv sync --all-packages        # venv + both packages + dev tools
uv run pre-commit install     # ruff, ruff-format, whitespace hooks
```

| Part | Package | Depends on |
|---|---|---|
| `define-xml/` | - (data) | - |
| `defineyaml/` | `defineyaml` | `ruamel.yaml`, `pydantic`, `lxml`, `typer` |
| `defineyaml-ui/` | `defineyaml-ui` | `defineyaml`, `fastapi`, `uvicorn`, `duckdb` |
| root `dev` group | - | `pytest`, `pyinstaller`, `pre-commit` |

`uv sync --package defineyaml` installs core only (`define edit` then says how to add
the editor).

```sh
uv run define                                  # editor launcher
uv run define edit --source path/to/define     # editor on a tree, 127.0.0.1:8765
uv run pytest                                  # both packages, ~1.5 min
uv run pytest defineyaml/tests/test_roundtrip.py -q   # import→build gate
uv run pre-commit run --all-files
```

Tests are self-contained: CDISC examples + XSDs in `define-xml/`, an example tree in
`defineyaml/examples/define/`, trimmed CSV exports in `defineyaml-ui/tests/fixtures/cl-dsb/`.
The CDISC prose specs aren't vendored; nothing depends on them.

Browser UAT (112 cases, ~15 min, system Chromium, not in pytest):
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
./dist/define edit --source some/define   # the real smoke test (static assets + XSLT)
```

[`packaging/define.spec`](packaging/define.spec) bundles both packages' data files
(static assets, XSLT; found via `Path(__file__).parent`) and uvicorn's lazily imported
submodules. No XSD is bundled.

| OS | Notes |
|---|---|
| Linux | Built in `debian:12` (glibc 2.36); runs on newer Debian/Ubuntu/Arch. No musl/Alpine build. |
| macOS | Unsigned: `xattr -dr com.apple.quarantine ./define`, or sign/notarize. Separate arm64 / x86_64 builds. |
| Windows | SmartScreen/AV may flag unsigned onefile builds - sign, or ship `--onedir`. MSI: `packaging/windows/define.wxs`. |

### CI/CD (`.github/workflows/`)

- **`ci.yml`** (push to `main`, PRs): pre-commit, then pytest on Linux, macOS, Windows.
- **`release.yml`** (published Release; `workflow_dispatch` = dry run):

| Job | Produces |
|---|---|
| `linux` x86_64/aarch64 (`debian:12` container) | `define-linux-<arch>.tar.gz`, `.deb`, Arch `.pkg.tar.zst` |
| `macos` arm64/x86_64 | `define-macos-<arch>.tar.gz` |
| `windows` | `define-windows-x86_64.zip`, `DefineYAML-<v>-x64.msi` |
| `release` | `SHA256SUMS`, attaches everything |

aarch64 uses the free `ubuntu-24.04-arm` runner (public repos only). The MSI installs to
`%ProgramFiles%\DefineYAML` and adds it to `PATH`; pre-release suffixes are stripped from
its version (must be numeric).

### Linux packages

[nfpm](https://nfpm.goreleaser.com/) from [`packaging/nfpm.yaml`](packaging/nfpm.yaml):
the binary at `/usr/bin/define` plus docs, no dependencies. AUR: `packaging/PKGBUILD`
(`defineyaml-bin`; per release `updpkgsums` and `makepkg --printsrcinfo > .SRCINFO`).

```sh
VERSION=0.1.0 ARCH=amd64 nfpm package -f packaging/nfpm.yaml -p deb -t dist/
```

**Alpine**: not packaged (glibc binary; no guaranteed musl `duckdb` wheel). Use
`pipx install ./defineyaml && pipx inject defineyaml ./defineyaml-ui`, or the glibc binary
under `gcompat`.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `FileNotFoundError: …/defineyaml_ui/static/index.html` | Data files not collected - build from `define.spec`. |
| `ModuleNotFoundError: uvicorn.protocols…` | uvicorn submodules missing - build from `define.spec`. |
| `ModuleNotFoundError: fastapi` | Built without `defineyaml-ui`; run `uv sync --all-packages`. |
| ~45-60 MB binary | Expected (CPython + lxml + duckdb + uvicorn). |
| macOS "define is damaged" | `xattr -dr com.apple.quarantine ./define`. |
