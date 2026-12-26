# DEFINEXML - the Define-XML v2.1 standard, as this project relies on it

The input standard, not this tool's design: vendored schema, CDISC examples, and every
Define-XML 2.1 / ODM 1.3.2 / ARM 1.0 fact the model and `define lint` rely on - each with
its source (XSD, test, or prose spec) so it can be re-checked. The schema, examples and
stylesheet here match the CDISC **Define-XML v2.1.11** package (2026-03-27) apart from
line endings. The specification PDFs are not vendored; they are in the ResearchVault
project `cdisc`. *Define-XML v2.1* (2019-05-15, paper `b936fa3bcae47e52`) was read for §3
(cited as "spec §N p.N"). ARM 1.0 (paper `e2e042cd5dea39aa`) has been checked
against the model and the XSD (cited as "ARM §N p.N"; that copy's sentence "define.xml
v2.1 allows zero or more, follow the same" on p.27 is a later addition, not CDISC text).
The ODM 1.3.2 prose (paper `3ab799814103dfb5`) was read for the parts Define-XML uses:
general rules, Study/MetaDataVersion, ItemGroupDef, ItemDef, RangeCheck, CodeList,
MethodDef and FormalExpression (cited as "ODM §N").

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
| `def:Standard/@Name` (`StandardName`), `@PublishingSet` (`StandardPublishingSet`) and `def:Class/@Name` (`ItemGroupClass`) are *closed* enumerations - any other value is schema-invalid. `def:Class` is an element; the 2.0 `ItemGroupDef/@def:Class` attribute is deprecated (spec App. D p.96) and commented out in the XSD | `define-enumerations.xsd`; `test_closed_define_enumerations_match_the_vendored_xsd` (against `ct.py`) |
| `def:Standard/@Status` (`StandardStatus`: `Draft`, `Final`, `Provisional`) is closed and `use="required"` in the XSD, though spec §5.3.6.1 p.67 calls it Optional, default `Final` (the model defaults it); `@Type` is `CT` \| `IG`; `def:Origin/@Type` (`OriginType`) includes `Other` and `Not Available`; `@Source` is `Investigator`, `Sponsor`, `Subject`, `Vendor` | `define-enumerations.xsd`, `define-ns.xsd`; `test_model_enforced_enumerations_match_the_vendored_xsd` |
| `ItemDef/@DataType` is ODM's `DataType` (22 values, Define-XML doesn't restrict it); the spec lists 12 of them (§4.3.1). `MethodDef/@Type` is ODM's `MethodType` (`Computation`, `Imputation`, `Transpose`, `Other`); the spec allows the first two (§5.3.14) | `ODM1-3-2-foundation.xsd`; same test |
| `def:ValueListDef/ItemRef` takes `def:WhereClauseRef*`; several mean a logical OR (spec §4.5.1, §5.3.9.2.1) | `define-extension.xsd` |
| `def:Origin`, ARM `ResultDisplay`, `Documentation` and `ProgrammingCode` take `def:DocumentRef*` (unbounded; `ResultDisplay`'s `minOccurs="0"`); `def:DocumentRef` takes `def:PDFPageRef*` | `define-ns.xsd`, `arm-ns.xsd` |
| `CodeList/Description`, `def:ValueListDef/Description` and `ItemDef/Alias` exist; CodeList attributes (`def:StandardOID`, `def:IsNonStandard`, `def:CommentOID`, `SASFormatName`) and `Alias` apply to an external codelist too; `ExternalCodeList` has `@ref` and `@href` | ODM foundation, `define-extension.xsd`; spec §5.3.13 |
| `def:Class` is optional on `ItemGroupDef` | `define-extension.xsd`; spec §5.3.11.2 (omitted for a non-standard ADaM dataset) |
| `ItemDef` takes any number of `def:Origin` (`maxOccurs="unbounded"`); `CodeListItem`/`EnumeratedItem` take `Description*` after `Alias*`; `MetaDataVersion` takes an optional `def:CommentOID`; `ODM/@def:Context` is required, `Submission` \| `Other` (`ODMContext`) | `define-extension.xsd`, `define-ns.xsd`, `define-enumerations.xsd`; `test_schema_gap_fields.py` |
| `arm:AnalysisDatasets` needs at least one `arm:AnalysisDataset` (`minOccurs="1"`) | `arm-ns.xsd` |
| `def:StandardOID` is optional on `ItemGroupDef` and `CodeList`; `def:leaf` is optional on `ItemGroupDef` | define extension |
| `def:PDFPageRef/@Type` is required, `PageRefs` / `FirstPage` / `LastPage` / `Title` all optional; `def:CommentDef`, `MethodDef` and ARM's result elements require `Description`, `ItemDef` and `ItemGroupDef` don't; an `ItemGroupDef` or `def:ValueListDef` lists an `ItemOID` once (`UC-IGD-1`, `UC-VLD-1`) | `define-ns.xsd`, `ODM1-3-2-foundation.xsd`, `arm-ns.xsd` |
| `Length` is a positive integer and `SignificantDigits` non-negative; `SASFieldName` / `SASDatasetName` are `sasName` (1-8 characters, `[A-Za-z_][A-Za-z0-9_]*`); `def:leaf/@ID` is `xs:ID` (an NCName); a CodeList needs at least one item (or `ExternalCodeList`), a `def:ValueListDef` at least one `ItemRef` | ODM foundation, define extension |
| `def:WhereClauseDef` has no `Name` attribute - only `@OID` | define extension |
| `Alias` is `maxOccurs="unbounded"` with unrestricted `Context`; per-element `Context` uniqueness (`UC-CL-5`, `UC-CLI-1`) allows any number of *differently*-contexted aliases | ODM foundation |
| `CodedValue` is case-sensitive (`PA` ≠ `Pa`) | ODM |

## 3. Business rules (prose spec, not XSD)

The XSD accepts violations of these (the XSD-value row excepted); `define lint` or the
model enforces them. Lint severity: error where the spec says must/shall/required, warning
where it says should, or where the rule applies only in a submission
(`odm.context: Submission`, spec §4.9). Lint rule names are in brackets; tests:
`test_lint_spec_rules.py`, `test_lint.py`.

| Rule | Source | Enforced by |
|---|---|---|
| A `def:WhereClauseDef` testing variables of more than one dataset must carry `def:CommentOID` describing the join | spec §5.3.10 p.74 | build: error, unless one dataset holds every variable - split datasets share ItemDefs (`xml_emit._where_clause_def`; `test_whereclause_join.py`) |
| A where clause testing only another (subject-level) dataset's variable should have that join documented in a comment | spec §4.5.1 p.46 | lint warning [where-join] |
| A value-level where clause may test only its own dataset and *subject-level* ones | spec §4.5.1 p.46 | lint warning [where-subject-level], when the other dataset's `keys:` go beyond the subject. No keys: not checked |
| `arm:AnalysisDatasets` spanning more than one dataset must carry `def:CommentOID` explaining the join | ARM §5.3.6 p.26 | model: error (`AnalysisResult`) |
| An analysis result has at least one analysis variable in one of its datasets | ARM §5.3.7.2 p.27 | lint error [analysis-variable] |
| `ParameterOID` is the OID of the dataset's PARAMCD, and the selection criteria must pick its value(s) | ARM §4.3.1 p.12, §5.3.5 p.25 | lint error [analysis-parameter] |
| `ParameterOID` is required when the result is based on specific parameters | ARM §5.3.5 p.25 | lint warning [analysis-parameter], when a where clause selects PARAMCD |
| `Comparator="EQ"` takes exactly one `CheckValue`; several values need `IN` / `NOTIN` | ODM §3.1.1.3.6.4 | model: error |
| Several `def:WhereClauseRef` on one value-list `ItemRef` are a logical OR; several RangeChecks in one clause are AND | spec §4.5.1 p.46, §5.3.9.2.1 p.74 | model (`where: {any: [...]}`) |
| Every value-list `ItemRef` has a `def:WhereClauseRef`; a where clause has at least one RangeCheck, a RangeCheck a `CheckValue` | spec §5.3.9.2.1-§5.3.10.2 pp.74-75 | lint error [valuelist-where], [where-clause-empty] |
| `ItemRef/@KeySequence` also applies to value-level `ItemRef`s | spec pp.33, 45 | model (`item.key_sequence`) |
| `ItemRef/@MethodOID` is required when the origin is Derived - also on an ItemRef that reuses another's ItemDef (`same_as:`) | spec §5.3.9.2 p.72, §5.3.12.3 p.83 | lint error [derived-method] (the CDISC SDTM example breaks it: `EC.ECDOSE`, `ECDOSU`) |
| Length required for text/integer/float and present only for those; SignificantDigits required for float | spec §5.3.12 p.81 | lint error / warning [length], error [significant-digits] |
| A value-level Length is at most the parent variable's | spec §4.5 p.45, §5.3.12 p.81 | lint error [valuelist-length] |
| Date/time variables cannot use a codelist | spec §4.4 p.38 | lint error [date-codelist] |
| SDTM and ADaM origins need Source except Predecessor (ADaM legacy datasets, i.e. `def:IsNonStandard`: only if known); Predecessor and SEND don't use it; ADaM Derived/Assigned are Sponsor; Not Available is invalid for SDTM and ADaM; SDTM Type×Source matrix | spec §4.3.2.1-3 pp.31-32 | lint [origin-source] (warning for legacy), [origin-type] |
| ADaM generally does not use Collected or Protocol origins (and only Sponsor as Source) | spec §4.3.2.2 pp.31-32 | lint warning [origin-type], [origin-source] |
| A Predecessor origin's Description names the copied `DATASET.VARIABLE` (from SUPP--: `SUPPxx.QVAL where QNAM="..."`) | spec §4.3.2.2 p.31, §4.3.3.4 p.35 | lint error [predecessor-source] (missing), warning [predecessor-format] |
| `def:Origin` with `@Type="Collected"` and `@Source` ∈ {`Investigator`, `Subject`} requires a `def:DocumentRef` with `def:PDFPageRef`, pointing at the aCRF (in any context) | spec §5.3.7.1.1 p.68, §5.3.12.3 p.83 | lint warning [collected-origin-page-ref], [collected-origin-acrf] |
| If every value of a value list has an origin, the parent variable should have none (in any context) | spec §5.3.12.3 p.83 | lint warning [valuelist-origin] |
| Every SDTM/SEND/ADaM dataset has `def:StandardOID` (a Type IG standard) or `def:IsNonStandard="Yes"`, not both | spec §5.3.11 p.78 | lint [dataset-standard] (only when the tree declares some standard) |
| Every codelist except an external one has `def:StandardOID` (a Type CT standard) or `def:IsNonStandard`, in any context | spec §5.3.13 p.84 | lint error [codelist-standard]; warning if both |
| `def:Class` is required for SDTM/SEND/ADaM datasets and absent on a non-standard ADaM dataset (a dataset under another IG, e.g. BIMO, is none of these) | spec §4.1 p.17, §5.3.11.2 p.79 | lint [dataset-class] |
| `Domain` required for SDTM/SEND (not RELREC/POOLDEF), not applicable to ADaM; `Purpose` Tabulation for SDTM/SEND, Analysis for ADaM; `IsReferenceData="Yes"` ⇒ `Repeating="No"` | spec §5.3.11 pp.76-77 | lint [dataset-domain], [dataset-purpose], [reference-repeating] |
| A supplemental qualifiers or split dataset's `Domain` is the parent's | spec §5.3.11 p.76 | lint error [supp-domain] (SUPP-- only) |
| An SDTM supplemental qualifiers dataset has a value list describing QVAL | spec §5.3.9 p.69 | lint error [supp-valuelist] |
| SDTM split and supplemental qualifiers datasets need an Alias giving the domain description (`Context="DomainDescription"`); in a submission so does every SUPP dataset. p.79 also notes that DomainDescription "is not used" in submissions, hence only a warning | spec §5.3.11.1 pp.78-79, §4.9 p.58 | lint warning [supp-alias] |
| A dataset with `def:HasNoData` has a `def:CommentOID` | spec §5.3.11 p.77 | lint error [has-no-data-comment] (the CDISC SDTM example breaks it: `SUPPVS`) |
| A variable or value with `def:HasNoData` that was planned for the study has a comment | spec §5.3.9.2 p.73 | lint warning [has-no-data-comment] |
| `def:IsNonStandard` is not used on ADaM variables or values (shall not), nor on SUPPQUAL value-level items | spec §5.3.9.2 p.73 | lint error [adam-variable-non-standard], warning [supp-value-non-standard] |
| `Role` is not applicable to ADaM | spec §5.3.9.2 p.73 | lint warning [adam-role] |
| Datasets and variables have a label (value level: SUPPQUAL and non-standard items), datasets a `def:Structure` | spec §5.3.9.1 p.70, §5.3.11 p.77 | lint warning [label], [structure] |
| `SASDatasetName` is upper case | spec §5.3.11 pp.76-77 | lint warning [sas-dataset-name] |
| Explicit SAS names are legal `sasName`s; Class, standard Name and PublishingSet are listed values; `def:leaf/@ID` is an NCName; codelists and value lists are not empty | XSD (§2) | lint error [sas-name], [class-name], [standard-name], [standard-publishing-set], [leaf-oid], [empty-codelist], [empty-valuelist], [length], [significant-digits] |
| A Type CT standard has `PublishingSet`; other types don't | spec §5.3.6.1 pp.66-67 | lint error [standard-publishing-set] |
| `def:DefineVersion` is `2.1.n` | spec §5.3.5 p.65 | lint error [define-version] |
| A text codelist's `SASFormatName` starts with `$` | spec §5.3.13 p.84 | lint error [sas-format-name] |
| `StudyDescription` is required | spec §5.3.4.3 p.64 | lint warning [study-description] |
| Submission only: `def:Standards` present; a key per dataset; a `def:leaf` unless HasNoData; an origin for every variable (at variable or value level); CDISC CT codelists and their terms carry the C-code Alias | spec §4.9 pp.57-58, §5.3.6 p.66, §5.3.9.2 p.72, §5.3.12.3 p.82 | lint warnings [submission-standards], [submission-keys], [submission-leaf], [submission-origin], [ct-alias] |
| `CodeListItem/@Rank` / `EnumeratedItem/@Rank` is an integer of numeric significance, and "does not imply a display order"; set on all terms of a codelist or none; no two terms share one | spec §5.3.13.1-2 pp.85-86; ODM §3.1.1.3.7.1, .3 | model (all-or-none); import keeps document order without `OrderNumber`; lint error [rank] (repeated), warning [rank] (non-integer) |
| A `CodedValue` is a valid value of the CodeList's DataType, and no two are equal as that type (`1` and `1.0` in a float list) | ODM §3.1.1.3.7.1, .3 | lint error [coded-value]; identical text: model |
| A CodeList has the DataType of the ItemDefs that use it | ODM §3.1.1.3.6.5 | lint error [codelist-type] |
| `AsOfDateTime` is not later than `CreationDateTime` | ODM §3.1 | lint error [as-of-datetime] |
| `FormalExpression/@Context` is required. Several expressions "can be provided if each has a different Context" (the CDISC SDTM example's `MT.BMISN` breaks this) | spec §5.3.14.1 pp.88-89; ODM §3.1.1.3.9 | model (required); lint warning [duplicate-expression-context] |
| `MethodDef` "Must contain the child Description" | spec §5.3.14 p.88 | lint error [undocumented-method]; model requires it beside expressions |
| `def:CommentDef` must contain a Description | spec §5.3.15 p.89 | lint error [comment-description] (no text and no document) |
| `MethodDef/@Type` is Computation or Imputation | spec §5.3.14 p.88 | lint warning [method-type] |
| An `ItemDef/@DataType` outside the spec's list | spec §4.3.1 pp.29-30 | lint warning [data-type] |
| The `<?xml-stylesheet type="text/xsl" href="..."?>` processing instruction precedes `<ODM>` | spec §5.3.2 p.61 | emitter |
| `TranslatedText/@xml:lang` is optional when there is only one `TranslatedText` (default "en") and unique within the parent: one per language | spec §5.3.9.1.1 p.71 | model (`translations:`, one tag once); build: error (a tag equal to `odm.language`); importer |
| FDA submissions are English | spec §5.3.9.1.1 p.71 | lint warning [submission-language] |
| Every reference matches an OID (or leaf ID) defined in the document - also a literal `{oid: ...}` one | spec §3.5 | lint error [unresolved-oid-ref] (when the tree builds) |
| `keys:` names variables of the dataset | DefineYAML (KeySequence is per ItemRef) | build: error; lint error [keys] |

### 3.1 Implementation guides

Only what metadata alone can decide (`defineyaml/lint_ig.py`, `test_lint_ig.py`).
Sources: ADaMIG v1.3 (paper `9b4e433592933ffb`), the ADaM Conformance Rules v4.0
(guide: paper `377def2e8a3b0fb3`; the rules are its spreadsheet, cited by check number)
and SDTMIG v3.4 (paper `ea4ddbba4a3e10a5`).

| Rule | Source | Enforced by |
|---|---|---|
| A variable name has 1-8 letters, digits or underscores and starts with a letter | ADaMIG §3.1.1 (checks 13-15); for SDTM/SEND only the SAS v5 transport limit | lint error [variable-name] |
| A variable label (and a supplemental qualifier's) has at most 40 characters | ADaMIG §3.1.1 (16); SDTMIG §4.2.1, §4.5.3.1 | lint error [label-length] |
| A character variable has at most 200 characters | ADaMIG §3.1.1 (17); SDTMIG §4.2.1, §4.5.3.2 | lint error [text-length] |
| `--TESTCD`, `QNAM` and `PARAMCD` values can serve as variable names; `--TEST` values have at most 40 characters (not `IETEST`, `TITEST`) | SDTMIG §4.2.1, §4.5.3.1; ADaM checks 143-145 | lint error [test-code] (from the codelist) |
| ADSL, BDS and OCCDS datasets have `STUDYID` and `USUBJID`; BDS also `PARAM`, `PARAMCD` and `AVAL` or `AVALC`; time-to-event `AVAL` and `CNSR` | checks 88, 89, 194, 195, 198, 373, 374 | lint error [adam-required] |
| Some variables need another in the same dataset (`TRT01PN` needs `TRT01P`, `CRIT1` needs `CRIT1FL`) | checks 64-167, 201, 335-349, 499, 522-569 | lint error [adam-companion] |
| A variable that is also in ADSL has the same label and type | ADaMIG §3.3 (checks 85, 590) | lint error [adsl-mismatch] |
| A `*DT`, `*TM` or `*DTM` variable is numeric and its label mentions Date / Time | ADaMIG §3.1.2, §3.1.6 (checks 58-60, 503-505) | lint warning [adam-date-type], [adam-date-label] |

Left out on purpose, because standard metadata breaks them (checked against the CDISC
Library copy bundled with the rules engine and both examples):

- Checks 506-520, the longer label phrases ("Start Date" for `*SDT`): the IG's own
  `TRTSDT` is "Date of First Exposure to Treatment".
- Core = Req → `Mandatory="Yes"`: the CDISC ADaM example has `No` on all 19 such variables.
- Labels equal to the standard's: the CDISC SDTM example changes four.

## 4. What is not checked, and the CDISC rules engine

[CDISC CORE](https://github.com/cdisc-org/cdisc-rules-engine) checks a study's *data*;
`defineyaml/tools/core_check.py` runs it (usage in [SETUP.md](../SETUP.md)). It
complements `define lint` and doesn't replace it. Seen with v0.14.1:

- **It hardly checks define.xml.** Its 433 SDTMIG 3.4 rules gave the same report for the
  CDISC example and for a copy whose VS dataset had a wrong `Domain`. A clean report says
  nothing about define.xml.
- **It has no ADaMIG rules** (1.0-1.3): nothing runs for ADaM.
- **Its Define-XML reader is an independent check of our output**: it finds the same
  datasets, keys, variables and value-level metadata in both CDISC examples before and
  after import → build (`OrderNumber` aside: build numbers items 1..n). The reader stops
  on a `DefineVersion` later than `2.1.0`, including CDISC's own `2.1.11`; the script
  works on a copy.

Not checked by anything here:

- **Pinnacle 21 conformance** - no P21 CLI or service is available in this environment.
  Most validators assume the `Comparator` + `CheckValue` form of a where-clause
  `RangeCheck`, so the XSD-valid `FormalExpression` form (§2) isn't modelled.
- **ADaM rules that need data, SDTM, or a subclass's own variables** (adverse events,
  NCA); variable order.

Round-trip findings: [`../defineyaml/CLAUDE.md`](../defineyaml/CLAUDE.md) §8 and
[`XMLYAML.md`](../defineyaml/XMLYAML.md) "Element mapping".
