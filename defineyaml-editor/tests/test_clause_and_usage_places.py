"""The clause read back in words, where a finding and a usage point."""

from pathlib import Path

from defineyaml_editor import findings, usages, where_values

EXAMPLE = Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"


def test_clause_preview_reads_like_the_web_editor():
    conditions = [
        {"variable": "ADLB.PARAMCD", "comparator": "NOTIN", "values": ["ALT", 4]},
        {"variable": "ADLB.AVAL", "comparator": "GE"},
    ]
    decodes = {"ALT": "Alanine Aminotransferase"}
    assert where_values.clause_preview(conditions, lambda v: decodes) == (
        'Applies when ADLB.PARAMCD not in ("ALT" (Alanine Aminotransferase), "4")'
        "  AND  ADLB.AVAL \u2265 ?"
    )
    assert where_values.clause_preview([], lambda v: {}).startswith("No conditions yet")


def test_ordering_is_questioned_on_coded_text_only():
    assert where_values.comparator_note("LT", "text", [("a", None)])
    assert not where_values.comparator_note("EQ", "text", [("a", None)])
    assert not where_values.comparator_note("LT", "integer", [("1", None)])
    assert not where_values.comparator_note("LT", "text", [])


def test_field_for_finding_reads_the_rule_then_the_message():
    fields = {"name", "type", "length", "codelist", "method", "origin"}
    for rule, message, field in [
        ("length", "DM.AGE: type integer requires length:", "length"),
        ("derived-method", "DM.AGE: a Derived origin requires method:", "method"),
        ("predecessor-source", "DM.AGE: a Predecessor origin names x", "origin"),
        ("xref", "something else entirely", None),
    ]:
        assert findings.field_for_finding(rule, message, fields) == field, rule


def test_a_usage_says_where_it_is():
    used = usages.usages_for(EXAMPLE, "codelists", "sex")["used_by"]
    use = next(u for u in used if u["row"] == "SEX")
    assert use["path"][0] == "variables" and use["path"][-1] == "codelist"
