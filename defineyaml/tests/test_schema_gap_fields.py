"""Schema-allowed content neither bundled CDISC example uses, so the import->build gate
never exercised it: several def:Origin per ItemDef, MetaDataVersion/@def:CommentOID,
CodeListItem/EnumeratedItem Description, ODM/@def:Context="Other", and an
ItemGroupDef/@SASDatasetName that differs from Name. Each is set on a tree, built,
validated against the XSD, imported back and compared.
"""

from __future__ import annotations

from pathlib import Path

from lxml import etree

from defineyaml import tree
from defineyaml.xml_emit import DEF_NS, ODM_NS, write_define_xml
from defineyaml.xml_import import import_define_xml

ROOT = Path(__file__).resolve().parents[2]
ADAM = ROOT / "define-xml" / "examples" / "adam.xml"
SCHEMA = etree.XMLSchema(
    etree.parse(str(ROOT / "define-xml" / "schema" / "cdisc-arm-1.0" / "arm1-0-0.xsd"))
)
_NS = {"odm": ODM_NS, "def": DEF_NS}


def _first_enumerated_codelist(root: Path) -> str:
    for item in tree.list_items(root, "codelists"):
        data = tree.read_object(root, "codelists", item["key"])
        if "external" not in data and data.get("terms"):
            return item["key"]
    raise AssertionError("no enumerated codelist in the fixture")


def test_schema_gap_fields_build_valid_and_round_trip(tmp_path, imported_example):
    src = tmp_path / "src"
    imported_example("adam", src)

    study = tree.read_object(src, "study", "study")
    study["odm"]["context"] = "Other"
    comment_key = tree.list_items(src, "comments")[0]["key"]
    study["metadata_version"]["comment"] = comment_key
    tree.save_object(src, "study", "study", study)

    ds_key = "adsl"
    ds = tree.read_object(src, "datasets", ds_key)
    ds["sas_dataset_name"] = "ADSLX"
    var = ds["variables"][0]
    var["origin"] = [
        {"type": "Collected", "data_source": "Investigator"},
        {"type": "Derived", "description": "Imputed when not collected"},
    ]
    tree.save_object(src, "datasets", ds_key, ds)

    cl_key = _first_enumerated_codelist(src)
    cl = tree.read_object(src, "codelists", cl_key)
    cl["terms"][0]["description"] = "What this value means."
    tree.save_object(src, "codelists", cl_key, cl)

    out = tmp_path / "define.xml"
    write_define_xml(src, out)
    doc = etree.parse(str(out))
    assert SCHEMA.validate(doc), SCHEMA.error_log
    odm = doc.getroot()
    assert odm.get(f"{{{DEF_NS}}}Context") == "Other"
    adsl = odm.find(".//odm:ItemGroupDef[@Name='ADSL']", _NS)
    assert adsl.get("SASDatasetName") == "ADSLX"

    back = tmp_path / "back"
    import_define_xml(out, back)
    study_back = tree.read_object(back, "study", "study")
    assert study_back["odm"]["context"] == "Other"
    assert study_back["metadata_version"]["comment"]
    ds_back = tree.read_object(back, "datasets", ds_key)
    assert ds_back["sas_dataset_name"] == "ADSLX"
    origins = ds_back["variables"][0]["origin"]
    assert [o["type"] for o in origins] == ["Collected", "Derived"]
    assert origins[1]["description"] == "Imputed when not collected"
    cl_back = tree.read_object(back, "codelists", cl_key)
    assert cl_back["terms"][0]["description"] == "What this value means."


def test_single_origin_stays_a_mapping_on_import(tmp_path, imported_example):
    dest = tmp_path / "tree"
    imported_example("adam", dest)
    ds = tree.read_object(dest, "datasets", "adsl")
    assert all(
        not isinstance(v.get("origin"), list) for v in ds["variables"]
    )  # one origin per ItemDef in the fixture -> unchanged shape
