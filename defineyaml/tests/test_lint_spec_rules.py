"""`define lint`'s Define-XML 2.1 business rules (lint._check_spec_rules): a tree that
follows the spec has no findings, and each case breaks exactly one rule."""

from __future__ import annotations

from pathlib import Path

import pytest

from defineyaml.lint import run_lint

STUDY = """\
odm:
  file_oid: "F"
study:
  oid: "S"
  name: "S"
  description: "A study"
  protocol_name: "P"
metadata_version:
  oid: "MDV"
  name: "MDV"
"""
STANDARDS = """\
standards:
- name: "ADaMIG"
  type: IG
  version: "1.3"
- name: "SDTMIG"
  type: IG
  version: "3.4"
- name: "CDISC/NCI"
  type: CT
  publishing_set: ADaM
  version: "2026-03-27"
"""
DOCUMENTS = """\
documents:
- name: "acrf"
  href: acrf.pdf
  title: aCRF
annotated_crf:
- acrf
"""
ADSL = """\
name: "ADSL"
label: Subject-Level Analysis Dataset
class: SUBJECT LEVEL ANALYSIS DATASET
structure: One record per subject
standard: ADaMIG
leaf: {href: adsl.xpt}
keys: [STUDYID]
variables:
- name: "STUDYID"
  label: Study Identifier
  type: text
  length: 12
  origin: {type: Predecessor, source: DM.STUDYID}
- name: "USUBJID"
  label: Unique Subject Identifier
  type: text
  length: 20
  origin: {type: Predecessor, source: DM.USUBJID}
- name: "AGE"
  label: Age
  type: float
  length: 8
  significant_digits: 1
  method: age
  origin: {type: Derived, data_source: Sponsor}
- name: "SEX"
  label: Sex
  type: text
  length: 1
  codelist: sex
  origin: {type: Predecessor, source: DM.SEX}
"""
DM = """\
name: "DM"
label: Demographics
class: SPECIAL PURPOSE
structure: One record per subject
purpose: Tabulation
domain: DM
standard: SDTMIG
leaf: {href: dm.xpt}
keys: [USUBJID]
variables:
- name: "USUBJID"
  label: Unique Subject Identifier
  type: text
  length: 20
  origin: {type: Collected, data_source: Investigator, document: acrf, pages: [1]}
"""
SEX = """\
name: "SEX"
type: text
nci_code: "C66731"
standard: CDISC/NCI
terms:
- code: "F"
  decode: Female
  nci_code: "C16576"
"""
AGE = """\
name: "Age"
type: Computation
description: Age at informed consent.
"""


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for rel, text in {
        "study.yaml": STUDY,
        "standards.yaml": STANDARDS,
        "documents.yaml": DOCUMENTS,
        "datasets/adsl.yaml": ADSL,
        "datasets/dm.yaml": DM,
        "codelists/sex.yaml": SEX,
        "methods/age.yaml": AGE,
    }.items():
        _write(tmp_path, rel, text)
    return tmp_path


def _spec_findings(root: Path):
    return [f for f in run_lint(root) if f.severity != "info"]


def test_spec_clean_tree_has_no_findings(tree):
    assert _spec_findings(tree) == []


def _replace(rel: str, old: str, new: str):
    def edit(root: Path) -> None:
        path = root / rel
        text = path.read_text()
        assert old in text, (rel, old)
        path.write_text(text.replace(old, new, 1))

    return edit


ADSL_Y = "datasets/adsl.yaml"
DM_Y = "datasets/dm.yaml"
CASES = [
    # (id, edit, rule, severity)
    (
        "derived-method",
        _replace(ADSL_Y, "  method: age\n", ""),
        "derived-method",
        "error",
    ),
    ("text-length", _replace(ADSL_Y, "  length: 12\n", ""), "length", "error"),
    (
        "float-digits",
        _replace(ADSL_Y, "  significant_digits: 1\n", ""),
        "significant-digits",
        "error",
    ),
    (
        "date-length",
        _replace(ADSL_Y, "type: text\n  length: 12", "type: date\n  length: 12"),
        "length",
        "warning",
    ),
    (
        "non-define-type",
        _replace(ADSL_Y, "type: text\n  length: 12", "type: boolean"),
        "data-type",
        "warning",
    ),
    (
        "date-codelist",
        _replace(ADSL_Y, "type: text\n  length: 1\n", "type: date\n"),
        "date-codelist",
        "error",
    ),
    (
        "adam-source",
        _replace(ADSL_Y, "data_source: Sponsor", "data_source: Investigator"),
        "origin-source",
        "error",
    ),
    (
        "adam-no-source",
        _replace(ADSL_Y, ", data_source: Sponsor", ""),
        "origin-source",
        "error",
    ),
    (
        "adam-not-available",
        _replace(
            ADSL_Y,
            "{type: Derived, data_source: Sponsor}",
            "{type: Not Available, data_source: Sponsor}",
        ),
        "origin-type",
        "error",
    ),
    (
        "predecessor-source",
        _replace(
            ADSL_Y, "{type: Predecessor, source: DM.STUDYID}", "{type: Predecessor}"
        ),
        "predecessor-source",
        "error",
    ),
    (
        "sdtm-matrix",
        _replace(DM_Y, "data_source: Investigator", "data_source: Sponsor"),
        "origin-source",
        "error",
    ),
    (
        "collected-no-pages",
        _replace(DM_Y, ", pages: [1]", ""),
        "collected-origin-page-ref",
        "warning",
    ),
    (
        "collected-not-acrf",
        _replace(
            "documents.yaml", "annotated_crf:\n- acrf\n", "annotated_crf:\n- sap\n"
        ),
        "collected-origin-acrf",
        "warning",
    ),
    (
        "dataset-standard",
        _replace(ADSL_Y, "standard: ADaMIG\n", ""),
        "dataset-standard",
        "error",
    ),
    (
        "dataset-standard-ct",
        _replace(ADSL_Y, "standard: ADaMIG\n", "standard: CDISC/NCI\n"),
        "dataset-standard",
        "error",
    ),
    (
        "dataset-class",
        _replace(ADSL_Y, "class: SUBJECT LEVEL ANALYSIS DATASET\n", ""),
        "dataset-class",
        "error",
    ),
    (
        "adam-domain",
        _replace(ADSL_Y, "structure:", "domain: XX\nstructure:"),
        "dataset-domain",
        "warning",
    ),
    ("sdtm-domain", _replace(DM_Y, "domain: DM\n", ""), "dataset-domain", "error"),
    (
        "purpose",
        _replace(DM_Y, "purpose: Tabulation\n", "purpose: Analysis\n"),
        "dataset-purpose",
        "error",
    ),
    (
        "reference-repeating",
        _replace(
            ADSL_Y, "structure:", "repeating: true\nis_reference_data: true\nstructure:"
        ),
        "reference-repeating",
        "error",
    ),
    (
        "has-no-data-comment",
        _replace(ADSL_Y, "structure:", "has_no_data: true\nstructure:"),
        "has-no-data-comment",
        "error",
    ),
    (
        "unknown-key",
        _replace(ADSL_Y, "keys: [STUDYID]", "keys: [STUDYID, NOPE]"),
        "keys",
        "error",
    ),
    (
        "submission-keys",
        _replace(ADSL_Y, "keys: [STUDYID]\n", ""),
        "submission-keys",
        "warning",
    ),
    (
        "submission-leaf",
        _replace(ADSL_Y, "leaf: {href: adsl.xpt}\n", ""),
        "submission-leaf",
        "warning",
    ),
    (
        "submission-origin",
        _replace(ADSL_Y, "  origin: {type: Predecessor, source: DM.SEX}\n", ""),
        "submission-origin",
        "warning",
    ),
    (
        "adam-variable-non-standard",
        _replace(ADSL_Y, "  length: 12\n", "  length: 12\n  is_non_standard: true\n"),
        "adam-variable-non-standard",
        "error",
    ),
    (
        "ct-publishing-set",
        _replace("standards.yaml", "  publishing_set: ADaM\n", ""),
        "standard-publishing-set",
        "error",
    ),
    (
        "ig-publishing-set",
        _replace(
            "standards.yaml",
            '  type: IG\n  version: "1.3"',
            '  type: IG\n  publishing_set: ADaM\n  version: "1.3"',
        ),
        "standard-publishing-set",
        "error",
    ),
    (
        "ct-alias",
        _replace("codelists/sex.yaml", '  nci_code: "C16576"\n', ""),
        "ct-alias",
        "warning",
    ),
    (
        "codelist-standard",
        _replace("codelists/sex.yaml", "standard: CDISC/NCI\n", ""),
        "codelist-standard",
        "error",
    ),
    (
        "sas-format",
        _replace(
            "codelists/sex.yaml", "type: text\n", "type: text\nsas_format_name: SEX.\n"
        ),
        "sas-format-name",
        "error",
    ),
    (
        "method-type",
        _replace("methods/age.yaml", "type: Computation", "type: Other"),
        "method-type",
        "warning",
    ),
    (
        "define-version",
        _replace(
            "study.yaml",
            '  name: "MDV"\n',
            '  name: "MDV"\n  define_version: "2.0.0"\n',
        ),
        "define-version",
        "error",
    ),
    (
        "study-description",
        _replace("study.yaml", '  description: "A study"\n', ""),
        "study-description",
        "warning",
    ),
]


@pytest.mark.parametrize(
    "edit,rule,severity", [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_spec_rule(tree, edit, rule, severity):
    edit(tree)
    hits = [f for f in _spec_findings(tree) if f.rule == rule]
    assert hits, f"no {rule} finding; got {[str(f) for f in _spec_findings(tree)]}"
    assert {f.severity for f in hits} == {severity}


def test_duplicate_expression_context_is_a_warning_not_a_model_error(tree):
    _write(
        tree,
        "methods/age.yaml",
        AGE + "expressions:\n- {context: SAS, code: a}\n- {context: SAS, code: b}\n",
    )
    rules = {f.rule: f.severity for f in _spec_findings(tree)}
    assert rules == {"duplicate-expression-context": "warning"}


def test_other_context_skips_submission_rules(tree):
    _replace("study.yaml", '  file_oid: "F"\n', '  file_oid: "F"\n  context: Other\n')(
        tree
    )
    _replace(ADSL_Y, "leaf: {href: adsl.xpt}\n", "")(tree)
    assert _spec_findings(tree) == []


SUPPDM = """\
name: "SUPPDM"
label: Supplemental Qualifiers for DM
class: RELATIONSHIP
structure: One record per qualifier
purpose: Tabulation
domain: DM
standard: SDTMIG
leaf: {href: suppdm.xpt}
keys: [QNAM]
aliases:
- {context: DomainDescription, name: Demographics}
variables:
- name: "QNAM"
  label: Qualifier Variable Name
  type: text
  length: 8
  origin: {type: Assigned, data_source: Sponsor}
- name: "QVAL"
  label: Data Value
  type: text
  length: 20
  valuelist: QVAL
"""
QVAL_VL = """\
dataset: SUPPDM
variable: QVAL
entries:
- name: RACEOTH
  where:
  - {variable: SUPPDM.QNAM, comparator: EQ, values: [RACEOTH]}
  item:
    name: RACEOTH
    label: Other Race
    type: text
    length: 20
    origin: {type: Assigned, data_source: Sponsor}
"""
VL_Y = "valuelists/suppdm__qval.yaml"
SUPP_Y = "datasets/suppdm.yaml"
AGE_Y = "methods/age.yaml"
SEX_Y = "codelists/sex.yaml"


def _files(**files: str):
    def edit(root: Path) -> None:
        for rel, text in files.items():
            _write(root, rel, text)

    return edit


def _add(rel: str, text: str):
    return _files(**{rel: text})


SUPP = _files(**{SUPP_Y: SUPPDM, VL_Y: QVAL_VL})


def _chain(*edits):
    def edit(root: Path) -> None:
        for one in edits:
            one(root)

    return edit


def test_supp_tree_is_clean(tree):
    SUPP(tree)
    assert _spec_findings(tree) == []


SEX_VAR = "  codelist: sex\n"
SEX_ORIGIN = "  origin: {type: Predecessor, source: DM.SEX}\n"
STUDYID_ORIGIN = "  origin: {type: Predecessor, source: DM.STUDYID}\n"
ALIAS_VAR = (
    '- name: "AGE2"\n  label: Age again\n  type: float\n  length: 8\n'
    "  significant_digits: 1\n  same_as: ADSL.AGE\n"
)
OTHER = _replace(
    "study.yaml", '  file_oid: "F"\n', '  file_oid: "F"\n  context: Other\n'
)
NO_STD = _replace(ADSL_Y, "standard: ADaMIG\n", "is_non_standard: true\n")
NO_CLASS = _replace(ADSL_Y, "class: SUBJECT LEVEL ANALYSIS DATASET\n", "")
CT_ONLY = _files(
    **{
        "standards.yaml": "standards:\n- {name: CDISC/NCI, type: CT, "
        "publishing_set: ADaM, version: x}\n"
    }
)
BIMO = _chain(
    _replace(
        "standards.yaml",
        "standards:\n",
        "standards:\n- {name: BIMO, type: IG, version: '1'}\n",
    ),
    _replace(ADSL_Y, "standard: ADaMIG\n", "standard: BIMO\n"),
    NO_CLASS,
)
ARM = """\
name: T1
title: Table 1
results:
- name: R1
  description: d
  reason: SPECIFIED IN SAP
  purpose: PRIMARY OUTCOME MEASURE
  datasets:
  - dataset: ADSL
    variables: [AGE]
"""
ARM_Y = "analysis-results/t1.yaml"
NAMED_WC = "conditions:\n- {variable: DM.USUBJID, comparator: EQ, values: [x]}\n"


PARAMCD = """\
- name: "PARAMCD"
  label: Parameter Code
  type: text
  length: 8
  origin: {type: Assigned, data_source: Sponsor}
"""


def _arm(extra: str = "", variables: str = "[AGE]"):
    return _add(ARM_Y, ARM.replace("[AGE]", variables) + extra)


def _parameter(name: str, where: str = ""):
    """A result on a dataset with PARAMCD; `name` is its parameter:, "" for none."""
    extra = where and (
        f"    where: [{{variable: ADSL.{where}, comparator: EQ, values: [x]}}]\n"
    )
    return _chain(
        _replace(ADSL_Y, "variables:\n", "variables:\n" + PARAMCD),
        _arm(extra + (f"  parameter: {name}\n" if name else "")),
    )


JOIN_WHERE = _replace(VL_Y, "{variable: SUPPDM.QNAM", "{variable: DM.USUBJID")

MORE_CASES = [
    # (id, edit, rule, severity)
    (
        "method-no-description",
        _replace(AGE_Y, "description: Age at informed consent.\n", ""),
        "undocumented-method",
        "error",
    ),
    (
        "collected-no-document",
        _replace(DM_Y, ", document: acrf, pages: [1]", ""),
        "collected-origin-page-ref",
        "warning",
    ),
    (
        "legacy-no-source",
        _chain(NO_STD, NO_CLASS, _replace(ADSL_Y, ", data_source: Sponsor", "")),
        "origin-source",
        "warning",
    ),
    (
        "same-as-derived",
        _replace(DM_Y, "variables:\n", "variables:\n" + ALIAS_VAR),
        "derived-method",
        "error",
    ),
    (
        "ct-only-standards",
        _chain(CT_ONLY, _replace(ADSL_Y, "standard: ADaMIG\n", "")),
        "dataset-standard",
        "error",
    ),
    (
        "codelist-standard-other-context",
        _chain(OTHER, _replace(SEX_Y, "standard: CDISC/NCI\n", "")),
        "codelist-standard",
        "error",
    ),
    (
        "codelist-standard-both",
        _replace(SEX_Y, "type: text\n", "type: text\nis_non_standard: true\n"),
        "codelist-standard",
        "warning",
    ),
    (
        "valuelist-origin-other-context",
        _chain(
            SUPP,
            OTHER,
            _replace(
                SUPP_Y,
                "  valuelist: QVAL\n",
                "  valuelist: QVAL\n  origin: {type: Assigned, data_source: Sponsor}\n",
            ),
        ),
        "valuelist-origin",
        "warning",
    ),
    (
        "supp-alias-other-context",
        _chain(
            SUPP,
            OTHER,
            _replace(SUPP_Y, "context: DomainDescription", "context: SAS"),
        ),
        "supp-alias",
        "warning",
    ),
    (
        "split-alias",
        _replace(DM_Y, 'name: "DM"', 'name: "DMX"'),
        "supp-alias",
        "warning",
    ),
    (
        "supp-valuelist",
        _chain(
            SUPP,
            _replace(SUPP_Y, "  valuelist: QVAL\n", ""),
            lambda root: (root / VL_Y).unlink(),
        ),
        "supp-valuelist",
        "error",
    ),
    (
        "supp-domain",
        _chain(SUPP, _replace(SUPP_Y, "domain: DM\n", "domain: AE\n")),
        "supp-domain",
        "error",
    ),
    (
        "value-non-standard-adam",
        _chain(
            SUPP,
            _replace(SUPP_Y, "purpose: Tabulation", "purpose: Analysis"),
            _replace(SUPP_Y, "standard: SDTMIG", "standard: ADaMIG"),
            _replace(
                VL_Y, "    length: 20\n", "    length: 20\n    is_non_standard: true\n"
            ),
        ),
        "adam-variable-non-standard",
        "error",
    ),
    (
        "value-non-standard-supp",
        _chain(
            SUPP,
            _replace(
                VL_Y, "    length: 20\n", "    length: 20\n    is_non_standard: true\n"
            ),
        ),
        "supp-value-non-standard",
        "warning",
    ),
    (
        "adam-role",
        _replace(ADSL_Y, SEX_VAR, SEX_VAR + "  role: Topic\n"),
        "adam-role",
        "warning",
    ),
    (
        "valuelist-no-where",
        _chain(
            SUPP,
            _replace(
                VL_Y,
                "  where:\n  - {variable: SUPPDM.QNAM, comparator: EQ, values: [RACEOTH]}\n",
                "  where: []\n",
            ),
        ),
        "valuelist-where",
        "error",
    ),
    (
        "empty-comment",
        _add("comments/c.yaml", 'description: " "\n'),
        "comment-description",
        "error",
    ),
    (
        "unresolved-oid",
        _replace(ADSL_Y, "codelist: sex", "codelist: {oid: CL.NOPE}"),
        "unresolved-oid-ref",
        "error",
    ),
    (
        "adam-collected",
        _replace(
            ADSL_Y,
            "{type: Derived, data_source: Sponsor}",
            "{type: Protocol, data_source: Sponsor}",
        ),
        "origin-type",
        "warning",
    ),
    (
        "adam-protocol-source",
        _replace(
            ADSL_Y,
            "{type: Derived, data_source: Sponsor}",
            "{type: Protocol, data_source: Vendor}",
        ),
        "origin-source",
        "warning",
    ),
    (
        "predecessor-format",
        _replace(ADSL_Y, "source: DM.SEX", "source: the DM sex"),
        "predecessor-format",
        "warning",
    ),
    ("where-join", _chain(SUPP, JOIN_WHERE), "where-join", "warning"),
    (
        "where-not-subject-level",
        _chain(
            SUPP, JOIN_WHERE, _replace(DM_Y, "keys: [USUBJID]", "keys: [USUBJID, SEX]")
        ),
        "where-subject-level",
        "warning",
    ),
    (
        "where-join-named",
        _chain(_add("whereclauses/w.yaml", NAMED_WC), _arm("    where: w\n")),
        "where-join",
        "warning",
    ),
    (
        "variable-label",
        _replace(ADSL_Y, "label: Age\n", 'label: ""\n'),
        "label",
        "warning",
    ),
    (
        "dataset-label",
        _replace(ADSL_Y, "label: Subject-Level Analysis Dataset", 'label: ""'),
        "label",
        "warning",
    ),
    (
        "structure",
        _replace(ADSL_Y, "structure: One record per subject", 'structure: ""'),
        "structure",
        "warning",
    ),
    (
        "sas-dataset-lowercase",
        _replace(ADSL_Y, "structure:", "sas_dataset_name: adsl\nstructure:"),
        "sas-dataset-name",
        "warning",
    ),
    (
        "sas-dataset-long",
        _replace(ADSL_Y, "structure:", "sas_dataset_name: ADSLLONGNAME\nstructure:"),
        "sas-name",
        "error",
    ),
    (
        "sas-field-illegal",
        _replace(ADSL_Y, SEX_VAR, SEX_VAR + "  sas_field_name: 1SEX\n"),
        "sas-name",
        "error",
    ),
    ("zero-length", _replace(ADSL_Y, "length: 12", "length: 0"), "length", "error"),
    (
        "negative-digits",
        _replace(ADSL_Y, "significant_digits: 1", "significant_digits: -1"),
        "significant-digits",
        "error",
    ),
    (
        "class-name",
        _replace(DM_Y, "class: SPECIAL PURPOSE", "class: SPECIAL"),
        "class-name",
        "error",
    ),
    (
        "publishing-set-name",
        _replace("standards.yaml", "publishing_set: ADaM", "publishing_set: ADAM"),
        "standard-publishing-set",
        "error",
    ),
    (
        "standard-name",
        _replace("standards.yaml", '"CDISC/NCI"\n', '"NCI"\n'),
        "standard-name",
        "error",
    ),
    (
        "leaf-oid",
        _replace(
            "documents.yaml", "  href: acrf.pdf\n", "  href: acrf.pdf\n  oid: 1acrf\n"
        ),
        "leaf-oid",
        "error",
    ),
    (
        "empty-conditions",
        _add("whereclauses/w.yaml", "conditions: []\n"),
        "where-clause-empty",
        "error",
    ),
    (
        "empty-values",
        _chain(SUPP, _replace(VL_Y, "values: [RACEOTH]", "values: []")),
        "where-clause-empty",
        "error",
    ),
    (
        "empty-valuelist",
        _chain(SUPP, _add(VL_Y, "dataset: SUPPDM\nvariable: QVAL\nentries: []\n")),
        "empty-valuelist",
        "error",
    ),
    (
        "empty-codelist",
        _add("codelists/empty.yaml", "name: EMPTY\nis_non_standard: true\nterms: []\n"),
        "empty-codelist",
        "error",
    ),
    ("arm-parameter-name", _parameter("ADSL.AGE"), "analysis-parameter", "error"),
    (
        "arm-parameter-unselected",
        _parameter("ADSL.PARAMCD", "AGE"),
        "analysis-parameter",
        "error",
    ),
    (
        "arm-parameter-absent",
        _parameter("", "PARAMCD"),
        "analysis-parameter",
        "warning",
    ),
    ("arm-no-variable", _arm(variables="[]"), "analysis-variable", "error"),
]


@pytest.mark.parametrize(
    "edit,rule,severity",
    [c[1:] for c in MORE_CASES],
    ids=[c[0] for c in MORE_CASES],
)
def test_more_spec_rules(tree, edit, rule, severity):
    test_spec_rule(tree, edit, rule, severity)


NEGATIVES = [
    # (id, near-miss edit, rule that must stay quiet)
    (
        "method-described",
        _replace(AGE_Y, "Age at informed consent.", "Other."),
        "undocumented-method",
    ),
    (
        "collected-documents-list",
        _replace(
            DM_Y,
            "document: acrf, pages: [1]",
            "documents: [{ref: acrf, pages: [1]}]",
        ),
        "collected-origin-page-ref",
    ),
    (
        "bimo-is-not-adam",
        BIMO,
        "dataset-class",
    ),
    (
        "same-as-with-method",
        _replace(DM_Y, "variables:\n", "variables:\n" + ALIAS_VAR + "  method: age\n"),
        "derived-method",
    ),
    (
        "ct-only-with-flag",
        _chain(
            CT_ONLY,
            NO_STD,
            NO_CLASS,
            _replace(DM_Y, "standard: SDTMIG\n", "is_non_standard: true\n"),
        ),
        "dataset-standard",
    ),
    (
        "external-codelist",
        _add(
            "codelists/x.yaml",
            "name: X\nexternal: {dictionary: MedDRA, version: '1'}\n",
        ),
        "codelist-standard",
    ),
    ("valuelist-origin-values-only", SUPP, "valuelist-origin"),
    ("supp-alias-present", SUPP, "supp-alias"),
    (
        "adam-name-is-no-split",
        _replace(ADSL_Y, "structure:", "domain: XX\nstructure:"),
        "supp-alias",
    ),
    ("supp-valuelist-present", SUPP, "supp-valuelist"),
    ("supp-domain-parent", SUPP, "supp-domain"),
    (
        "sdtm-non-standard",
        _replace(DM_Y, "  length: 20\n", "  length: 20\n  is_non_standard: true\n"),
        "adam-variable-non-standard",
    ),
    (
        "sdtm-role",
        _replace(DM_Y, "  length: 20\n", "  length: 20\n  role: Identifier\n"),
        "adam-role",
    ),
    ("where-present", SUPP, "valuelist-where"),
    (
        "comment-with-document",
        _add("comments/c.yaml", 'description: ""\ndocuments: [{ref: acrf}]\n'),
        "comment-description",
    ),
    (
        "resolving-oid",
        _replace(ADSL_Y, "codelist: sex", "codelist: {oid: CL.SEX}"),
        "unresolved-oid-ref",
    ),
    (
        "overridden-oid",
        _chain(
            _replace(SEX_Y, "type: text\n", "type: text\noid: CL.OTHER\n"),
            _replace(ADSL_Y, "codelist: sex", "codelist: {oid: CL.OTHER}"),
        ),
        "unresolved-oid-ref",
    ),
    (
        "value-item-and-leaf-oids",
        _chain(
            SUPP,
            _replace(
                SUPP_Y,
                "  valuelist: QVAL\n",
                "  valuelist: QVAL\n  codelist: {oid: LF.ACRF}\n",
            ),
            _replace(SEX_Y, "standard: CDISC/NCI", "standard: {oid: STD.CDISC.NCI}"),
            _add(
                "whereclauses/w.yaml",
                "conditions:\n- {variable: {oid: IT.SUPPDM.QVAL.RACEOTH}, "
                "comparator: EQ, values: [x]}\n",
            ),
        ),
        "unresolved-oid-ref",
    ),
    ("sdtm-collected", SUPP, "origin-type"),
    (
        "predecessor-supp-qnam",
        _replace(ADSL_Y, "source: DM.SEX", 'source: SUPPDM.QVAL where QNAM="X"'),
        "predecessor-format",
    ),
    (
        "where-join-commented",
        _chain(
            SUPP,
            JOIN_WHERE,
            _add("comments/j.yaml", "description: join on USUBJID\n"),
            _replace(VL_Y, "- name: RACEOTH\n", "- name: RACEOTH\n  comment: j\n"),
        ),
        "where-join",
    ),
    ("where-subject-level", _chain(SUPP, JOIN_WHERE), "where-subject-level"),
    (
        "where-level-unknown",
        _chain(SUPP, JOIN_WHERE, _replace(DM_Y, "keys: [USUBJID]\n", "")),
        "where-subject-level",
    ),
    ("labels-present", SUPP, "label"),
    ("structure-present", SUPP, "structure"),
    (
        "sas-names-legal",
        _replace(ADSL_Y, "structure:", "sas_dataset_name: ADSL_1\nstructure:"),
        "sas-name",
    ),
    ("upper-sas-dataset", SUPP, "sas-dataset-name"),
    ("class-listed", SUPP, "class-name"),
    ("standard-listed", SUPP, "standard-name"),
    (
        "leaf-oid-ncname",
        _replace(
            "documents.yaml", "  href: acrf.pdf\n", "  href: acrf.pdf\n  oid: LF.a-1\n"
        ),
        "leaf-oid",
    ),
    ("conditions-present", SUPP, "where-clause-empty"),
    ("valuelist-filled", SUPP, "empty-valuelist"),
    (
        "linked-codelist-has-no-own-terms",
        _add(
            "codelists/sexl.yaml",
            "name: SEXL\nlinked_to: SEX\nis_non_standard: true\n",
        ),
        "empty-codelist",
    ),
    ("arm-parameter", _parameter("ADSL.PARAMCD", "PARAMCD"), "analysis-parameter"),
    ("arm-no-parameter", _parameter("", "AGE"), "analysis-parameter"),
    ("arm-with-variable", _arm(), "analysis-variable"),
]


@pytest.mark.parametrize(
    "edit,rule", [c[1:] for c in NEGATIVES], ids=[c[0] for c in NEGATIVES]
)
def test_rule_stays_quiet(tree, edit, rule):
    edit(tree)
    findings = run_lint(tree)
    assert not [str(f) for f in findings if f.rule in (rule, "xref", "schema")]
