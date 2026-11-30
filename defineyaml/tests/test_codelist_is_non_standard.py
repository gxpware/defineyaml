"""Codelist `is_non_standard:` (def:IsNonStandard), formerly codelist-level `extended:`
(models/codelist.py CODELIST_LEGACY_KEYS): the old key still loads, `fmt` and editor
saves rewrite it in place, and term-level `extended:` (def:ExtendedValue) is untouched.
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest
from lxml import etree
from pydantic import ValidationError

from defineyaml import tree
from defineyaml.fmt import format_text
from defineyaml.models import parse_codelist
from defineyaml.xml_emit import render_xml_bytes

EXAMPLE = Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"

OLD = dedent(
    """\
    name: "SPONSOR"
    label: Sponsor list
    type: text
    extended: true  # sponsor-defined
    terms:
    - code: "A"
      extended: true
    """
)


def test_old_key_loads_as_is_non_standard_and_term_flag_stays():
    cl = parse_codelist(
        {"name": "X", "extended": True, "terms": [{"code": "A", "extended": True}]}
    )
    assert cl.is_non_standard is True
    assert cl.terms[0].extended is True
    ext = parse_codelist(
        {"name": "M", "extended": True, "external": {"dictionary": "D", "version": "1"}}
    )
    assert ext.is_non_standard is True


def test_both_spellings_is_an_error():
    with pytest.raises(ValidationError, match="old spelling of is_non_standard"):
        parse_codelist(
            {"name": "X", "extended": True, "is_non_standard": True, "terms": []}
        )


def test_fmt_renames_in_place_keeping_the_comment():
    out = format_text(OLD, parse_codelist)
    assert "is_non_standard: true  # sponsor-defined\n" in out
    assert out.index("type:") < out.index("is_non_standard:") < out.index("terms:")
    assert "\n  extended: true\n" in out  # the term's flag
    assert "\nextended:" not in out


def test_editor_read_and_save_use_the_new_key(tmp_path: Path):
    (tmp_path / "codelists").mkdir()
    path = tmp_path / "codelists" / "sponsor.yaml"
    path.write_text(OLD)
    data = tree.read_object(tmp_path, "codelists", "sponsor")
    assert data["is_non_standard"] is True and "extended" not in data
    tree.save_object(tmp_path, "codelists", "sponsor", data)
    text = path.read_text()
    assert "is_non_standard: true  # sponsor-defined\n" in text
    assert text.index("type:") < text.index("is_non_standard:")


def test_emits_is_non_standard():
    xml = etree.fromstring(render_xml_bytes(EXAMPLE))
    d = "http://www.cdisc.org/ns/def/v2.1"
    flagged = {
        el.get("OID")
        for el in xml.iter("{http://www.cdisc.org/ns/odm/v1.3}CodeList")
        if el.get(f"{{{d}}}IsNonStandard") == "Yes"
    }
    assert "CL.TREATMENT" in flagged and "CL.NY" not in flagged
