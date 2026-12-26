"""Lint rules from ODM 1.3.2 and the implementation guides (lint_ig, ADaMIG 1.3,
ADaM Conformance Rules v4.0, SDTMIG 3.4)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from defineyaml import lint_ig
from defineyaml.cli import app
from defineyaml.lint import run_lint

REPO = Path(__file__).parents[2]
STUDY = """\
odm: {file_oid: F, context: Other}
study: {oid: S, name: S, description: A study, protocol_name: P}
metadata_version: {oid: MDV, name: MDV}
"""
STANDARDS = """\
standards:
- {name: ADaMIG, type: IG, version: "1.3"}
- {name: SDTMIG, type: IG, version: "3.4"}
"""
KEYS = """\
- {name: STUDYID, label: Study Identifier, type: text, length: 12}
- {name: USUBJID, label: Unique Subject Identifier, type: text, length: 20}
"""


def _dataset(name: str, cls: str, variables: str, extra: str = "") -> str:
    adam = name.startswith("AD")
    head = "standard: ADaMIG" if adam else f"standard: SDTMIG\ndomain: {name}"
    purpose = "Analysis" if adam else "Tabulation"
    return (
        f"name: {name}\nlabel: {name}\nclass: {cls}\nstructure: One record\n"
        f"purpose: {purpose}\n{head}\n{extra}variables:\n{KEYS}{variables}"
    )


def _var(
    name: str, type_: str = "text", label: str = "A label", extra: str = ""
) -> str:
    size = {"text": ", length: 8", "integer": ", length: 8"}.get(type_, "")
    return f"- {{name: {name}, label: {label}, type: {type_}{size}{extra}}}\n"


def _codelist(name: str, *terms: str, type_: str = "text") -> str:
    lines = "".join(f"- {{{t}}}\n" for t in terms)
    return f"name: {name}\ntype: {type_}\nis_non_standard: true\nterms:\n{lines}"


def _lint(root: Path, files: dict[str, str]) -> list[tuple[str, str, str]]:
    for rel, text in {
        "study.yaml": STUDY,
        "standards.yaml": STANDARDS,
        **files,
    }.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return [(f.severity, f.rule, f.message) for f in run_lint(root)]


def _hits(found, rule: str) -> list[tuple[str, str]]:
    assert not [f for f in found if f[1] in ("schema", "xref")]
    return [(severity, message) for severity, r, message in found if r == rule]


ADSL_CLASS = "SUBJECT LEVEL ANALYSIS DATASET"
BDS = "BASIC DATA STRUCTURE"
PARAM = _var("PARAM") + _var("PARAMCD") + _var("AVAL", "integer")


@pytest.mark.parametrize(
    ("cls", "variables", "rule", "severity", "text"),
    [
        (ADSL_CLASS, _var("TOOLONGNAME"), "variable-name", "error", "TOOLONGNAME"),
        (ADSL_CLASS, _var("_X"), "variable-name", "error", "_X"),
        (ADSL_CLASS, _var("X", label="L" * 41), "label-length", "error", "41"),
        (
            ADSL_CLASS,
            "- {name: X, label: X, type: text, length: 201}\n",
            "text-length",
            "error",
            "201",
        ),
        (ADSL_CLASS, _var("TRT01PN", "integer"), "adam-companion", "error", "TRT01P "),
        (ADSL_CLASS, _var("TRT02A"), "adam-companion", "error", "TRT02P "),
        (BDS, PARAM + _var("CRIT2FL"), "adam-companion", "error", "CRIT2 "),
        (BDS, PARAM + _var("AVALCA1N"), "adam-companion", "error", "AVALCAT1 "),
        (
            BDS,
            _var("PARAM") + _var("PARAMCD"),
            "adam-required",
            "error",
            "AVAL or AVALC",
        ),
        (
            BDS,
            _var("AVAL", "integer") + _var("PARAM"),
            "adam-required",
            "error",
            "PARAMCD",
        ),
        (
            ADSL_CLASS,
            _var("RFDT", "integer", "Reference"),
            "adam-date-label",
            "warning",
            "Date",
        ),
        (
            ADSL_CLASS,
            _var("RFDT", "text", "Ref Date"),
            "adam-date-type",
            "warning",
            "numeric",
        ),
    ],
)
def test_adam_rule(tmp_path, cls, variables, rule, severity, text):
    name = "ADSL" if cls == ADSL_CLASS else "ADLB"
    found = _lint(tmp_path, {f"datasets/{name}.yaml": _dataset(name, cls, variables)})
    ((got, message),) = _hits(found, rule)
    assert got == severity
    assert text in message


@pytest.mark.parametrize(
    "variables",
    [
        _var("TRT01P") + _var("TRT01PN", "integer"),
        _var("TRTSDT", "integer", "Date of First Exposure to Treatment"),
        _var("TRTSDTM", "integer", "Datetime of First Exposure to Treatment"),
        _var("ASTDTM", "integer", "Analysis Start Date/Time"),
        _var("AELTM", "text", "Planned Elapsed"),
        _var("SEXN", "integer"),  # no rule names it
    ],
)
def test_adam_rules_accept(tmp_path, variables):
    found = _lint(
        tmp_path, {"datasets/adsl.yaml": _dataset("ADSL", ADSL_CLASS, variables)}
    )
    assert not [f for f in found if f[1].startswith("adam-")]


def test_time_to_event_needs_cnsr(tmp_path):
    text = _dataset("ADTTE", BDS, PARAM, "subclasses: [{name: TIME-TO-EVENT}]\n")
    ((_, message),) = _hits(_lint(tmp_path, {"datasets/a.yaml": text}), "adam-required")
    assert "CNSR" in message


def test_variable_shared_with_adsl_keeps_label_and_type(tmp_path):
    found = _lint(
        tmp_path,
        {
            "datasets/adsl.yaml": _dataset(
                "ADSL", ADSL_CLASS, _var("AGE", "integer", "Age")
            ),
            "datasets/adlb.yaml": _dataset(
                "ADLB", BDS, PARAM + _var("AGE", "text", "Age at Entry")
            ),
        },
    )
    messages = [m for _, m in _hits(found, "adsl-mismatch")]
    assert len(messages) == 2
    assert all(m.startswith("ADLB.AGE") for m in messages)


def test_adam_structure_rules_skip_non_adam_and_non_standard(tmp_path):
    legacy = _dataset("ADX", BDS, "").replace(
        f"class: {BDS}\n", "is_non_standard: true\n"
    )
    found = _lint(
        tmp_path,
        {
            "datasets/adx.yaml": legacy.replace("standard: ADaMIG\n", ""),
            "datasets/dm.yaml": _dataset(
                "DM", "SPECIAL PURPOSE", _var("RFDT", "text", "Reference")
            ),
        },
    )
    assert not [f for f in found if f[1].startswith("adam-")]


@pytest.mark.parametrize(
    ("variable", "code", "bad"),
    [
        ("VSTESTCD", "SYSBP", False),
        ("VSTESTCD", "1SYSBP", True),
        ("VSTESTCD", "SYSTOLICBP", True),
        ("VSTEST", "T" * 40, False),
        ("VSTEST", "T" * 41, True),
        ("IETEST", "T" * 41, False),
        ("VSPOS", "T" * 41, False),
    ],
)
def test_test_codes(tmp_path, variable, code, bad):
    found = _lint(
        tmp_path,
        {
            "datasets/vs.yaml": _dataset(
                "VS", "FINDINGS", _var(variable, extra=", codelist: C")
            ),
            "codelists/c.yaml": _codelist("C", f"code: {code}"),
        },
    )
    assert bool(_hits(found, "test-code")) is bad


def test_linked_codelist_is_checked_through_its_source(tmp_path):
    found = _lint(
        tmp_path,
        {
            "datasets/vs.yaml": _dataset(
                "VS", "FINDINGS", _var("VSTEST", extra=", codelist: T")
            ),
            "codelists/c.yaml": _codelist("C", f"code: A, decode: {'T' * 41}"),
            "codelists/t.yaml": "name: T\ntype: text\nis_non_standard: true\nlinked_to: C\n",
        },
    )
    assert _hits(found, "test-code")


@pytest.mark.parametrize(
    ("type_", "terms", "rule"),
    [
        ("text", ("code: A, rank: 1", "code: B, rank: 1"), "rank"),
        ("integer", ('code: "1"', 'code: "01"'), "coded-value"),
        ("float", ('code: "1"', 'code: "1.0"'), "coded-value"),
        ("integer", ('code: "1.5"',), "coded-value"),
        ("float", ("code: LOW",), "coded-value"),
        ("text", ('code: "1"', 'code: "1.0"'), None),
        ("integer", ('code: "-1", rank: 1', 'code: "2", rank: 2'), None),
    ],
)
def test_odm_codelist_values(tmp_path, type_, terms, rule):
    found = _lint(tmp_path, {"codelists/c.yaml": _codelist("C", *terms, type_=type_)})
    errors = {r for s, r, _ in found if s == "error"}
    assert errors == ({rule} if rule else set())


@pytest.mark.parametrize(("type_", "bad"), [("text", True), ("integer", False)])
def test_codelist_type_matches_variable(tmp_path, type_, bad):
    found = _lint(
        tmp_path,
        {
            "datasets/vs.yaml": _dataset(
                "VS", "FINDINGS", _var("VSX", "integer", extra=", codelist: C")
            ),
            "codelists/c.yaml": _codelist("C", 'code: "1"', type_=type_),
        },
    )
    assert bool(_hits(found, "codelist-type")) is bad


@pytest.mark.parametrize(
    ("as_of", "bad"),
    [("2026-01-01T00:00:00", False), ("2026-01-03T00:00:00", True), ("2026", False)],
)
def test_as_of_is_not_after_creation(tmp_path, as_of, bad):
    study = STUDY.replace(
        "context: Other",
        f'context: Other, as_of_datetime: "{as_of}", '
        'creation_datetime: "2026-01-02T00:00:00"',
    )
    assert bool(_hits(_lint(tmp_path, {"study.yaml": study}), "as-of-datetime")) is bad


@pytest.mark.parametrize("example", ["adam", "sdtm"])
def test_cdisc_examples_have_no_ig_errors(tmp_path, example):
    """Calibration: CDISC's own files must not trip a rule of this module."""
    source = REPO / "define-xml" / "examples" / f"{example}.xml"
    result = CliRunner().invoke(
        app, ["import", str(source), "--destination", str(tmp_path / "t")]
    )
    assert result.exit_code == 0, result.output
    rules = {
        "variable-name", "label-length", "text-length", "adsl-mismatch",
        "adam-required", "adam-companion", "adam-date-label", "adam-date-type",
        "test-code", "coded-value", "codelist-type", "rank", "as-of-datetime",
    }  # fmt: skip
    assert not [str(f) for f in run_lint(tmp_path / "t") if f.rule in rules]


def test_companion_templates_have_no_leftover_index():
    for rule in lint_ig.COMPANIONS:
        groups = rule.present.groupindex
        assert rule.needs.format(**dict.fromkeys(groups, "1")).isupper()
