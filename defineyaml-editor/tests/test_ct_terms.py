"""What standard CT fills into a term, the codelist check, and rereading a CSV."""

from defineyaml_editor import ct_terms, standard_scaffold
from defineyaml_editor.cdisc import standard_csv

REF = {
    "terms": [
        {"code": "M", "decode": "Male", "nci_code": "C1"},
        {"code": "U", "decode": None, "nci_code": None},
    ]
}


def test_fill_and_align():
    filled = ct_terms.fill_code({"code": "M", "extended": True}, REF, decode=True)
    assert filled == {"code": "M", "decode": "Male", "nci_code": "C1"}
    assert ct_terms.fill_code({"code": "M"}, REF, decode=False) == {
        "code": "M",
        "nci_code": "C1",
    }
    # case matters; an empty code is left alone
    assert ct_terms.fill_code({"code": "m", "nci_code": "C1"}, REF, decode=True) == {
        "code": "m",
        "extended": True,
    }
    assert ct_terms.fill_code({"code": "", "nci_code": "C9"}, REF, decode=True) == {
        "code": "",
        "nci_code": "C9",
    }
    terms = [{"code": "M"}, {"decode": "male "}]
    assert ct_terms.fill_decode(terms, 1, REF) == {"decode": "male "}  # M is taken
    assert ct_terms.fill_decode(terms[1:], 0, REF)["code"] == "M"
    aligned, changed = ct_terms.align([{"code": "U", "extended": True}, {}], REF)
    assert aligned == [{"code": "U"}, {}] and changed == 1


def test_codelist_mismatch():
    hint = {
        "codelist": ["sex"],
        "codelist_ccode": ["C66731"],
        "sources": [{"codelist": "sex", "codelist_ccode": "C66731"}],
    }
    codelists = [("SEX_DM", "C66731"), ("ARM", None)]
    for fine in ("SEX", "sex", "SEX_DM", {"oid": "CL.X"}, "oid:CL.X", "NOTSAVED"):
        assert standard_scaffold.codelist_mismatch(fine, hint, codelists) == ""
    assert "has no NCI Code" in standard_scaffold.codelist_mismatch(
        "ARM", hint, codelists
    )
    missing = standard_scaffold.codelist_mismatch(None, hint, codelists)
    assert missing == "Standard expects codelist sex (C66731). This tree has SEX_DM."
    assert standard_scaffold.codelist_mismatch("ARM", None, codelists) == ""


def test_a_changed_csv_is_read_again(tmp_path):
    header = "Domain,CDASHIG Variable\n"
    (tmp_path / "a.csv").write_text(header + "DM,AGE\n")
    assert standard_csv.list_units(tmp_path, "a.csv")[0]["unit"] == "DM"
    (tmp_path / "a.csv").write_text(header + "AE,AETERM\nAE,AEDECOD\n")
    assert standard_csv.list_units(tmp_path, "a.csv") == [
        {"unit": "AE", "variable_count": 2}
    ]
