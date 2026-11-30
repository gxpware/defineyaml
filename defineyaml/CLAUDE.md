# defineyaml (core) - design log

Why the core is built the way it is. *What* the format is lives in
[XMLYAML.md](XMLYAML.md), commands in [CLI.md](CLI.md), standard facts in
[DEFINEXML.md](../define-xml/DEFINEXML.md). This file only adds the reasons,
rejected alternatives and traps. Code cites these section numbers - keep them.

## 1. Why YAML, and why ruamel

- **Rejected**: split XML (namespaces and escaping, still XML diffs), JSON (no comments,
  and comments must stay out of the XML), TOML (deep nested lists get verbose),
  Markdown + front-matter (two parsers).
- **YAML** gives comments, line-diffable `|` blocks for derivations, and schema
  autocomplete.
- **ruamel, not PyYAML**: a save must rewrite only what changed (comments, order, style
  kept), and YAML 1.2 stops `NO`/`Y`/`N` from becoming booleans.
- **Quote more than YAML needs** so other readers (yq, YAML 1.1 parsers) can't misread
  a file.
- **`fmt`** exists so every git conflict is about content.

## 2. Why this file layout

Files follow ownership and sharing, because that's where concurrent edits collide.
Shared or long-text objects get their own file. Variables stay inline: a variable is
about 6 lines, a dataset is one person's unit, and 150 tiny files would make browsing
hostile. A one-file-per-variable layout was planned but never built.

## 3. Why names instead of OIDs

- **No shared counter**: two branches adding objects can't collide or misassign.
- **Readable OIDs** in P21 reports and reviews (`IT.ADSL.TRTSDT`, not `IT.000147`).
- **Rename** = move a file + update its references (the editor does it).
- **Shared objects derive from their path**, so a method used by two variables isn't
  named after one of them.
- **`<ENTRY>` is the entry name**, not a condition value: a two-condition clause has no
  single value.
- **Collisions fail** rather than get a suffix: a suffix depends on build order, so it
  would change between merges.
- **Repeated Standard names** are real (both CDISC examples have them), so only
  ambiguous names fall back to `{oid:}`.
- **Two escape hatches are needed together.** `oid:` keeps an imported object's own
  OID; `{oid:}` keeps references to objects that have no name to recover
  (`def:WhereClauseDef` has no `Name`). Inventing names would bake an arbitrary label
  into every reference.
- **Order is positional** because stored numbers renumber the whole list on every
  insert. `dataset_order:` and `rank:` are stored only because nothing positional exists
  to derive them from.
- **Unresolved references fail the build**: broken define.html links nearly always come
  from an undefined method or codelist.
- **Trap**: `SymbolTable.lookup()` marks its target as referenced. Emitters looking up
  their *own* OID with it hid every orphan; they use `lookup_own()`.
- **No auto-merge of identical where clauses**: content-hash OIDs are unreadable.

## 4. Examples

Moved to [XMLYAML.md](XMLYAML.md) §8 and §12.

## 5. Stack

`ruamel.yaml`; `pydantic` v2 (validation, JSON Schema); `lxml` (XML, XSD, XSLT 1.0 - so
no Saxon); `typer`; FastAPI + vanilla JS for the editor; PyInstaller single-file
binaries, so nobody has to get Python approved on a locked-down laptop. XSDs aren't
in the wheel: outside a checkout `defineyaml.xsd` reports "not run" unless
`DEFINEYAML_SCHEMA_DIR` is set.

## 6. Build order and notes per step

0 `init` · 1 `import` · 2 `build` · 3 round-trip gate (no UI until it passed) · 4 `lint` ·
5 `fmt` · 6 define.html · 7 editor · 8 CT browser ([UI log](../defineyaml-ui/CLAUDE.md) §2).
All done.

- **init**: `creation_datetime` stays blank on purpose. The build fills it from the last
  git commit touching the tree (else the newest YAML mtime), so it means "when the
  content last changed", not "when someone last ran build".
- **Round-trip gate** (`tests/test_roundtrip.py`): `_normalize_for_comparison` *is* the
  list of accepted differences - anything else is a regression. Per-object comparison,
  because the emitter re-sorts top-level elements.
- **fmt**:
  - Key order comes from the pydantic models, so a new field is placed for free. A file
    that fails validation has no order, so it is left alone.
  - Trap: ruamel stores a comment *above* a key on the *previous* key, so a naive
    reorder moves comments. `_reorder` splits and reassigns them.
  - Trap: `CommentedMap.__setitem__` re-applies the old quote style; unquoting uses
    `ordereddict.__setitem__`.
  - Values never change, including `|` vs `|-` (that reaches the XML). Gate: the build
    output is identical before and after.
  - `import`/`init` format what they write. Editor saves don't: they keep hand style, and
    `fmt` runs as the pre-commit hook.
- **define.html**: build, XML view and HTML view share `build_document_tree`, so they
  can't disagree. The stylesheet is vendored (no runtime fetch). Stylesheet names are
  checked against the folder listing, which also blocks path traversal.

## 7. Decisions

### 7.1 ARM in scope from the start

Native in 2.1, and it uses shared where clauses straight away - the best argument for
making them shareable. One file per display, because a display is what a statistician
owns.

### 7.2 External codelists

A separate model, because the schema forbids mixing a dictionary reference with terms.
They stay in `codelists/` because an ItemDef references both kinds the same way, so they
need one namespace.

### 7.3 Explicit `def:leaf` href

A derived href breaks on non-standard file names, and a wrong href gives a define.html
that looks fine and links nowhere. The title defaults to the file name: stating it twice
on 40 datasets is noise.

### 7.4 Only `en` text

Multi-language text isn't used in submissions, and modelling it would add a key to every
description. Import fails loudly instead of silently dropping text. Hard to reverse;
revisit only for a real non-US need.

### 7.5 Code in methods

The strongest case for the format: code becomes reviewable, diffable source instead of
an Excel cell. `expressions:` is always a list (one shape for the emitter and `fmt`). No
CDATA, because most parsers drop it and import would be lossy. No code in where
clauses: validators and the stylesheet expect `Comparator`.

A repeated `context:` was a model error until the spec was checked: Define-XML 2.1 doesn't
forbid it, and CDISC's own SDTM example (`MT.BMISN`) has one, so every test had to patch
that file before it would build. Now a lint warning.

### 7.6 Linked codelists

- **Expanded in `load_tree`**: every consumer (build, lint, HTML, XSD) goes through it,
  and nothing downstream needs to know links exist.
- **One hop**: rules out chains and cycles with no graph walk.
- **The derived list is re-validated**, so duplicate decodes are reported at the link.

Tests: `tests/test_linked_codelist.py`.

## 8. What the round-trip gate found

Running import → build on the two CDISC examples surfaced about 25 unmodelled
attributes; all are now in [XMLYAML.md](XMLYAML.md) "Element mapping". Walking
`define-extension.xsd` found five more that neither example uses
(`test_schema_gap_fields.py`). The schema questions are settled in
`tests/test_schema_questions.py` ([DEFINEXML.md](../define-xml/DEFINEXML.md) §2).

- **Recurring trap**: an attribute listed in the importer's "known" set but never read is
  dropped *silently* - no "not implemented" report. `IsNonStandard`, `HasNoData`,
  `ExtendedValue`, `def:Context` and `SASDatasetName` all hit it.
- The `<?xml-stylesheet?>` PI sits outside ODM, so only a whole-document diff found it.
  It isn't always `<ODM>`'s nearest sibling: `sdtm.xml` has a comment block in between,
  and reading only `getprevious()` dropped it (the roundtrip test skipped sdtm as "no
  PI"). Import scans all preceding siblings.
- `origin:` takes a mapping *or* a list: list-only would have broken every tree.
  `Variable.origins()` gives code one shape.

### 8.1 What the spec check found (2026-11-29)

Reading the Define-XML 2.1 PDF against the model found valid XML that import dropped
(several `def:WhereClauseRef` = OR, several DocumentRefs/PDFPageRefs, CodeList and
ValueListDef `Description`, `ItemDef/Alias`, `RoleCodeListOID`, external-codelist
attributes) or couldn't build (`Status="Provisional"`, `Origin Type="Other"`, a dataset
without `def:Class`, a ResultDisplay without a DocumentRef). All are modelled now;
`tests/test_spec_conformance.py` injects each into a CDISC example and checks it survives.

- **Two spellings, one shape** for "one or several": `document:` / `documents:`,
  `pages:` / `page_refs:`, origin `document:`+`pages:` / `documents:`. The single form
  stays because it's what every existing tree uses; a validator forbids both; model
  methods (`document_refs()`, `all_page_refs()`) give code one list.
- **OR is `where: {any: [...]}`**, not a list of refs: a bare list already means inline
  AND conditions, and a list mixing refs and condition lists would be ambiguous.
- **Codelist `label:` stays, editor-only**: Define-XML's CodeList has no label, and
  removing a required key would have broken every tree. `description:` is what's emitted.
- **Lint calibration**: run on both CDISC examples. Where CDISC's own example breaks a
  rule whose wording is conditional (HasNoData "if planned"; Predecessor Source "is not
  used"), the rule is a warning; a plain *must* stays an error even when the example
  breaks it (Derived without MethodOID).
- **Unknown `keys:` names** were dropped silently by the emitter; now a build error.
- **Codelist `extended:` → `is_non_standard:`**: one word meant def:IsNonStandard on the
  codelist and def:ExtendedValue on a term. The confusion was real: the CT scaffold
  (`standard_csv.codelist_detail`) turned "Codelist Extensible = Yes" into
  IsNonStandard="Yes", flagging every extensible CDISC list it created as non-standard.
  The old key still loads (a `before` validator); `fmt` and editor saves rename it in
  place (`rename_legacy_keys`, comment kept), so no tree breaks and no flag day.
