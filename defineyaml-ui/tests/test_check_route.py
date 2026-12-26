"""`/api/check` (lint + build + XSD of the built define.xml) and `/api/schema/enums`."""

from __future__ import annotations

from pathlib import Path

from defineyaml import ct, tree
from defineyaml.xml_import import import_define_xml
from defineyaml_ui.server import create_app

ADAM = Path(__file__).resolve().parents[2] / "define-xml" / "examples" / "adam.xml"


def _route(app, path):
    return next(r for r in app.routes if getattr(r, "path", None) == path).endpoint


def test_check_reports_a_valid_import_as_schema_valid(tmp_path):
    import_define_xml(ADAM, tmp_path / "tree")
    result = _route(create_app(tmp_path / "tree"), "/api/check")()
    assert result["build_error"] is None
    assert result["xsd_available"] is True
    assert result["xsd"] == []


def test_check_reports_xsd_errors_with_their_object(tmp_path):
    root = tmp_path / "tree"
    import_define_xml(ADAM, root)
    key = tree.list_items(root, "datasets")[0]["key"]
    data = tree.read_object(root, "datasets", key)
    data["class"] = "NOT A CLASS"
    tree.save_object(root, "datasets", key, data)
    result = _route(create_app(root), "/api/check")()
    assert result["build_error"] is None
    (err,) = [e for e in result["xsd"] if "NOT A CLASS" in e["message"]]
    assert err["context"].startswith("ItemGroupDef OID=")


def test_check_links_lint_findings_to_objects(tmp_path):
    root = tmp_path / "tree"
    import_define_xml(ADAM, root)
    study = tree.read_object(root, "study", "study")
    study["dataset_order"] = ["NOPE"]
    tree.save_object(root, "study", "study", study)
    findings = _route(create_app(root), "/api/check")()["findings"]
    (f,) = [f for f in findings if f["rule"] == "dataset-order"]
    assert (f["kind"], f["key"]) == ("study", "study")


def test_check_surfaces_a_build_failure(tmp_path):
    root = tmp_path / "tree"
    import_define_xml(ADAM, root)
    key = tree.list_items(root, "datasets")[0]["key"]
    data = tree.read_object(root, "datasets", key)
    data["variables"][0]["codelist"] = "no-such-codelist"
    tree.save_object(root, "datasets", key, data)
    result = _route(create_app(root), "/api/check")()
    assert "no-such-codelist" in result["build_error"].lower().replace("_", "-")
    assert result["xsd"] is None


def test_schema_enums_come_from_core():
    enums = _route(create_app(None), "/api/schema/enums")()
    assert enums["standard_names"] == list(ct.STANDARD_NAMES)
    assert enums["item_group_classes"] == list(ct.ITEM_GROUP_CLASSES)
    # The editor's selects for these were hard-coded JS lists that drifted from the XSD.
    assert enums["origin_types"] == list(ct.ORIGIN_TYPES)
    assert enums["standard_statuses"] == list(ct.STANDARD_STATUSES)
    assert enums["data_types"] == list(ct.DEFINE_DATA_TYPES)
    assert enums["method_types"] == list(ct.DEFINE_METHOD_TYPES)


def test_check_names_the_variable_a_dataset_finding_is_about(tmp_path):
    root = tmp_path / "tree"
    import_define_xml(ADAM, root)
    key = tree.list_items(root, "datasets")[0]["key"]
    data = tree.read_object(root, "datasets", key)
    var = data["variables"][0]
    var["type"] = "float"
    var.pop("significant_digits", None)
    tree.save_object(root, "datasets", key, data)
    findings = _route(create_app(root), "/api/check")()["findings"]
    (f,) = [
        f for f in findings if f["rule"] == "significant-digits" and f.get("key") == key
    ]
    assert f["variable"] == var["name"]
    # A finding about the dataset itself names none.
    assert all("variable" not in f for f in findings if f["rule"] == "submission-keys")
