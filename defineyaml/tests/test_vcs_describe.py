"""What changed, in words."""

from __future__ import annotations

from defineyaml.vcs import describe

OLD = """\
name: ADSL
label: Subjects
variables:
- name: AGE
  origin: {pages: 1}
- name: SEX
"""


def where(old, new):
    return [(c.where, c.what) for c in describe.changes(old, new)]


def test_changes():
    new = OLD.replace("Subjects", "All").replace("pages: 1", "pages: 2")
    assert where(OLD, new) == [
        ("label", "changed"),
        ("variables AGE > origin > pages", "changed"),
    ]
    assert where(OLD, OLD + "- name: RACE\n") == [("variables RACE", "added")]
    assert where(OLD, OLD.replace("- name: SEX\n", "")) == [
        ("variables SEX", "removed")
    ]
    swapped = OLD.replace("- name: SEX\n", "").replace(
        "- name: AGE", "- name: SEX\n- name: AGE"
    )
    assert where(OLD, swapped) == [("variables", "moved")]
    assert where("values: [a, b]\n", "values: [b, a]\n") == [("values", "moved")]
    assert where(OLD, "# hi\n" + OLD) == [("comments or layout", "changed")]
    assert where(OLD, OLD) == []
    assert where("a: [", "a: 1\n") == [("", "changed")]
    assert where(None, OLD) == [("", "added")]
    assert where(OLD, None) == [("", "removed")]
    assert where("a: 1\n", "a: 1\na: 2\n") == [("", "changed")]
    assert len(describe.changes("a: x\n", f"a: {'y' * 500}\n")[0].new) == 200


def message(files, **kwargs):
    changes = {path: describe.changes(*pair) for path, pair in files.items()}
    return describe.message(changes, **kwargs)


def test_messages():
    new = OLD.replace("Subjects", "All").replace("pages: 1", "pages: 2")
    new = new.replace("- name: SEX", "- name: SEX\n  label: Sex")
    text = message({"datasets/ADSL.yaml": (OLD, new)}, user="Anna <a@b.invalid>")
    assert text.startswith("Edit dataset ADSL: label, variables AGE, SEX\n\n- ")
    assert "Edited-by: Anna\nMade-with: DefineYAML " in text
    assert "@" not in text

    subject = lambda files, **kw: message(files, **kw).split("\n")[0]
    code = "name: RACE\nterms: [{code: A}]\n"
    assert subject({"codelists/RACE.yaml": (None, code)}) == "Add codelist RACE"
    method = "name: trtsdt\ndescription: first dose of the treatment\n"
    assert subject({"methods/adsl/trtsdt.yaml": (method, None)}) == (
        "Delete method adsl/trtsdt"
    )
    renamed = {
        "methods/adsl/x.yaml": (method, None),
        "methods/adsl/y.yaml": (None, method),
        "datasets/ADSL.yaml": (OLD, new),
    }
    assert subject(renamed) == "Rename method adsl/x to adsl/y (3 files)"
    assert subject(renamed, action="Do it") == "Do it (3 files)"

    many = {f"methods/a_rather_long_name_{i}.yaml": (None, method) for i in range(30)}
    text = message(many)
    assert len(text.split("\n")[0]) <= 72
    assert " more" in text.split("\n")[0]
    assert "and 10 more" in text
    wide = OLD + "".join(f"- name: VARIABLE{i}\n" for i in range(30))
    assert len(subject({"datasets/ADSL.yaml": (OLD, wide)})) <= 72


def test_a_new_tree_is_not_a_list_of_names():
    added = describe.changes(None, "name: x\n")
    found = {p: added for p in ("study.yaml", "datasets/DM.yaml", "methods/m.yaml")}
    assert describe.message(found).startswith("Add the define tree (3 files)\n")


def test_line_endings_are_no_change():
    crlf = OLD.replace("\n", "\r\n")
    assert describe.changes(OLD, crlf) == describe.changes(crlf, OLD) == []
