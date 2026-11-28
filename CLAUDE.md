# DefineYAML - repository map

A uv workspace in three parts. Each part's `CLAUDE.md` is its design log (the *why*,
alternatives rejected, evidence) and is loaded when working inside that directory; the
other `.md` files are reader-facing specs.

| Part | Is | Specs | Design log |
|---|---|---|---|
| `define-xml/` | The input standard: Define-XML v2.1 / ODM 1.3.2 / ARM 1.0 XSDs (`schema/`), CDISC example submissions (`examples/`) | [`DEFINEXML.md`](define-xml/DEFINEXML.md) - schema facts + business rules, each with its evidence | - |
| `defineyaml/` | Core package `defineyaml`: models, OIDs, linker, import/build/lint/fmt/init, `define` CLI, define.html XSLT, generic tree I/O (`defineyaml.tree`) | [`XMLYAML.md`](defineyaml/XMLYAML.md), [`CLI.md`](defineyaml/CLI.md) | [`defineyaml/CLAUDE.md`](defineyaml/CLAUDE.md) |
| `defineyaml-ui/` | Package `defineyaml_ui`: FastAPI + vanilla-JS editor, NCI EVS / local-CSV CT browser (`cdisc/`) | [`UI.md`](defineyaml-ui/UI.md), [`LOCALCT.md`](defineyaml-ui/LOCALCT.md) | [`defineyaml-ui/CLAUDE.md`](defineyaml-ui/CLAUDE.md) |

Shared: [`SETUP.md`](SETUP.md) (dev env, binaries, CI), `packaging/`, `.github/workflows/`.

## Rules

- **Dependency direction is one-way:** `defineyaml_ui` → `defineyaml`. Core imports the UI
  only lazily, in `cli.py`'s `define edit` / bare `define`. Anything core needs (e.g.
  `define lint` needs `defineyaml.tree`) lives in core.
- **A fact about the standard goes in `DEFINEXML.md`** (with its source: XSD file, test,
  or prose spec); how the YAML represents it goes in `XMLYAML.md`; why, in the design
  log. State each once and link - don't restate.
- **Don't claim what wasn't checked.** The CDISC prose specs aren't vendored and P21
  isn't available; say so rather than asserting a rule.
- Keep specs in sync when a decision changes; keep `README.md` user-facing.

## Commands

```sh
uv sync --all-packages                         # everything
uv run pytest -q                               # both packages (~1 min)
uv run pytest defineyaml/tests/test_roundtrip.py -q   # import→build hard gate
uv run pre-commit run --all-files              # ruff + format + whitespace
```

Tests compute data paths from the repo root (`Path(__file__).resolve().parents[2]`),
so they run from any cwd. Test basenames must stay unique across both `tests/` dirs
(pytest prepend import mode, no `__init__.py`).

Lint uses ruff's full default rule set (root `pyproject.toml`). Catch specific
exceptions: for "skip one unreadable YAML file" use `defineyaml.io.yaml_io.LOAD_ERRORS`;
a broad `except Exception` needs a `# noqa: BLE001` and a reason.
