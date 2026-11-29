# defineyaml (core) - design log

Why behind format, OIDs, linker, import/build/lint/fmt, define.html. Specs:
[`XMLYAML.md`](XMLYAML.md) (mapping), [`CLI.md`](CLI.md) (commands). Standard facts:
[`DEFINEXML.md`](../define-xml/DEFINEXML.md). Editor + CT browser:
[`../defineyaml-ui/CLAUDE.md`](../defineyaml-ui/CLAUDE.md). Section numbers are cited from
code - keep them.

## 1. File format: YAML 1.2 via `ruamel.yaml`

Rejected: split XML (namespaces/escaping, still XML diffs), JSON (no comments - and
comments must stay out of the XML), TOML (nested lists get verbose), Markdown+front-matter
(two parsers). YAML: block scalars diff line-by-line, comments, schema autocomplete.

`ruamel`, not PyYAML: (1) round-trip keeps comments, key order, style - a save rewrites
only what changed; (2) YAML 1.2 - under 1.1 `NO`/`Y`/`N`/`ON` are booleans, which corrupts
`NY` codes and country `NO`.

Belt and braces: code positions (`code:`, `name:`, `nci_code:`, `oid:`), leading-zero codes
and version strings are always double-quoted, for other readers (yq, 1.1 parsers).

`define fmt` canonicalises (key order, indent, quoting) so every git conflict is semantic.

## 2. File layout

```
define/
  study.yaml  standards.yaml  documents.yaml
  datasets/adsl.yaml            # ItemGroupDef + inline variables
  codelists/race.yaml           # one per codelist (incl. external)
  methods/adsl/trtsdt.yaml      comments/adsl__usubjid.yaml
  valuelists/adlb__aval.yaml    # + inline where clauses, value-level ItemDefs
  whereclauses/alt-week4.yaml   # named, shared
  analysis-results/t14-2-1.yaml # ARM
```

Granularity follows ownership and sharing. Codelists, methods, comments, value lists, ARM
displays: one file each (shared or long text). Variables inline: ~6 lines each, the dataset
is the ownership unit, git merges edits to different variables. Escape hatch: `datasets/adsl/`
with `_dataset.yaml` + one file per variable.

## 3. OIDs and references

**OIDs are derived, not stored - but storing one is allowed.** References are by name;
the build resolves names to OIDs. No shared counter (parallel branches can't collide),
legible OIDs (`IT.ADSL.TRTSDT`), rename = file move + find-replace.

| Object | OID | Example |
|---|---|---|
| Standard | `STD.<name>` | `STD.ADAMIG.1.3` |
| ItemGroupDef | `IG.<DS>` | `IG.ADSL` |
| ItemDef | `IT.<DS>.<VAR>[.<ENTRY>]` | `IT.ADLB.AVAL.ALT` |
| CodeList | `CL.<NAME>` | `CL.RACE` |
| MethodDef / CommentDef | `MT.`/`COM.<PATH>` | `MT.ADSL.TRTSDT` |
| ValueListDef | `VL.<DS>.<VAR>` | `VL.ADLB.AVAL` |
| WhereClauseDef | inline `WC.<DS>.<VAR>.<ENTRY>`, named `WC.<PATH>` | `WC.ALT.WEEK4` |
| def:leaf | `LF.<DS>` / `LF.<NAME>` | `LF.ACRF` |
| ResultDisplay / AnalysisResult | `RD.<PATH>` / `AR.<PATH>.<ENTRY>` | `AR.T14.2.1.ANCOVA` |

- `<ENTRY>` is the entry's `name:`, not the condition value (two-condition clauses have no
  single value).
- Shared kinds (methods, comments, named where clauses) derive from **path**, not from an
  arbitrary consumer. Only single-owner kinds derive from the parent.
- Slug: uppercase, `[^A-Z0-9._]`→`.`, collapse, strip. Pure function of `(kind, path/name)`.
- **Collision → hard fail**, naming both files. No suffix: it would be order-dependent.
- **Standard names can repeat** (two CT vintages, two IG versions - seen in both CDISC
  examples). Unique name = reference key; ambiguous ones key by name+PublishingSet+Version
  and are reachable only by `{oid:}`.
- `dataset.standard:` / `codelist.standard:` are optional (schema-optional StandardOID).

**`oid:` override** on any object: import continuity (written only where it differs from
derived) or mandated conventions. Lint reports it.

**`{oid: ...}` reference**: every `Ref` field accepts a literal OID. Needed alongside the
override because some targets have no recoverable name (`def:WhereClauseDef` has no `Name`);
inventing one would bake a name nobody chose into every reference. Importer: names where
clean, `{oid:}` + `oid:` otherwise. Lint reports it. `origin.source:` (Predecessor) is free
text, not a Ref; `origin.data_source:` is a `Literal` vocabulary.

**Ordering is positional, never stored**: `OrderNumber` = list index, `KeySequence` =
`keys:` position, term `OrderNumber` = index. Stored numbers would renumber on every insert.
Exceptions, both stored because nothing positional exists to derive them from:
- `Term.rank` (`@Rank`) - semantic significance, not display order. All-or-none, distinct.
- `study.yaml` `dataset_order:` - datasets are separate files. Unlisted ones sort after,
  alphabetically; lint flags stale names; import writes it only when not alphabetical.

**Linker**: load + validate every file → symbol table → resolve refs (`{oid:}` no lookup) →
unresolved = hard error with file/line → orphans = warning → emit. Broken define.html links
almost always trace to an undefined reference, so catching it at build is most of the value.
`SymbolTable.lookup_own()` exists because `lookup()` marks the target referenced - emitters
looking up their own OID with it hid every orphan.

**Where clauses**: multiple `values:` need `IN`/`NOTIN`; cross-dataset clauses need a
comment (error, `xml_emit._where_clause_def`, counted via `SymbolTable.item_dataset()`);
duplicate inline clauses warn (no auto-merge - content hashes make unreadable OIDs); no OR
(Define-XML has none; use `same_as:`).

## 4. Worked examples

```yaml
# datasets/adsl.yaml
name: ADSL                     # -> IG.ADSL
label: Subject-Level Analysis Dataset
class: SUBJECT LEVEL ANALYSIS DATASET
standard: adamig-1-3
leaf: {href: adsl.xpt}         # ID LF.ADSL
keys: [STUDYID, USUBJID]
variables:
  - name: TRTSDT               # -> IT.ADSL.TRTSDT
    label: Date of First Exposure to Treatment
    type: integer
    origin: {type: Derived}
    method: adsl/trtsdt        # -> MT.ADSL.TRTSDT
  - name: RACE
    codelist: race             # -> CL.RACE
    origin: {type: Collected, document: acrf, pages: [4, 5]}
```

```yaml
# methods/adsl/trtsdt.yaml
name: Treatment Start Date
type: Computation
description: |
  Date part of the earliest non-missing EXSTDTC where EXDOSE > 0.
expressions:
  - context: SAS 9.4
    code: |
      trtsdt = datepart(min(of _exstdtc[*]));
```

Comments never reach the XML.

## 5. Stack

`ruamel.yaml` (round-trip), `pydantic` v2 (validation + JSON Schema for editor
autocomplete), `lxml` (emit, XSD against `arm1-0-0.xsd`, XSLT 1.0 - no Saxon), `typer`,
FastAPI + vanilla JS (`defineyaml-ui`), `uv` + `pyinstaller` single-file binaries (no
"get Python approved" fight). XSDs aren't in the wheel: `defineyaml.xsd` reports "not run"
outside a checkout unless `DEFINEYAML_SCHEMA_DIR` is set.

## 6. Build order

0 `init` · 1 `import` · 2 `build` · 3 round-trip gate (no UI before it passed) · 4 `lint` ·
5 `fmt` · 6 define.html · 7 UI · 8 CT/standards browser (UI log §2). All implemented.

- **init** (`scaffold_tree`, prompts in `cli.py`): pre-fills the ODM header (now, OS user,
  DefineYAML + version, `define2-1.xsl`, `2.1.0`). `creation_datetime` left blank on purpose:
  the build fills it from the last git commit touching the tree, else newest YAML mtime,
  else now. A set value is emitted verbatim (round-trips).
- **Round-trip gate** (`tests/test_roundtrip.py`): import → build on both vendored CDISC
  examples; XSD-valid, every OID/reference/text/order survives, per-object canonical XML
  equal. `_normalize_for_comparison` is the list of accepted gaps - anything else is a
  regression. Whole-document compare isn't used: the emitter reorders top-level children
  to the XSD sequence.
- **fmt**: key order = pydantic field order (walked alongside the validated instance, so
  unions resolve); invalid files are left untouched (exit 1). Comment placement is the hard
  part - ruamel stores a key's leading comment on the *previous* key's token, so `_reorder`
  splits and reassigns them. Plain scalars only when YAML 1.2 *and* 1.1 read the same string,
  else double quotes. Trap: `CommentedMap.__setitem__` re-applies the old quote style, so
  unquoting uses `ordereddict.__setitem__`. Values never change (chomping reaches the XML);
  gate = identical build before/after. `import`/`init` end with `format_tree`; editor saves
  don't (they keep hand style; fmt is the pre-commit hook).
- **define.html**: `xml_emit.build_document_tree` is shared by build/XML/HTML so they can't
  diverge. Stylesheet vendored (lexjansen, MIT), pluggable: every `stylesheets/*.xsl`, stem
  membership-checked (also the path-traversal guard).

## 7. Resolved decisions

### 7.1 ARM in scope

Native in 2.1; exercises shared where clauses at once. One file per ResultDisplay (the unit
a statistician owns), results inside. `programming_code`: `code:` or `document:`, not both.
More than one analysis dataset requires `join_comment` (error), same rule as §3's
cross-dataset where clause.

### 7.2 External codelists

Discriminated union on `external:` (the schema forbids mixing with items). Same
`codelists/` dir and symbol table - `CodeListRef` targets both. `terms`/`extended`/`nci_code`
rejected by pydantic; CT lint rules skip external lists. Dictionary field gets a datalist
from CT C66788 (fallback sample list); free text, never a `def:Standard`.

A term without `decode:` emits `EnumeratedItem`; `terms:` must be uniform (schema choice).
`codelist.standard:` resolves like `dataset.standard:`.

### 7.3 `def:leaf` explicit href

Derived hrefs break on non-standard names and formats, and a wrong href links nowhere.
`title:` defaults to the basename; dataset leaf ID is derived (single owner). Documents
are explicit; `annotated_crf:`/`supplemental_docs:` are name lists into `documents:`.

### 7.4 `xml:lang` hard-coded `en`

Multi-language is unused in submissions; modelling it adds a key everywhere. The importer
**fails loudly** on non-`en` or multiple TranslatedText (lists XPaths; `--force-lang en`).
Hard to reverse - revisit only for a real non-US need.

### 7.5 FormalExpression in MethodDef

The strongest case for the format: code as a block scalar is diffable, reviewable source.
- `expressions:` is always a list. `|` block scalars; whitespace fidelity is a hard
  requirement. Chomping is preserved, not normalised (§6 fmt).
- lxml escapes; no CDATA (parsers drop it, making import lossy).
- `context:` linted against `study.yaml` `expression_contexts:` (also ARM code). Duplicate
  context → error. Expressions without `description:` → error (the fallback reader needs it).
- Child order from the XSD, not YAML.
- Not in where clauses: XSD-valid, but Define-XML rules, the stylesheet and validators expect
  `Comparator`. Opt-in only if a need appears.

### 7.6 Linked codelists

Spec: [XMLYAML.md](XMLYAML.md) "Linked codelists". Paired lists (TESTCD/TEST) repeat values.
- Expanded in `load_tree`, so every consumer sees plain `EnumeratedItem`s; round-trip and
  import unaffected.
- Source decodes → target codes (the CDISC shape). One hop: a linked list can't be a source
  (no chains/cycles).
- `terms` optional only via a before-validator (terms *or* `linked_to:`).
- Derived list re-validated (duplicate decodes surface at the link). Carries `nci_code`,
  `rank`, `extended`; not `description`/`aliases`.

Tests: `tests/test_linked_codelist.py`.

## 8. Round-trip findings

Gaps found by the round-trip gate, each confirmed on the bundled examples and now
modelled (details in [XMLYAML.md](XMLYAML.md)): `SASFieldName`, `def:CommentOID` on four
kinds, `@Domain`, `SASFormatName`, optional StandardOID and `def:leaf`, `@Role`, `same_as`
keeping MethodOID/Role, `SignificantDigits`, `def:Origin/@Source`, AnnotatedCRF /
SupplementalDoc, the `<?xml-stylesheet?>` PI (outside ODM - found by a whole-doc c14n diff),
`PDFPageRef/@Title`, named-destination pages (`Type` inferred from int vs str pages, not
stored), `def:SubClass`, `IsNonStandard`/`HasNoData` (YesOnly → bool), term
`ExtendedValue` (independent of list-wide `IsNonStandard`), non-Predecessor `description:`,
multiple `DocumentRef`s on comments and methods, Aliases on datasets/codelists/terms
(`nci:ExtCodeID` only via `nci_code:`), `@Rank`. Lint `collected-origin-page-ref` warns on a
Collected Investigator/Subject origin without a page.

Recurring trap: an attribute on the importer's known-attributes list but never read is
dropped **silently** (no "not implemented" report). `IsNonStandard`, `HasNoData`,
`ExtendedValue`, `def:Context`, `SASDatasetName` all hit it.

**Resolved**: the four former schema questions are settled by `tests/test_schema_questions.py`
([DEFINEXML.md](../define-xml/DEFINEXML.md) §2). Schema content neither example uses (found
by walking `define-extension.xsd`): multiple origins, `ODM/@def:Context`,
MetaDataVersion comment, `SASDatasetName`, term `Description` - modelled,
`test_schema_gap_fields.py`. `origin:` is a mapping *or* a list (a list-only switch would
break every tree); `Variable.origins()` gives one shape.

**Open**: `IsNonStandard` and `@href` on an external codelist - not modelled, per §7.2.
