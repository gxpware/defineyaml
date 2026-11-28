# `define` CLI

The `define` command edits a define.xml v2.1 submission as a tree of YAML
files (see `CLAUDE.md` for the file layout and OID derivation rules) and
converts between that tree and a real `define.xml`.

## Install

```sh
uv sync --all-packages      # from the repo root: core + defineyaml-ui + dev tools
```

This installs the `define` console script into `.venv/bin/`. Run it via
`uv run define ...`, or activate the venv (`source .venv/bin/activate`) and
run `define ...` directly. Core only (no editor): `pip install ./defineyaml`;
`define edit` additionally needs `./defineyaml-ui`.

## Commands

### `define` (no arguments)

Opens the web editor to a **launcher** screen with three ways in:

- **Recent** - up to 10 trees you've opened before (per machine, in
  `~/.config/defineyaml/config.json`), most-recent first, each labelled with
  its study/protocol name. A tree that's been moved or deleted quietly drops
  off the list. One click reopens it.
- **Browse** - a folder picker; navigate to a `define/` tree you already have
  (folders containing a `study.yaml` are flagged) and open it.
- **Create** - a new tree in the folder you've browsed to: a folder name plus a
  study name. The OIDs are derived from a slug of the study name and the ODM
  header is pre-filled (see `define init` below) - all editable in `study.yaml`
  afterward.

Opening or creating one points the running server at it in place - no restart -
and moves it to the front of the Recent list. `define edit` (with its explicit
`--source`) does the same. For an explicit host or port, use `define edit`.

```sh
define            # the launcher: recent trees, browse, or create
```

### `define init`

Scaffolds a new `define/` file tree from scratch (`src/defineyaml/scaffold.py`):
a subdirectory for every object kind (`datasets/`, `codelists/`, `methods/`,
`comments/`, `valuelists/`, `whereclauses/`, `analysis-results/`), plus a
`study.yaml`. `standards.yaml`/`documents.yaml` aren't created - both are
optional (an absent file loads as empty) - so there's nothing to put in either
until there's real content.

Prompts interactively for the six fields `StudyFile` actually requires (an
ODM file OID; the Study's own OID, name and protocol name; the
MetaDataVersion's OID and name). On top of those, the ODM header is
**pre-filled** so a fresh tree builds a spec-complete `define.xml` header
without hand-editing:

| `study.yaml` field | Seeded with |
|---|---|
| `odm.as_of_datetime` | now, local time, ISO 8601 |
| `odm.originator` | the current OS user |
| `odm.source_system` / `odm.source_system_version` | `DefineYAML` / this tool's version |
| `odm.stylesheet` | `define2-1.xsl` (the `<?xml-stylesheet?>` href) |
| `metadata_version.define_version` | `2.1.0` |

`odm.creation_datetime` is deliberately **left blank**. The XSD-required
`CreationDateTime` is filled at build time (`define build`, "View
define.xml"/"View define.html") from the define tree's **latest modification**:
if the tree is a git working tree, the date of the last commit that touched it
(`git log -- .` - deletes and renames included); otherwise the newest
`*.yaml`/`*.yml` file's mtime. Set `odm.creation_datetime` explicitly to
override; it's then emitted verbatim (so a re-imported define.xml keeps its
original stamp). The web editor shows the would-be value as the field's
placeholder.

All of it stays hand-editable in `study.yaml` afterward, same as everything
else. Refuses to run - before prompting for anything - if the destination
already exists, so it never overwrites an in-progress tree.

```sh
define init [--destination PATH]
```

| Option | Default | Meaning |
|---|---|---|
| `--destination` | `define` | Root of the file tree to create |

### `define build`

File tree &rarr; `define.xml`. Runs the linker pass (resolve every
`codelist:`/`method:`/`comment:`/`valuelist:`/... reference to an OID, hard-fail
on collisions or unresolved references), then emits XML.

```sh
define build [--source PATH] [--output PATH]
```

| Option | Default | Meaning |
|---|---|---|
| `--source` | `define` | Root of the file tree to build |
| `--output` | `define.xml` | Path to write the generated define.xml |

### `define fmt`

Canonical formatting (`src/defineyaml/fmt.py`) - the `black` of the define, so
any conflict git reports is a real semantic one, not whitespace or key order:

- **Key order** follows the owning model's field-declaration order (`name`,
  `label`, `class`, ... for a dataset; `code`, `decode`, `rank`, `nci_code`, ...
  for a term), at every nesting level.
- **Quoting** is minimal and always double: a value is left bare only when both a
  YAML 1.2 *and* a YAML 1.1 reader would load it back as the same string (so
  `"No"`, `"Y"`, `"2.1"`, `"01"` stay quoted; `'adcm.xpt'` loses its quotes);
  `code:`/`name:`/`nci_code:`/`oid:` are always double-quoted; multi-line text is
  a `|` block literal.
- **2-space indent**, sequences flush with their key.
- **Comments survive** and stay with the line they describe, including a
  comment that sits between two list items.
- **Values never change** - `define build` emits byte-identical XML before and
  after (block-literal chomping included).

A file that fails model validation (or YAML parsing) is reported and left
byte-for-byte untouched; the command then exits 1. `define import` and
`define init` both finish by formatting what they wrote, so a fresh tree starts
canonical.

```sh
define fmt [--source PATH] [--check]
```

| Option | Default | Meaning |
|---|---|---|
| `--source` | `define` | Root of the file tree to reformat |
| `--check` | off | Write nothing; list files that would change and exit 1 if any would (CI / pre-commit) |

**pre-commit.** The repo ships `.pre-commit-hooks.yaml` with two hooks,
`define-fmt` (rewrites) and `define-fmt-check` (fails only). In a repository
holding a `define/` tree:

```yaml
- repo: https://github.com/gxpware/defineyaml
  rev: <tag>
  hooks:
    - id: define-fmt
      args: [--source, define]   # only if the tree isn't at ./define
```

### `define lint`

Everything the XSD and the pydantic models don't already catch on their own
(`src/defineyaml/lint.py`). Tolerant, unlike `build`: one file failing schema
validation is reported and skipped, not fatal to every other check.

- **error** - would also fail `define build`: a schema-validation failure, an
  unresolved reference or OID collision (xref integrity, reusing the real
  linker + `build_odm`), or a slug collision between two objects of the same
  kind (two names that normalise to the same derived OID - checked
  proactively, ahead of a full build).
- **warning** - schema-valid but worth a look: an orphaned codelist/method/
  comment/where-clause nothing references (this also covers a named
  where-clause unused by both ARM and value lists, since both resolve
  through the same symbol-table lookup); a name reused across different
  object kinds; an `AnalysisResult` `reason:`/`purpose:` outside the CDISC
  2.1 controlled list; a `FormalExpression`/`ProgrammingCode` `context:` not
  declared in `study.yaml`'s `expression_contexts:` (silent until a study
  opts in by declaring a non-empty list); a method with neither
  `description:` nor `expressions:`; a value list whose entries mix named
  `where:` references and inline condition lists; a `Collected` origin whose
  `data_source:` is `Investigator` or `Subject` but which cites no CRF page
  (`document:`/`pages:`) - Define-XML requires a `def:PDFPageRef` there.
- **info** - CLAUDE.md §3's `{oid: ...}` and `oid:` escape hatches, surfaced
  for visibility (every occurrence in the tree), not because either is wrong.

Exits 1 only if any **error**-level finding exists.

```sh
define lint [--source PATH]
```

| Option | Default | Meaning |
|---|---|---|
| `--source` | `define` | Root of the file tree to lint |

### `define import`

Parse an existing define.xml v2.1 and explode it into the file tree,
writing `oid:` overrides only where the existing OID differs from what would
be derived.

```sh
define import DEFINE_XML [--destination PATH]
```

| Argument / Option | Default | Meaning |
|---|---|---|
| `define_xml` | *(required)* | Existing define.xml v2.1 to import |
| `--destination` | `define` | Root of the file tree to write |

### `define edit`

Starts the local web editor (package `defineyaml-ui`, which must be installed - see
[`../defineyaml-ui/UI.md`](../defineyaml-ui/UI.md) for everything the editor does).
If `--source` isn't a directory it opens the launcher instead of erroring.

```sh
define edit [--source PATH] [--host HOST] [--port PORT] [--open/--no-open]
```

| Option | Default | Meaning |
|---|---|---|
| `--source` | `define` | Root of the file tree to edit |
| `--host` | `127.0.0.1` | Interface to bind to |
| `--port` | `8765` | Port to bind to |
| `--open` / `--no-open` | `--open` | Open the editor in a browser on startup |

## Status

Every command is implemented: `init` (step 0, ahead of the numbered build
order in `CLAUDE.md` §6), `import` (1), `build` (2), `lint` (4), `fmt` (5) and
`edit` (7, which also renders define.html - step 6). `--help` works on the
app and on every subcommand (`define build --help`, etc).
