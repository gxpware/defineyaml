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
- **Line endings are the file's own**, not the platform's: Windows saves turned LF files into
  CRLF, so a one-word edit was a diff of the whole file (`yaml_io.write_text`).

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
- **Repeated Standard names** are real (both CDISC examples have them): a study with SDTM
  and ADaM CT has two `CDISC/NCI`. A reference adds the publishing set or version
  (`CDISC/NCI ADaM`, `standard_ref.py`), because `{oid:}` was unreadable for the common
  case. Derived OIDs aren't qualified: adding a second CT would change the first's OID.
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
  - `import` writes each file once (`format_data`), without a dump and re-parse. Its
    output must stay byte-identical to dumping and then running `format_tree`.
- **Read-only loads use libyaml** (`yaml_io.load_plain`), because parsing dominated build
  time. Anything libyaml rejects, or may read differently, goes to the round-trip loader,
  so values and errors stay those of `load()`. Without `ruamel.yaml.clib` it still works,
  only slower. Gate: `tests/test_load_plain.py`.
- **define.html**: build, XML view and HTML view share `build_document_tree`, so they
  can't disagree. The stylesheet is vendored (no runtime fetch). Stylesheet names are
  checked against the folder listing, which also blocks path traversal.
- **`define2-1-periodic.xsl`** is ours, written from scratch: datasets as periodic-table
  tiles, search, previews, back-references. It is the default for our own define.html
  (2026-12-27; it also renders a 10 MB file in seconds where the CDISC sheet takes minutes).
  Reviewers know the CDISC sheet, so `define init` still names that one in define.xml's PI,
  and both editors can switch back. Every feature works on the rendered HTML alone: Chromium 159 no longer
  runs XSLT and shows a define.xml as source, whatever its stylesheet (seen 2026-12-27;
  classic sheet too). Hrefs come from the file, so only relative, http(s) and file URLs become
  links. Gate: `tests/test_periodic_stylesheet.py`.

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

### 7.4 Plain strings plus `translations:`

Was "only `en` text": FDA submissions are English, so import failed on anything else. But
the spec allows one `TranslatedText` per language (§5.3.9.1.1), and a full editor has to
hold them. A text field stays a plain string in the tree's language (`odm.language`);
other languages sit in a sibling `translations:` map. Rejected: `str | {lang: str}` fields
- every consumer of a label or description (lint, emitter, editor, scaffolding) would have
had to handle both shapes. Import still fails rather than drop text.

### 7.5 Code in methods

The strongest case for the format: code becomes reviewable, diffable source instead of
an Excel cell. `expressions:` is always a list (one shape for the emitter and `fmt`). No
CDATA, because most parsers drop it and import would be lossy. No code in where
clauses: validators and the stylesheet expect `Comparator`.

A repeated `context:` was a model error, so every test had to patch CDISC's own SDTM example
(`MT.BMISN` has one) before it would build. ODM §3.1.1.3.9 does forbid it, but a real file
must still import: a lint warning.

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
- **ARM was modelled too strictly**: `arm-ns.xsd` lets `ProgrammingCode` hold `Code` (0..1)
  and `DocumentRef` (0..*) together, and an `AnalysisDataset` have no `AnalysisVariable`
  (0..*). So code and documents are no longer exclusive, and `variables:` is optional.

### 8.2 What the ODM and IG check found (2026-12-26)

- **A rule goes in only if standard metadata passes it.** The ADaM label rules (checks
  506-520) contradict about 50 labels of the IG itself; run as written they would have
  flagged `TRTSDT` in every study. `lint_ig.py` was run on all ADaM variables in the CDISC
  Library copy and on both CDISC examples (`test_cdisc_examples_have_no_ig_errors`).
- **Companion variables are a table, not "ends in N"**: `REGION1N` needs `REGION1`, but
  plenty of names end in N by chance.
- **An equal CORE report proves nothing about define.xml**: a damaged file gave the same
  one. So `tools/core_check.py` compares what the engine's reader extracts, not reports.

## 9. Version control (`defineyaml.vcs`)

Shared by both editors, so no UI code. It runs the `git` / `svn` executables: no new
dependency, and the user's configuration, hooks, keys and credential helpers just work
(GitPython and pysvn were rejected for that). `test_vcs_*.py`.

**The rule: when unsure, change nothing.** The files are regulatory metadata.

- Commits name their paths (`git commit --only`): what someone else staged or edited
  stays theirs. No force, reset, stash or config writes; the push refspec is spelled out,
  so no configuration can turn it into a forced or a wider push.
- A merge is made with `--no-commit`, checked, and aborted unless everything is right.
  Hence it needs a clean repository: `merge --abort` can't restore uncommitted work.
- **A clean text merge can still be broken** (duplicate key, duplicate term). Refused only
  when the result is neither side's file: what a fast-forward would bring anyway must not
  block pulling for ever. Cross-file breakage (a removed codelist) is left to lint.
- **git overwrites ignored files silently** during a merge, so incoming paths are checked.
- A conflict's three sides are the merge's own index stages, not the path read in each
  revision: after a rename that read "deleted here" and "mine" then kept our content.
- The `Recorder` holds the repository lock while a save runs, so a pull can't land between
  its two snapshots or abort over a half-written save.

Subversion traps:

- An update has no undo. Files changed on both sides are merged in a throwaway checkout
  first, set aside, and written back after the update, pinned to the revision looked at.
  The real working copy therefore never gets conflict markers.
- `svn update -q --accept ...` leaves the conflict unresolved (1.14.5): no `-q`.
- A rename is re-done as `svn move` before committing, or history stops at the rename.
- "@" in a source path needs a trailing "@"; in a `move` destination that "@" would
  become part of the name.
- Folders are never deleted from the repository; an emptied one comes back on update.
- After a commit the folders stay at the old revision, so `status -u` calls them out of
  date; only files count as incoming.

Remotes and odd repositories (`test_vcs_remotes.py`; servers on 127.0.0.1):

- **Never a prompt** (2026-12-26): `GIT_TERMINAL_PROMPT=0` alone still runs
  `GIT_ASKPASS`, `core.askPass` or `SSH_ASKPASS`, and a sync sat on the window until the
  timeout. All are switched off; credential helpers and ssh-agent are the way in. gpg's
  pinentry for signed commits is left to the user's setup.
- Contents of old versions are read with `cat-file --filters`: else git-lfs YAML comes
  back as its pointer.
- In a shallow clone the oldest commit has no parent here; asking what it changed is an
  error, not "everything was added".
- svn: an add never committed whose file is gone is reverted, else `svn commit` fails
  with E200009. A folder that is here only as unversioned YAML (a refused commit leaves
  one) is set aside for the update, or it would block pulls for ever.
- svn runs ssh for `svn+ssh`, so the ssh window is switched off for both tools
  (`base_env`).
- Not tried: git-lfs over a real LFS server, svn over http; on Windows, ssh remotes and signed
  commits (their tests need a POSIX sshd and gpg home).

The recorder reads a file again only if its size, inode or times moved (2000 files: two
full reads were ~150 ms per save on tmpfs, more on a real disk or under antivirus).
Files younger than 2 s are always read.
