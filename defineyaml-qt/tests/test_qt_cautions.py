"""The amber notes on single values."""

from defineyaml_qt import cautions


class Refs:
    def names(self, _target):
        return ["DM.AGE"]

    def resolve(self, _target, text):
        return text if text == "DM.AGE" else None


def test_cautions():
    data = {
        "name": "DM",
        "label": "x" * 41,
        "class": "",
        "keys": ["AGE", "NOPE"],
        "variables": [
            {
                "name": "toolongname",
                "type": "string",
                "same_as": "DM.GONE",
                "origin": {"type": "Collected", "data_source": "Subject"},
            },
            {"name": "AGE", "type": "integer", "label": "Age"},
        ],
    }

    def note(*path, kind="datasets", of=data):
        return cautions.caution(kind, of, path, Refs())

    assert "41 characters" in note("label")
    assert "Required" in note("class") and "NOPE" in note("keys")
    assert "over the 8" in note("variables", 0, "name")
    assert "lowercase" in note("variables", 0, "name")
    assert "data type" in note("variables", 0, "type")
    assert "not a saved variable" in note("variables", 0, "same_as")
    assert "CRF page" in note("variables", 0, "origin", "data_source")
    assert not any(note("variables", 1, k) for k in ("name", "type", "label"))

    where = {
        "conditions": [{"variable": "DM.AGE"}, {"variable": "AE.AETERM"}],
    }
    assert "2 datasets" in note("comment", kind="whereclauses", of=where)
    where["comment"] = "joined"
    assert not note("comment", kind="whereclauses", of=where)

    lists = {"type": "text", "sas_format_name": "SEX."}
    assert "$" in note("sas_format_name", kind="codelists", of=lists)
    standards = {"standards": [{"name": "SDTMIG", "type": "CT"}]}
    for key, part in (("name", "CDISC/NCI"), ("publishing_set", "publishing set")):
        assert part in note("standards", 0, key, kind="standards", of=standards)
