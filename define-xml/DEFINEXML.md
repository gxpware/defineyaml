# DEFINEXML - the Define-XML v2.1 standard, as this project relies on it

The input standard, not this tool's design: vendored schema, CDISC examples, and every
Define-XML 2.1 / ODM 1.3.2 / ARM 1.0 fact the model and `define lint` rely on - each with
its source (XSD, test, or prose spec) so it can be re-checked. The schema, examples and
stylesheet here match the CDISC **Define-XML v2.1.11** package (2026-03-27) apart from
line endings. Its specification PDF (*Define-XML v2.1*, 2019-05-15) is not vendored but
was read for §3 (cited as "spec §N"); the ARM 1.0 and ODM 1.3.2 prose specs were not.

## 1. Contents

| Path | What | Used by |
|---|---|---|
| `schema/cdisc-odm-1.3.2/` | ODM 1.3.2 foundation | XSD validation |
| `schema/cdisc-define-2.1/` | Define-XML 2.1 extension + enumerations | XSD validation |
| `schema/cdisc-arm-1.0/` | ARM 1.0 extension (`arm1-0-0.xsd` is the entry point) | XSD validation |
| `schema/core/` | `xlink.xsd`, `xml.xsd`, `xmldsig-core-schema.xsd` | imported by the above |
| `examples/adam.xml`, `examples/sdtm.xml` | CDISC example submissions | round-trip gate (`defineyaml/tests/test_roundtrip.py`) and most model tests |

**Validate against `schema/cdisc-arm-1.0/arm1-0-0.xsd`**, not `define2-1-0.xsd`: it
transitively redefines the whole ODM → define-extension → arm-extension chain, while
`define2-1-0.xsd` alone does not pull in ARM. Validation runs in the test suite and the
editor's Check panel; no XSD ships in the `define` binary.

## 2. Schema facts (checked against the XSD here)

| Fact | Source |
|---|---|
| `MethodDef` children are `Description, FormalExpression*, Alias*, def:DocumentRef*` - `def:DocumentRef` is appended at the *end* by `MethodDefElementExtension`'s redefine | `define-extension.xsd`; `test_methoddef_documentref_before_formalexpression_is_invalid` |
| `def:WhereClauseDef` uses plain `odm:RangeCheck`, whose content is `(CheckValue+ \| FormalExpression+)` - so `FormalExpression` there is XSD-valid | `test_formal_expression_in_wc_rangecheck_is_schema_valid` |
| `def:Origin/@Type` (`OriginType`) is one flat enumeration, with no standard-dependent split | `define-enumerations.xsd` |
| `arm:AnalysisResult/@AnalysisReason` and `@AnalysisPurpose` are each a *union* of the CDISC controlled list with free text - sponsor-extensible CT, not closed enums | `arm-ns.xsd`; `test_analysis_reason_and_purpose_ct_matches_the_vendored_xsd` (against `defineyaml/src/defineyaml/ct.py`) |
| `CodeList` content is a three-way choice, never mixed: `CodeListItem*` (has `Decode`) \| `EnumeratedItem*` (no `Decode`) \| `ExternalCodeList` | ODM foundation |
| `def:IsNonStandard`, `def:HasNoData` (on `ItemGroupDef`, `ItemRef`) and `def:ExtendedValue` (on `CodeListItem` / `EnumeratedItem`) are `odm:YesOnly` - present as `"Yes"` or absent; no `"No"` | define extension |
| `def:PDFPageRef/@Type` is `PhysicalRef` (page numbers) or `NamedDestination` (PDF bookmark names, e.g. `section2.1`); `@FirstPage` / `@LastPage` are `odm:integer` with no named alternative | define extension |
| `def:DocumentRef` under `CommentDef` and `MethodDef` is `maxOccurs="unbounded"` | define extension |
| `def:SubClass/@Name` (`ItemGroupSubClass`) is a closed 2-value restriction: `TIME-TO-EVENT`, `ADVERSE EVENT`; `@ParentClass` is a union of `ItemGroupClass` and `ItemGroupSubClass` | define enumerations |
| `def:Standard/@Name` (`StandardName`), `@PublishingSet` (`StandardPublishingSet`) and `def:Class/@Name` / `ItemGroupDef/@def:Class` (`ItemGroupClass`) are *closed* enumerations - any other value is schema-invalid | `define-enumerations.xsd`; `test_closed_define_enumerations_match_the_vendored_xsd` (against `ct.py`) |
| `def:Standard/@Status` (`StandardStatus`: `Draft`, `Final`, `Provisional`) is closed and `use="required"`; `@Type` is `CT` \| `IG`; `def:Origin/@Type` (`OriginType`) includes `Other` and `Not Available`; `@Source` is `Investigator`, `Sponsor`, `Subject`, `Vendor` | `define-enumerations.xsd`, `define-ns.xsd`; `test_model_enforced_enumerations_match_the_vendored_xsd` |
| `ItemDef/@DataType` is ODM's `DataType` (22 values, Define-XML doesn't restrict it); the spec lists 12 of them (§4.3.1). `MethodDef/@Type` is ODM's `MethodType` (`Computation`, `Imputation`, `Transpose`, `Other`); the spec allows the first two (§5.3.14) | `ODM1-3-2-foundation.xsd`; same test |
| `def:ValueListDef/ItemRef` takes `def:WhereClauseRef*`; several mean a logical OR (spec §4.5.1, §5.3.9.2.1) | `define-extension.xsd` |
| `def:Origin`, ARM `ResultDisplay`, `Documentation` and `ProgrammingCode` take `def:DocumentRef*` (unbounded; `ResultDisplay`'s `minOccurs="0"`); `def:DocumentRef` takes `def:PDFPageRef*` | `define-ns.xsd`, `arm-ns.xsd` |
| `CodeList/Description`, `def:ValueListDef/Description` and `ItemDef/Alias` exist; CodeList attributes (`def:StandardOID`, `def:IsNonStandard`, `def:CommentOID`, `SASFormatName`) and `Alias` apply to an external codelist too; `ExternalCodeList` has `@ref` and `@href` | ODM foundation, `define-extension.xsd`; spec §5.3.13 |
| `def:Class` is optional on `ItemGroupDef` | `define-extension.xsd`; spec §5.3.11.2 (omitted for a non-standard ADaM dataset) |
| `ItemDef` takes any number of `def:Origin` (`maxOccurs="unbounded"`); `CodeListItem`/`EnumeratedItem` take `Description*` after `Alias*`; `MetaDataVersion` takes an optional `def:CommentOID`; `ODM/@def:Context` is required, `Submission` \| `Other` (`ODMContext`) | `define-extension.xsd`, `define-ns.xsd`, `define-enumerations.xsd`; `test_schema_gap_fields.py` |
| `arm:AnalysisDatasets` needs at least one `arm:AnalysisDataset` (`minOccurs="1"`) | `arm-ns.xsd` |
| `def:StandardOID` is optional on `ItemGroupDef` and `CodeList`; `def:leaf` is optional on `ItemGroupDef` | define extension |
| `def:WhereClauseDef` has no `Name` attribute - only `@OID` | define extension |
| `Alias` is `maxOccurs="unbounded"` with unrestricted `Context`; per-element `Context` uniqueness (`UC-CL-5`, `UC-CLI-1`) allows any number of *differently*-contexted aliases | ODM foundation |
| `CodedValue` is case-sensitive (`PA` ≠ `Pa`) | ODM |

## 3. Business rules (prose spec, not XSD)

The XSD accepts violations of these; `define lint` or the model enforces them. Lint
severity: error where the spec says must/shall/required, warning where it says should,
or where the rule applies only in a submission (`odm.context: Submission`, spec §4.9).
Lint rule names are in brackets; tests: `test_lint_spec_rules.py`.

| Rule | Source | Enforced by |
|---|---|---|
| A `def:WhereClauseDef` referencing variables in more than one dataset must carry `def:CommentOID` describing the join | spec §5.3.10 | build: error (`xml_emit._where_clause_def`; `test_whereclause_join.py`) |
| `arm:AnalysisDatasets` spanning more than one dataset must carry `def:CommentOID` explaining the join | ARM 1.0 (prose not checked) | model: error (`AnalysisResult`) |
| `Comparator="EQ"` takes exactly one `CheckValue`; several values need `IN` / `NOTIN` | ODM | model: error |
| Several `def:WhereClauseRef` on one value-list `ItemRef` are a logical OR; several RangeChecks in one clause are AND | spec §4.5.1, §5.3.9.2.1 | model (`where: {any: [...]}`) |
| `ItemRef/@MethodOID` is required when the origin is Derived | spec §5.3.9.2, §5.3.12.3 | lint error [derived-method] (the CDISC SDTM example breaks it: `EC.ECDOSE`, `ECDOSU`) |
| Length required for text/integer/float and present only for those; SignificantDigits required for float | spec §5.3.12 | lint error / warning [length], error [significant-digits] |
| A value-level Length is at most the parent variable's | spec §5.3.12 | lint error [valuelist-length] |
| Date/time variables cannot use a codelist | spec §4.4 | lint error [date-codelist] |
| Origin Type/Source by standard: SDTM and ADaM need Source except for Predecessor; Predecessor and SEND don't use it; ADaM Derived/Assigned are Sponsor; Not Available is invalid for SDTM and ADaM; SDTM Type×Source matrix | spec §4.3.2.1-3 | lint [origin-source], [origin-type] |
| A Predecessor origin's Description names the copied `DATASET.VARIABLE` | spec §4.3.2.2 | lint error [predecessor-source] |
| `def:Origin` with `@Type="Collected"` and `@Source` ∈ {`Investigator`, `Subject`} requires a `def:DocumentRef` with `def:PDFPageRef`, pointing at the aCRF | spec §5.3.7.1.1, §5.3.12.3 | lint warning [collected-origin-page-ref], [collected-origin-acrf] |
| Every SDTM/SEND/ADaM dataset has `def:StandardOID` (a Type IG standard) or `def:IsNonStandard` (not both); a codelist's `def:StandardOID` is Type CT | spec §5.3.11, §5.3.13 | lint [dataset-standard], [codelist-standard] |
| `def:Class` is required for SDTM/SEND/ADaM datasets and absent on a non-standard ADaM dataset | spec §5.3.11.2 | lint [dataset-class] |
| `Domain` required for SDTM/SEND (not RELREC/POOLDEF), not applicable to ADaM; `Purpose` Tabulation for SDTM/SEND, Analysis for ADaM; `IsReferenceData="Yes"` ⇒ `Repeating="No"` | spec §5.3.11 | lint [dataset-domain], [dataset-purpose], [reference-repeating] |
| `def:HasNoData` needs a comment for a dataset/variable that was planned | spec §5.3.9.2, §5.3.11 | lint warning [has-no-data-comment] |
| `def:IsNonStandard` has no meaning on ADaM variables | spec §5.3.9.2 | lint error [adam-variable-non-standard] |
| A Type CT standard has `PublishingSet`; other types don't | spec §5.3.6.1 | lint error [standard-publishing-set] |
| `def:DefineVersion` is `2.1.n` | spec §5.3.5 | lint error [define-version] |
| A text codelist's `SASFormatName` starts with `$` | spec §5.3.13 | lint error [sas-format-name] |
| Submission: `def:Standards` present; a key per dataset; a `def:leaf` unless HasNoData; an origin for every variable (variable or value level, not both); a SUPP-- dataset's Alias; CT codelists and their terms carry the C-code Alias; a codelist has `def:StandardOID` or `def:IsNonStandard` | spec §4.9, §5.3.6, §5.3.9.2, §5.3.11.1, §5.3.12.3, §5.3.13 | lint warnings [submission-*], [supp-alias], [ct-alias], [codelist-standard], [valuelist-origin] |
| `CodeListItem/@Rank` / `EnumeratedItem/@Rank` is an integer of numeric significance, and "does not imply a display order"; set on all terms of a codelist or none | spec §5.3.13.1-2 | model (all-or-none); lint warning [rank] (non-integer) |
| `FormalExpression/@Context` is required. Two expressions sharing one is *not* forbidden (the CDISC SDTM example's `MT.BMISN` does it) | spec §5.3.14.1 | model (required); lint warning [duplicate-expression-context] |
| A receiving system that cannot interpret a `FormalExpression` falls back to the `Description` `TranslatedText` - so a method needs a description | spec §5.3.14 ("Must contain the child Description") | model: error (`MethodDef`); lint flags a method with neither |
| `MethodDef/@Type` is Computation or Imputation | spec §5.3.14 | lint warning [method-type] |
| An `ItemDef/@DataType` outside the spec's list (§4.3.1) | spec §4.3.1 | lint warning [data-type] |
| The `<?xml-stylesheet type="text/xsl" href="..."?>` processing instruction precedes `<ODM>` | spec §5.3.2 | emitter |
| `TranslatedText` carries `xml:lang`; FDA submissions are English | spec §5.3.9.1.1 | importer refuses other languages (`--force-lang-en`) |
| `keys:` names variables of the dataset | DefineYAML (KeySequence is per ItemRef) | build: error; lint error [keys] |

## 4. Not verifiable here

- **Pinnacle 21 conformance** - no P21 CLI or service is available in this environment.
  Most validators assume the `Comparator` + `CheckValue` form of a where-clause
  `RangeCheck`, so the XSD-valid `FormalExpression` form (§2) isn't modelled.
- **Business rules beyond §3** - ARM 1.0 and ODM 1.3.2 prose, and the IGs (labels
  matching the standard, Core → Mandatory, variable order), are not checked.

Round-trip findings: [`../defineyaml/CLAUDE.md`](../defineyaml/CLAUDE.md) §8 and
[`XMLYAML.md`](../defineyaml/XMLYAML.md) "Element mapping".
