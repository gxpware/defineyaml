# TODO - make the model agree with Define-XML 2.1

Source: Define-XML v2.1 specification PDF + 2.1.11 schema package (§ = spec section).
What was found and why each fix took its shape:
[core design log](defineyaml/CLAUDE.md) §8.1. Rules and their enforcement:
[DEFINEXML.md](define-xml/DEFINEXML.md) §3.

## Done (2026-11-29)

- [x] P1 - every valid-XML loss or rejection the review found is modelled, imported,
  emitted and editable in the UI. `test_spec_conformance.py` injects each into a CDISC
  example (16 cases; 18 of 19 tests fail on the old code). `SoftHard` is the one
  deliberate drop, now reported.
- [x] Both CDISC examples import with no "not implemented" line and build without the
  `MT.BMISN` hand patch (removed from 7 test files).
- [x] P2 - enums: `ct.py` is the single source for StandardType/Status, OriginType/Source,
  ODM DataType/MethodType (`test_model_enforced_enumerations_match_the_vendored_xsd`); the
  editor reads them from `/api/schema/enums`.
- [x] P3 - lint rules for the spec's business rules (`lint._check_spec_rules`; 37 tests in
  `test_lint_spec_rules.py`), calibrated on both CDISC examples.
- [x] Build bug: an unknown `keys:` name is a build error (was dropped silently). It hid
  two bogus keys in `defineyaml/examples/define/datasets/ADAE.yaml` (removed).
- [x] UI: launcher **Import define.xml**; define.xml ↗ has a filename and its stylesheet
  PI resolves; ✎ renames documents/standards entries everywhere. Found on the way: import
  dropped `sdtm.xml`'s stylesheet PI (a comment sits before `<ODM>`).
- [x] Docs: XMLYAML.md, DEFINEXML.md (three wrong statements fixed), CLI.md, UI.md, core
  design log §7.5, §8.1.

## Open

- [ ] **`defineyaml/examples/define` fails the new lint rules** (72 errors: missing
  lengths, ADaM Sources, methods on Derived origins, `standard:` on datasets; plus
  submission warnings). It's the UAT's starting tree too, so fix it together with a UAT
  run.
- [ ] Rename codelist `extended:` (def:IsNonStandard) to `is_non_standard:` to match
  datasets/variables and stop confusing it with term `extended:`. Needs a migration
  (accept both, `fmt` rewrites).
- [ ] Lint: a where clause's other-dataset variable must belong to a subject-level dataset
  (§4.5.1). Needs a reliable "subject-level" test.
- [ ] Rename doesn't cover value-list entry names (`DS.VAR.ENTRY` refs).
- [ ] Not checked: ARM 1.0 and ODM 1.3.2 prose specs; IG-level rules (labels matching the
  standard, Core → Mandatory, variable order); Pinnacle 21.
