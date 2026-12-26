# DefineYAML

uv workspace, five parts. Each part's `CLAUDE.md` is its design log (why, rejected
alternatives, evidence); other `.md` files are reader-facing specs.

- `define-xml/` - Define-XML 2.1 / ODM 1.3.2 / ARM 1.0 XSDs, CDISC examples. Spec: [`DEFINEXML.md`](define-xml/DEFINEXML.md).
- `defineyaml/` - core: models, OIDs, linker, import/build/lint/fmt/init, `define` CLI, XSLT, `defineyaml.tree`. Specs: [`XMLYAML.md`](defineyaml/XMLYAML.md), [`CLI.md`](defineyaml/CLI.md).
- `defineyaml-editor/` - `defineyaml_editor`: logic both editors share (operations, standards, CT, versioning). No web or GUI framework.
- `defineyaml-ui/` - FastAPI + vanilla-JS editor, CT browser. Specs: [`UI.md`](defineyaml-ui/UI.md), [`LOCALCT.md`](defineyaml-ui/LOCALCT.md).
- `defineyaml-qt/` - native desktop editor (PySide6 Widgets), `define gui`. User guide: [`README.md`](defineyaml-qt/README.md).
- Shared: [`SETUP.md`](SETUP.md), `packaging/`, `.github/workflows/`.

## Rules

- Imports go one way: `defineyaml_ui` and `defineyaml_qt` → `defineyaml_editor` → `defineyaml`. The two front ends never import each other. Core imports them lazily, in `cli.py` (`define edit` / `define gui` / bare `define`).
- Standard facts (with source) → `DEFINEXML.md`; YAML representation → `XMLYAML.md`; why → design log. State once, link.
- Don't claim what wasn't checked (CDISC prose specs not vendored, no P21).
- Keep specs in sync with decisions; `README.md` stays user-facing.
- Test basenames unique across all `tests/` dirs (prepend import mode, no `__init__.py`).
- Ruff full defaults. Catch specific exceptions (`defineyaml.io.yaml_io.LOAD_ERRORS` for unreadable YAML); broad `except Exception` needs `# noqa: BLE001` + reason.

## Commands

```sh
uv sync --all-packages
uv run pytest -q                                      # ~1 min, any cwd
uv run pytest -q -n auto                              # same, in parallel (pytest-xdist)
uv run pytest defineyaml/tests/test_roundtrip.py -q   # import→build gate
uv run pre-commit run --all-files
```
