# XMLYAML - the define.xml ⟷ YAML specification

How DefineYAML stores a Define-XML v2.1 submission as YAML files, and how it converts
them back. This is the normative spec; the reasoning is in the [design log](CLAUDE.md),
the commands in [CLI.md](CLI.md).

**In one paragraph:** each object (dataset, codelist, method, …) is a small YAML file.
Files refer to each other **by name**; `define build` turns names into OIDs and writes
define.xml. `define import` does the reverse. Comments in the YAML never reach the XML.

## 1. Round trip

`import` then `build` keeps every OID, reference, text, code block and ordering (where a
source has no `OrderNumber`, its document order), and
each object's XML is equivalent after canonicalisation. Only formatting differs:
attribute order, whitespace, and top-level element order (re-sorted to the XSD's
sequence). The output is meant to be valid against `arm1-0-0.xsd`; the check runs in the
test suite and the editor's Check panel, not in `build`. ARM is in scope.

Deliberately **not** kept (anything else that differs is a bug):
- `@OrderNumber` - recomputed from list position (§5).
- `SASFieldName` / `SASDatasetName` that the source omitted - written from the name when
  that is a legal SAS name (≤8 characters, no leading digit), else omitted.
- `RangeCheck/@SoftHard` - always `Soft`; it has no meaning in Define-XML (spec
  §5.3.10.1). Import reports a `Hard` one.
- The order of `TranslatedText`s: the tree's language is written first (§7).
- `en-GB` standing in for a missing `en` - written back as `en` (reported).

Reported by import as `not implemented` and dropped:
- `MethodDef/Alias`.
- `ItemDef`s that no `ItemRef` references; `def:WhereClauseRef` on a dataset's `ItemRef`;
  a second `ItemRef` to one `ItemDef` within a dataset or value list.
- `def:PDFPageRef` under `def:AnnotatedCRF` / `def:SupplementalDoc`; one with neither
  `PageRefs` nor `FirstPage`+`LastPage`; a lone `FirstPage`/`LastPage`; `PageRefs`
  beside a range.
- A dataset `def:ArchiveLocationID` that isn't its own `def:leaf`'s ID.
- Every term `Description` after the first.

`defineyaml/tests/test_complete.py` round-trips a document using every element and
attribute the Define-XML 2.1 and ARM 1.0 specs list;
`defineyaml/tests/test_spec_conformance.py` injects each Define-XML 2.1 feature the CDISC
examples lack and checks it survives import → build.

## 2. YAML rules

- **YAML 1.2** (`ruamel.yaml`, round-trip mode). In YAML 1.1, bare `NO`, `Y`, `N`, `ON`
  are booleans - which would turn Norway's country code into `false`.
- **Saves keep** comments, key order and style of everything you didn't touch.
- **Quoting**: `code:`, `name:`, `nci_code:`, `oid:` are always double-quoted. Other
  values are bare only if YAML 1.1 and 1.2 read them the same; so `"No"`, `"01"`,
  `"2.1"` stay quoted.
- **Multi-line text** (descriptions, code) is a `|` block. Its content, including the
  trailing newline (`|` vs `|-`), is kept byte for byte.
- **`define fmt`** normalises key order, 2-space indent and quoting, so a git conflict is
  always about content.
- Editor autocomplete: models export JSON Schema; add a `# yaml-language-server:` header
  by hand ([SETUP.md](../SETUP.md)).

## 3. Files

```
define/
  study.yaml                    # Study, MetaDataVersion, ODM header
  standards.yaml                # def:Standards              (optional)
  documents.yaml                # documents (aCRF, SAP, ...) (optional)
  datasets/adsl.yaml            # dataset + its variables, inline
  codelists/race.yaml           # one file per codelist
  methods/adsl/trtsdt.yaml      # one file per method
  comments/adsl__usubjid.yaml   # one file per comment
  valuelists/adlb__aval.yaml    # value list + its where clauses + value-level items
  whereclauses/alt-week4.yaml   # named where clause, shareable
  analysis-results/t14-2-1.yaml # one ARM display, its results inside
```

- Files are UTF-8. A save keeps the line endings the file has; a new file gets LF.
- One file per thing people edit or share independently. Variables stay inline: a
  dataset is one person's work, and git merges edits to different variables.
- Subdirectories are fine; the path under the kind's folder is the object's key.
- One-file-per-variable datasets are **not supported** - every `.yaml` under
  `datasets/` is a whole dataset.

## 4. Names, OIDs and references

You write names; the build derives OIDs. No counter to fight over in parallel branches,
and the OIDs stay readable.

| Object | OID | Example |
|---|---|---|
| Standard | `STD.<NAME>` | `STD.ADAMIG.1.3` |
| Dataset (ItemGroupDef) | `IG.<DS>` | `IG.ADSL` |
| Variable (ItemDef) | `IT.<DS>.<VAR>` | `IT.ADSL.TRTSDT` |
| Value-level item | `IT.<DS>.<VAR>.<ENTRY>` | `IT.ADLB.AVAL.ALT` |
| Codelist | `CL.<NAME>` | `CL.RACE` |
| Method | `MT.<PATH>` | `MT.ADSL.TRTSDT` |
| Comment | `COM.<PATH>` | `COM.ADSL.USUBJID` |
| Value list | `VL.<DS>.<VAR>` | `VL.ADLB.AVAL` |
| Where clause, inline | `WC.<DS>.<VAR>.<ENTRY>` | `WC.ADLB.AVAL.ALT` |
| Where clause, named | `WC.<PATH>` | `WC.ALT.WEEK4` |
| Leaf, dataset / document | `LF.<DS>` / `LF.<NAME>` | `LF.ADSL`, `LF.ACRF` |
| Result display / result | `RD.<PATH>` / `AR.<PATH>.<ENTRY>` | `AR.T14.2.1.ANCOVA` |

- `<PATH>` is the file path under the kind's folder; `<ENTRY>` is the entry's `name:`.
- Shared objects (methods, comments, named where clauses) take their OID from their
  **path**, not from whoever uses them.
- Slug rule: uppercase, every char outside `A-Z0-9._` → `.`, collapse repeats, trim.
- Two objects with the same OID **fail the build**, naming both files; so do two
  datasets, codelists or value lists with exactly the same name.
- A name with letters but none in `A-Z0-9` (e.g. Japanese) slugs to `X<hash of the name>`.
- **Codelists may share a slug** (`Unit (mg)`, `Unit mg`) if their OIDs differ (at least
  one `oid:`). Such a name no longer works as a reference - use `{oid: …}`.
- Import names files from names and OIDs: lower case, ASCII (accents stripped), no
  characters Windows rejects, never outside the tree; `/` still makes a subfolder.
  Objects wanting the same file get `-2`, `-3`, … and keep their `oid:`.

**Overrides**, for imported or sponsor-mandated OIDs (`define lint` lists both):
- `oid:` on an object replaces its derived OID. Import writes it only where it differs.
- `{oid: …}` in place of a name in any reference is a literal OID, no lookup. Needed
  because some imported objects have no name at all (`def:WhereClauseDef`).

```yaml
codelist: race                    # normal: by name
codelist: {oid: CL.RACE_LEGACY}   # literal OID
```

Reference fields: `codelist:`, `role_codelist:`, `method:`, `comment:`, `valuelist:`,
`same_as:`, `standard:`, `origin.document:`, `where:` (and its `any:` branches) and a
condition's `variable:`, ARM `dataset:` / `variables:` / `parameter:` / `join_comment:`, a
document reference's `ref:`, and `linked_to:`. Not a reference: `origin.source:` (free text such as `DM.STUDYID`).

**Standards** may share a name (SDTM's and ADaM's CT are both `CDISC/NCI`). A reference may
add the publishing set, the version, or both, and must when the name alone is ambiguous:
`CDISC/NCI ADaM`, `SDTMIG 3.2`, `CDISC/NCI SDTM 2015-12-18` (else `{oid: …}`). All but one
of the same-named standards need an `oid:`, as they derive the same one. Import writes the
shortest form that is unique. `standard:` on a dataset or codelist is optional -
omit it rather than leave it empty. An empty `label:` emits no `Description`.

**Build order**: validate every file → collect names → resolve references → an
unresolved reference is an error (naming it and the object it's in) → an unreferenced
codelist, method, comment or named where clause is a warning → write XML.

## 5. Order

Position in a YAML list *is* the order; numbers aren't stored:
- variable order (`ItemRef/@OrderNumber`) = position in `variables:`
- key order (`@KeySequence`) = position in `keys:`
- term order = position in `terms:`

Two things are stored because there's no list to take them from:
- `study.yaml` **`dataset_order: [ADSL, ADAE, …]`** - dataset order in the XML.
  Unlisted datasets come after, alphabetically. A name that matches no dataset is a
  lint error. Import writes it only when the source isn't alphabetical.
- **`rank:`** on terms (`@Rank`) - a value's significance (severity 1/2/3), not its
  display order. Set on all terms or none, each rank once.

## 6. Where clauses

- Several `values:` need `IN` or `NOTIN` (not `EQ`).
- **Conditions over more than one dataset need a join comment** (build error): `comment:`
  on a named clause, or on the value-list entry for inline conditions. Inline conditions
  on an ARM dataset have no comment slot - use a named clause. No join is needed when one
  dataset holds all the variables (split datasets sharing items with `same_as:`).
- **OR**: `where: {any: [...]}` on a value-list entry - each branch is a named clause or
  an inline condition list, and becomes its own `def:WhereClauseRef` (spec §5.3.9.2.1:
  several are a logical OR). Inline branch *n* gets OID `WC.<DS>.<VAR>.<ENTRY>.<n>`; the
  entry's `comment:` is the join comment of its inline branches.

  ```yaml
  where:
    any:
    - lb-lbtestcd-alb-blood   # named
    - - {variable: LB.LBTESTCD, comparator: EQ, values: [ALB]}
      - {variable: LB.LBSPEC, comparator: EQ, values: [URINE]}
  ```
- A value-list entry without `where:` emits no `def:WhereClauseRef`; lint flags it (the
  spec requires one).
- Repeated inline clauses are never merged automatically (that produces hash OIDs);
  move them to `whereclauses/` yourself.
- ARM results using more than one dataset need `join_comment:` (the same dataset listed
  twice counts once).

**Shared definitions (`same_as:`).** A variable, or a value-list entry's `item:`, with
`same_as: DATASET.VARIABLE` (or `{oid: …}`) is only an `ItemRef` to that `ItemDef`; its
`ItemRef` fields (`mandatory`, `method`, `role`, …) are its own. The target must be in
*another* dataset or value list: one dataset or value list can't list an `ItemDef` twice
(build error).

```yaml
- name: B
  where: alt-week4
  item: {name: AGE, label: Age, type: integer, same_as: DM.AGE}
```

A value-level item that is part of the dataset's key has `key_sequence:` (datasets
themselves use `keys:`).

## 7. Text

Text fields are plain strings, all in one language: `odm.language` in `study.yaml`
(default `en`), written as the `xml:lang` of each `TranslatedText`. Other languages go in
the object's `translations:`, field name -> language tag -> text:

```yaml
- name: AGE
  label: Age
  translations:
    label: {lt: "Amžius", en-GB: Age}
```

| Object | Translatable fields |
|---|---|
| dataset, variable, value-level item | `label` |
| origin | `description`, `source` (Predecessor) |
| codelist, method, comment, value list, ARM result and its `documentation:` | `description` |
| term | `decode`, `description` |
| ARM display | `title` |

- The XML has the plain text first, then the translations in file order.
- Errors: a key that isn't one of the fields above or whose field is empty; a tag that
  isn't a language tag; the same tag twice; a tag equal to `odm.language` (build and lint).
- Lint warns when `odm.context` is Submission and `odm.language` isn't English.
- Derived terms of a linked codelist have no translations.
- Import: the tree's language is `en` if every text has it (or is untagged), else a tag
  every text has (`en-*` first), so a file wholly in `en-GB` or `de` keeps it. A text
  without `en` takes its `en-*` one instead (reported). One with neither, or a language
  twice in one parent, stops the import and each is listed; `--force-lang-en` imports
  anyway, taking the first text.

## 8. Methods and code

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
  - context: R
    code: |
      trtsdt <- min(ex$EXSTDTC[ex$EXDOSE > 0], na.rm = TRUE)
```

- `expressions:` is always a list. Each `context` is required; lint warns when two share
  one (the spec allows it - the CDISC SDTM example does).
- `description:` is required when there are expressions (readers fall back to it).
- Code is escaped by lxml, never wrapped in CDATA.
- Optional `study.yaml` `expression_contexts: ["SAS 9.4", "R 4.4"]` - lint warns on
  any other context.
- ARM `programming_code:` has the same `context` + `code` shape, a `document:`
  (the program used), both, or just the `context:`. ARM `variables:` is optional per
  analysis dataset; a name means that dataset's own variable, anything else (a
  value-level or shared item) is `{oid: …}`.
- No code expressions inside where clauses (XSD-valid, but not what validators expect).

## 9. Codelists

A codelist is one of three kinds. Every kind takes the CodeList-level fields:
`description:` (CodeList/Description), `nci_code:`, `is_non_standard:` (def:IsNonStandard),
`standard:`, `sas_format_name:`, `comment:`, `aliases:`. `label:` is an editor-only display
name and is never emitted. A term's `extended:` is def:ExtendedValue (a sponsor term in
CDISC CT). The codelist-level key used to be `extended:` too: it still loads, `define fmt`
and editor saves rewrite it, and a file with both spellings is an error.

| Kind | YAML | XML |
|---|---|---|
| With labels | every term has `decode:` | `CodeListItem` |
| Values only | no term has `decode:` | `EnumeratedItem` |
| External dictionary | `external:` instead of `terms:` | `ExternalCodeList` |

Codes are case-sensitive (`PA` ≠ `Pa`) and unique within a list.

```yaml
# codelists/meddra.yaml
name: MEDDRA
label: MedDRA
type: text
external: {dictionary: MedDRA, version: "26.1"}
```

An external codelist lives in `codelists/` and is referenced like any other. `external:`
also takes `href:` (URL) and `ref:` (local instance). The dictionary is free text; the
editor suggests CT C66788 values.

### Linked codelists

*A DefineYAML extension.* Paired lists (LBTESTCD/LBTEST, TRT01PN/TRT01P) repeat the same
values: the name list's values are the code list's decodes. Instead of keeping two
copies in sync, link them:

```yaml
# codelists/lbtest.yaml
name: LBTEST
label: Laboratory Test Name
type: text
nci_code: C67154
linked_to: LBTESTCD    # values = LBTESTCD's decodes, in order
```

- Each source term becomes one value: its `decode:` as the code, plus its `nci_code`,
  `rank` and `extended`. Not `description`, `aliases` or `translations`.
- The XML is an ordinary values-only codelist. Import never creates links.
- The source must have decodes on every term and must not be linked itself (one hop).
- Errors: `linked_to:` together with `terms:`; linking to itself; two source terms with
  the same decode; `linked_to:` on an external codelist.
- Renaming the source updates `linked_to:`. `fmt` never writes the derived values in.

## 10. Element mapping

Fields that aren't obvious from the shapes above:

| Define-XML | YAML |
|---|---|
| `ItemDef/@SASFieldName` | `sas_field_name` (defaults to `name`) |
| `ItemGroupDef/@SASDatasetName` | `sas_dataset_name` (defaults to `name`) |
| `ItemGroupDef/@Domain` | `domain` |
| `def:Class` / `def:SubClass` | `class` / `subclasses` (`name`: `TIME-TO-EVENT` or `ADVERSE EVENT`; `parent_class`) |
| `Alias` (dataset, variable, codelist, term) | `aliases: [{context, name}]`; the NCI code goes in `nci_code:` |
| `ItemRef/@RoleCodeListOID` | `role_codelist` (a codelist reference) |
| `CodeList/Description`, `def:ValueListDef/Description` | `description` |
| `def:Class` absent | `class:` omitted (a non-standard ADaM dataset) |
| `CodeList/@SASFormatName` | `sas_format_name` |
| `def:CommentOID` | `comment:` (standard, dataset, variable, codelist, comment, `metadata_version`) |
| `ItemRef/@Role` | `role` |
| `@SignificantDigits` | `significant_digits` |
| `def:Origin/@Source` | `origin.data_source` (`Investigator` / `Sponsor` / `Subject` / `Vendor`) |
| `def:Origin/Description` | `origin.source` for Predecessor, else `origin.description` |
| several `def:Origin` | `origin:` as a list (a single one stays a mapping) |
| several `def:DocumentRef` in `def:Origin` | `origin.documents: [{ref, pages, title}]` (one stays `document:`/`pages:`/`pages_title:`) |
| several `def:DocumentRef` on ARM `ResultDisplay` / `Documentation` / `ProgrammingCode` | `documents:` (one stays `document:`) |
| `def:IsNonStandard` / `def:HasNoData` | `is_non_standard` / `has_no_data` (written only when true) |
| term `def:ExtendedValue` | term `extended` (separate from the codelist's `extended`) |
| term `Description` | term `description` |
| `def:DocumentRef` on method / comment | `documents: [{ref, pages, title}]` |
| `def:AnnotatedCRF` / `def:SupplementalDoc` | `documents.yaml` `annotated_crf:` / `supplemental_docs:` (name lists) |
| `def:leaf` on a dataset | `leaf: {href, title, oid}` (title defaults to the file name; `oid` is the leaf ID when it isn't `LF.<DS>`) |
| value-list `ItemRef/@KeySequence` | entry `item.key_sequence` |
| `<?xml-stylesheet?>` | `odm.stylesheet` |
| `ODM/@def:Context` | `odm.context` (`Submission` default, or `Other`) |
| `ODM/@xsi:schemaLocation` | `odm.schema_location` |
| `TranslatedText/@xml:lang` | `odm.language`, `translations:` (§7) |

## 11. Page references

Any document reference can point at pages:

```yaml
pages: [4, 5]                   # page numbers
pages: [section2.1]             # PDF bookmark names
pages: {first: 112, last: 114}  # a range
```

Numbers and ranges are `PhysicalRef`, names `NamedDestination`. Where `@Type` is the
other one (a bookmark called `12`), add `type:` (`pages_type:` on an origin). The page
label is `title:` on a document reference, or `pages_title:` on an origin. Several
`def:PDFPageRef` in one reference: `page_refs: [{pages, title, type}]` instead of
`pages:`/`title:`/`type:` (not both). Lint warns
when a Collected origin from the Investigator or Subject cites no CRF page.

## 12. Example

```yaml
# datasets/adsl.yaml
name: ADSL                     # -> IG.ADSL
label: Subject-Level Analysis Dataset
class: SUBJECT LEVEL ANALYSIS DATASET
structure: One record per subject
standard: adamig-1-3           # -> STD.ADAMIG.1.3
leaf: {href: adsl.xpt}         # -> LF.ADSL
keys: [STUDYID, USUBJID]
variables:
  - name: STUDYID              # -> IT.ADSL.STUDYID, first variable
    label: Study Identifier
    type: text
    length: 12
    mandatory: true
    origin: {type: Predecessor, source: DM.STUDYID}
  - name: TRTSDT
    label: Date of First Exposure to Treatment
    type: integer
    display_format: DATE9.
    origin: {type: Derived}
    method: adsl/trtsdt        # -> MT.ADSL.TRTSDT
  # a comment like this stays in the YAML and never reaches the XML
  - name: RACE
    label: Race
    type: text
    codelist: race             # -> CL.RACE
    origin: {type: Collected, document: acrf, pages: [4, 5]}
```
