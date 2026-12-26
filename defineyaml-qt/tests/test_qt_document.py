"""The open-object model, without widgets."""

import pytest
from pydantic import ValidationError

from defineyaml_qt.document import MISSING, ChangedOnDiskError, Document


def test_untouched_save_writes_nothing(tree_dir):
    doc = Document.open(tree_dir, "datasets", "adsl")
    before = doc.path.stat().st_mtime_ns
    assert not doc.dirty
    doc.save()
    assert doc.path.stat().st_mtime_ns == before


def test_defaults_and_emptied_fields_drop_their_key(tree_dir):
    doc = Document.open(tree_dir, "datasets", "adsl")
    path = ("variables", 0, "role")
    assert doc.normalized(path, "") is MISSING
    assert doc.normalized(("variables", 0, "has_no_data"), False, False) is MISSING
    # spelled out in the file: stays spelled out
    doc.loaded["variables"][0]["has_no_data"] = False
    doc.data["variables"][0]["has_no_data"] = False
    assert doc.normalized(("variables", 0, "has_no_data"), False, False) is False


def test_optional_mapping_appears_and_disappears_with_its_fields(tree_dir):
    doc = Document.open(tree_dir, "datasets", "adsl")
    del doc.data["leaf"], doc.loaded["leaf"]
    doc.set(("leaf", "href"), "adsl.xpt")
    assert doc.data["leaf"] == {"href": "adsl.xpt"}
    doc.set(("leaf", "href"), MISSING)
    assert "leaf" not in doc.data


def test_errors_carry_the_field_path(tree_dir):
    doc = Document.open(tree_dir, "datasets", "adsl")
    doc.set(("variables", 1, "label"), MISSING)
    doc.set(("variables", 2, "origin", "type"), "Guessed")
    paths = [p for p, _ in doc.errors()]
    assert ("variables", 1, "label") in paths
    assert ("variables", 2, "origin", "type") in paths
    with pytest.raises(ValidationError):
        doc.save()


def test_changed_on_disk_refuses_then_overwrites_keeping_comments(tree_dir):
    doc = Document.open(tree_dir, "datasets", "adsl")
    theirs = "# someone else's note\n" + doc.path.read_text(encoding="utf-8")
    doc.path.write_text(theirs, encoding="utf-8")
    doc.set(("label",), "Mine")
    with pytest.raises(ChangedOnDiskError):
        doc.save()
    assert doc.path.read_text(encoding="utf-8") == theirs
    doc.save(force=True)
    assert "# someone else's note" in doc.path.read_text(encoding="utf-8")
    assert "label: Mine" in doc.path.read_text(encoding="utf-8")
    assert not doc.dirty and not doc.changed_on_disk()


def test_deleted_on_disk_is_a_conflict(tree_dir):
    doc = Document.open(tree_dir, "comments", "studyid_com")
    doc.set(("description",), "New text")
    doc.path.unlink()
    with pytest.raises(ChangedOnDiskError, match="deleted"):
        doc.save()


def test_new_object_is_written_on_first_save(tree_dir):
    doc = Document.new(tree_dir, "comments", "sub/note", {})
    assert doc.dirty and not doc.path.exists()
    doc.set(("description",), "Hello")
    doc.save()
    assert doc.path.read_text(encoding="utf-8") == "description: Hello\n"
    with pytest.raises(ValueError, match="already exists"):
        Document.new(tree_dir, "comments", "sub/note", {})


def test_a_file_that_is_not_a_mapping_is_refused(tree_dir):
    (tree_dir / "comments" / "bad.yaml").write_text("- a\n")
    with pytest.raises(ValueError, match="mapping"):
        Document.open(tree_dir, "comments", "bad")
