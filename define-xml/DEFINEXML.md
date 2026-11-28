# DEFINEXML - the Define-XML v2.1 standard, as this project relies on it

This part of the repo is the **input standard**, not this tool's design: the vendored
schema and CDISC example submissions, and every fact about Define-XML v2.1 / ODM 1.3.2 /
ARM 1.0 that the YAML model ([`../defineyaml/XMLYAML.md`](../defineyaml/XMLYAML.md)) and
`define lint` ([`../defineyaml/CLI.md`](../defineyaml/CLI.md)) are built on. Each fact
names where it was established - an XSD file here, a test that checks it, or the CDISC
prose spec - so it can be re-checked rather than trusted.

The CDISC prose specs (*Define-XML v2.1*, *Analysis Results Metadata v1.0*) are **not
vendored**; consult them for business rules the XSD alone cannot express (§3).

---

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
`define2-1-0.xsd` alone does not pull in ARM. Schema validation runs only in the test
suite; no XSD ships in the `define` binary.

---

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
| `def:Standard/@Name` (`StandardName`), `@PublishingSet` (`StandardPublishingSet`) and `def:Class/@Name` / `ItemGroupDef/@def:Class` (`ItemGroupClass`) are *closed* enumerations - any other value is schema-invalid. `def:Standard/@Status` (`StandardStatus`) is a union with free text | `define-enumerations.xsd`; `test_closed_define_enumerations_match_the_vendored_xsd` (against `ct.py`) |
| `ItemDef` takes any number of `def:Origin` (`maxOccurs="unbounded"`); `CodeListItem`/`EnumeratedItem` take `Description*` after `Alias*`; `MetaDataVersion` takes an optional `def:CommentOID`; `ODM/@def:Context` is required, `Submission` \| `Other` (`ODMContext`) | `define-extension.xsd`, `define-ns.xsd`, `define-enumerations.xsd`; `test_schema_gap_fields.py` |
| `arm:AnalysisDatasets` needs at least one `arm:AnalysisDataset` (`minOccurs="1"`) | `arm-ns.xsd` |
| `def:StandardOID` is optional on `ItemGroupDef` and `CodeList`; `def:leaf` is optional on `ItemGroupDef` | define extension |
| `def:WhereClauseDef` has no `Name` attribute - only `@OID` | define extension |
| `Alias` is `maxOccurs="unbounded"` with unrestricted `Context`; per-element `Context` uniqueness (`UC-CL-5`, `UC-CLI-1`) allows any number of *differently*-contexted aliases | ODM foundation |
| `CodedValue` is case-sensitive (`PA` ≠ `Pa`) | ODM |

---

## 3. Business rules (prose spec, not XSD)

The XSD accepts violations of these; `define lint` or the model enforces them.

| Rule | Source | Enforced by |
|---|---|---|
| A `def:WhereClauseDef` referencing variables in more than one dataset must carry `def:CommentOID` describing the join | Define-XML errata | build: error (`xml_emit._where_clause_def`; `test_whereclause_join.py`) |
| `arm:AnalysisDatasets` spanning more than one dataset must carry `def:CommentOID` explaining the join | ARM 1.0 | model: error (`AnalysisResult`) |
| `Comparator="EQ"` takes exactly one `CheckValue`; several values need `IN` / `NOTIN` | ODM | model: error |
| `def:Origin` with `@Type="Collected"` and `@Source` ∈ {`Investigator`, `Subject`} requires a `def:PDFPageRef` (annotated CRF page) | Define-XML 2.1 | lint `collected-origin-page-ref`: warning |
| `COLLECTED` origin only in a SEND context | Define-XML 2.1 | not yet enforced (needs the dataset's `standard:`) |
| `CodeListItem/@Rank` / `EnumeratedItem/@Rank` is numeric significance, and "does not imply a display order"; set on all terms of a codelist or none | Define-XML 2.1 | model |
| `FormalExpression/@Context` is required and distinct within one `MethodDef` | ODM | model: error |
| A receiving system that cannot interpret a `FormalExpression` falls back to the `Description` `TranslatedText` - so a method needs a description | ODM semantics | model: error (`MethodDef`); lint flags a method with neither |
| `def:Origin/@Source` is a fixed vocabulary: `Investigator`, `Sponsor`, `Subject`, `Vendor` | Define-XML 2.1 | model |
| The `<?xml-stylesheet type="text/xsl" href="..."?>` processing instruction precedes `<ODM>` | Define-XML 2.1 §5.3.2 | emitter |
| `TranslatedText` carries `xml:lang`; regulatory submissions use `en` | ODM | importer refuses other languages (`--force-lang en`) |
| Where clauses have no OR; disjunction is several `ItemRef`s to one `ItemDef` | Define-XML 2.1 | model (no representation) |

---

## 4. Not verifiable here

- **Pinnacle 21 conformance** - no P21 CLI or service is available in this environment.
  Most validators assume the `Comparator` + `CheckValue` form of a where-clause
  `RangeCheck`, so the XSD-valid `FormalExpression` form (§2) stays opt-in only.
- **Business rules beyond §3** - the prose specs are not vendored.

What the round-trip suite has found in the two example submissions (attributes it
surfaced, and how each is modeled) is recorded in
[`../defineyaml/CLAUDE.md`](../defineyaml/CLAUDE.md) §8 and
[`../defineyaml/XMLYAML.md`](../defineyaml/XMLYAML.md) §10.
