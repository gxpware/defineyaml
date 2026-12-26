# `define` CLI

Edits a define.xml v2.1 submission as a tree of YAML files ([XMLYAML.md](XMLYAML.md))
and converts between the tree and `define.xml`. Install: [SETUP.md](../SETUP.md). Every
command has `--help`.

`--source` / `--destination` default to `define`.

## `define`

Opens the web editor on a launcher:
- **Recent** - up to 10 trees opened on this machine (`~/.config/defineyaml/config.json`);
  moved/deleted ones drop off.
- **Browse** - folder picker; folders with a `study.yaml` are flagged.
- **Create** - new tree from a folder name + study name (OIDs from a slug of it; header
  pre-filled as in `init`).
- **Import** - a define.xml into a new folder, as `define import` (refuses an existing
  non-empty folder; optional `--force-lang-en`).

Opening switches the running server in place. For host/port use `define edit`.

## `define init [--destination PATH]`

Creates every object-kind directory plus `study.yaml` (absent `standards.yaml` /
`documents.yaml` load as empty). Prompts for the six required fields (ODM file OID, study
OID/name/protocol, MetaDataVersion OID/name) and pre-fills:

| Field | Value |
|---|---|
| `odm.as_of_datetime` | now (ISO 8601) |
| `odm.originator` | OS user |
| `odm.source_system` / `_version` | `DefineYAML` / tool version |
| `odm.stylesheet` | `define2-1.xsl` |
| `metadata_version.define_version` | `2.1.0` |

`odm.creation_datetime` stays blank: builds fill it with the last git commit touching the
tree, else the newest YAML mtime. Set it to override (emitted verbatim). Refuses an
existing destination.

## `define build [--source PATH] [--output define.xml]`

Resolves every reference to an OID (hard-fails on unresolved references and collisions),
then writes XML.

## `define import DEFINE_XML [--destination PATH]`

Explodes an existing define.xml v2.1 into a tree, writing `oid:` overrides only where the
OID differs from the derived one. Other languages become `translations:`; text that would
be lost stops the import unless `--force-lang-en` ([XMLYAML.md](XMLYAML.md) §7).

## `define fmt [--source PATH] [--check]`

Canonical formatting, so every git conflict is semantic:
- key order = model field order, at every level;
- bare scalars only when YAML 1.2 *and* 1.1 read the same string (`"No"`, `"Y"`, `"01"`
  stay quoted), otherwise double quotes; `code:`/`name:`/`nci_code:`/`oid:` always quoted;
- 2-space indent, sequences flush; multi-line text as `|`;
- comments stay with their line; values never change (build output identical).

Invalid files are reported and left untouched (exit 1). `--check` writes nothing and
exits 1 if anything would change. `import` and `init` format what they write.

pre-commit (`.pre-commit-hooks.yaml`: `define-fmt`, `define-fmt-check`):

```yaml
- repo: https://github.com/gxpware/defineyaml
  rev: <tag>
  hooks:
    - id: define-fmt
      args: [--source, define]   # only if the tree isn't ./define
```

## `define lint [--source PATH]`

What the XSD and models don't catch. A file that fails validation is reported and skipped.
Exits 1 only on errors.

- **error** - schema-validation failure, unresolved reference, OID collision, slug
  collision within a kind, stale `dataset_order:` name, a `keys:` name that isn't a
  variable, and every Define-XML 2.1, ODM 1.3.2, SDTMIG or ADaMIG rule that is stated as
  must/shall/required and needs no data.
- **warning** - orphan codelist/method/comment/where clause; a name reused across kinds;
  ARM `reason:`/`purpose:` outside CDISC CT; `context:` not in `expression_contexts:`
  (only once declared); two expressions sharing a context; a method with neither
  description nor expressions; a value list mixing named and inline `where:`; spec
  *should* rules; and the submission-only rules (spec §4.9), which `odm.context: Other`
  turns off.
- **info** - every `oid:` override and `{oid: …}` reference, for visibility.

The Define-XML rules, their spec sections and rule names:
[DEFINEXML.md](../define-xml/DEFINEXML.md) §3; the implementation guides': §3.1.

## `define gui [--source PATH]`

Opens the native desktop editor ([README](../defineyaml-qt/README.md)): no browser, no
server, no port. Without `--source` it shows the start screen. Needs the `defineyaml-qt`
package and, on Linux, a desktop session (`DISPLAY` or `WAYLAND_DISPLAY`); without one it
says so and exits 1. The released `define` binary doesn't include it: the desktop editor is
a separate download, `define-gui` ([SETUP.md](../SETUP.md#desktop-editor-binaries)).

## `define edit [--source PATH] [--host 127.0.0.1] [--port N] [--open/--no-open]`

Starts the web editor ([UI.md](../defineyaml-ui/UI.md)). A `--source` that isn't a
directory opens the launcher.

- **Link.** It prints `open http://127.0.0.1:8765/?token=…` and opens the browser on it.
  The token is new on every start and is the only way in: other users of the machine and
  other web pages are refused. The link works until the editor stops; don't share it.
- **Port.** 8765, or any free port if that is taken, so several users (or trees) can run
  editors side by side. With `--port` it uses that port or exits with an error.
- **Over SSH**: `define edit --no-open --port 8800`, then
  `ssh -L 8800:127.0.0.1:8800 host` and open the printed link on your own machine.
- **`--host`** other than localhost sends everything, the token included, as unencrypted
  HTTP. Prefer the tunnel.
