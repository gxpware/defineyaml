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
- [x] `defineyaml/examples/define` passes lint (was 72 errors): lengths, ADaM
  `data_source: Sponsor`, methods for every Derived origin (`methods/adlb/`, `dm/`,
  `adsl/popfl`, `adsl/eotstt`), dataset `standard:`, DM origins/keys/leaf, CT codelists
  `standard: CDISC/NCI`. ADLB.AVAL's origin moved to its value list (§5.3.12.3). Left:
  orphan warnings (UAT cases use those codelists) and DATEFL/TIMEFL `codelist-standard`
  (ADaM CT; the tree declares no ADaM CT standard). UAT 112/112 (V-02 now uses DM.ARMCD,
  as SUBJID cites the aCRF).
- [x] Codelist `extended:` → `is_non_standard:` (old key loads; `fmt`/editor saves
  rename it; both = error; `test_codelist_is_non_standard.py`). Fixed on the way: CT
  scaffolding marked every extensible CDISC codelist def:IsNonStandard="Yes".

## Done (2026-12-24): audit fixes

- [x] Import: names/OIDs can't leave the tree; objects wanting one file key are all kept;
  codelists may share a slug; non-ASCII names work; duplicate exact names are errors.
- [x] XSD-valid output: where clauses follow the last value list; a repeated ItemRef is an
  error; no illegal default `SASFieldName`/`SASDatasetName`; no empty item descriptions.
- [x] Kept now: PDFPageRef `Type`, value-level `KeySequence`, shared ItemDefs
  (`same_as` in value lists), dataset leaf IDs, ARM value-level variables, context-only
  ProgrammingCode. What can't be kept is reported (XMLYAML.md §1).
  `test_import_fidelity.py`.
- [x] `standard: CDISC/NCI ADaM`: a reference can add the publishing set and/or version
  (`test_standard_ref.py`). The example declares the ADaM CT for DATEFL/TIMEFL. Codelists
  scaffolded from a CT now get `standard:`.
- [x] Editor saves lost a row when two shared a name or context (two `CDISC/NCI`
  standards, two expressions in one context): `tree._merge`, `test_save_layout.py`.

## Done (2026-12-26): ODM, IGs, CDISC rules engine

- [x] ODM 1.3.2 prose read. Lint: repeated `rank:` (was wrongly allowed), coded values
  that don't fit or repeat as the codelist's type, codelist type ≠ variable type,
  AsOfDateTime after CreationDateTime.
- [x] SDTMIG 3.4 / ADaMIG 1.3 rules decidable from metadata (`lint_ig.py`, DEFINEXML.md
  §3.1). The example broke three: it now has TRT01P and TRTP, and `treatment_n`.
- [x] `defineyaml/tools/core_check.py`: runs the CDISC rules engine, or compares two
  define.xml through its reader.

## Done (2026-12-26): editor on a shared machine

- [x] A secret per run, a `Host` check, and a free port when 8765 is taken (`access.py`,
  `serve.py`, `test_access.py`). Before, a second user got the first user's editor.

## Done (2026-12-26): editor helpers

- [x] Badger / raccoon tips in the web editor and Check dialog, texts in
  `defineyaml_editor/helpers.py` (design log §1 "Helpers").

## Done (2026-12-27): Periodic by default, Preferences, Help, About

- [x] Both editors; texts in `defineyaml_editor/manual.py`, choices in `preferences.py`
  (design log §1 "Preferences, Help and About").

## Done (2026-12-26): git / svn built in

- [x] Both editors: commit per action with an automatic message, pull, push, conflicts,
  history and restore. Core design log §9, UI.md "Version control".
- [x] Web editor: a save is refused if the object changed since it was opened; ✎ renames a
  value of a value list everywhere (so does the desktop editor).

## Open

- [x] git over ssh and http with logins, svnserve, `svn+ssh`, signed commits, submodules,
  shallow clones, git-lfs content: tested against local servers (`test_vcs_remotes.py`).
- [x] Both editors: a deleted object is restored from the tree's history.
- [x] A new or imported tree is committed as "Add the define tree".
- [ ] git / svn, not tested: a real LFS server, svn over http; on Windows, ssh
  remotes and signed commits.
- [ ] Not checked: DEFINEXML.md §4 (Pinnacle 21, rules that need data).
- [ ] The downloads carry no XSDs, so they can't validate against the schema. The schema files
  state no redistribution terms. The ARM 1.0 PDF p.41 "grants open public use" under CDISC's
  copyright and points to its IP policy: read that before bundling them.

# Desktop editor (defineyaml-qt)

Every model field is editable through widgets (2026-12-26). Open:

- [x] Standards hints and CT completion, as in the web editor.
- [x] A "Used by" list, check badges in the sidebar, an object's own problems in its tab.
- [x] GUI downloads for Linux (x86_64, aarch64), Windows and macOS arm64 build and pass the
  offscreen smoke test on GitHub.
- [x] Qt replaced in a built folder (Linux): works with PySide6 and Shiboken of the same
  release, and the notices now say that.
- [ ] Never tried: publishing a release; replacing Qt in the Windows and macOS builds.
- [ ] Try on real Windows, macOS and Wayland desktops: tested offscreen on Linux only.
  Dragging datasets with a real mouse is untested.
