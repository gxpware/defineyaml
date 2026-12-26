"""Forms come from the models: every field is described, once, with a usable kind."""

import pytest

from defineyaml import models
from defineyaml_qt.document import MISSING
from defineyaml_qt.schema import describe
from defineyaml_qt.values import display, parse, text_editable

_MODELS = [
    getattr(models, name)
    for name in models.__all__
    if isinstance(getattr(models, name), type)
]


@pytest.mark.parametrize("model", _MODELS, ids=lambda m: m.__name__)
def test_every_field_is_described_by_its_yaml_name(model):
    expected = [info.alias or name for name, info in model.model_fields.items()]
    assert sorted(s.name for s in describe(model)) == sorted(expected)


def test_variable_columns():
    specs = describe(models.Variable)
    assert [s.name for s in specs][:6] == [
        "name",
        "label",
        "type",
        "length",
        "codelist",
        "origin",
    ]
    assert {s.name for s in specs if s.hidden} >= {"oid", "aliases", "same_as"}
    kinds = {s.name: s.kind for s in specs}
    assert kinds["codelist"] == "ref" and kinds["origin"] == "one_or_many"
    assert kinds["type"] == "enum" and kinds["mandatory"] == "bool"
    assert "class" in [s.name for s in describe(models.Dataset)]


def test_text_round_trip_of_references_and_lists():
    spec = {s.name: s for s in describe(models.Variable)}
    assert parse(spec["codelist"], "oid:CL.X") == {"oid": "CL.X"}
    assert display(spec["codelist"], {"oid": "CL.X"}) == "oid:CL.X"
    assert parse(spec["length"], "8") == 8 and parse(spec["length"], "8a") == "8a"
    values = next(s for s in describe(models.RangeCheck) if s.name == "values")
    assert text_editable(values, ["A", "B"])
    assert not text_editable(values, ["A, B"])  # joining would split it
    assert not text_editable(spec["label"], "two\nlines")
    assert text_editable(spec["label"], MISSING)
