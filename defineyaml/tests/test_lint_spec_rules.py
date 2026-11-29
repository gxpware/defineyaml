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
        "warning",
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
        "warning",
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
