"""XSD validation of a built define.xml against the vendored Define-XML 2.1 / ARM 1.0
schemas (`define-xml/schema/`, the same `arm1-0-0.xsd` entry point the round-trip tests
validate against - it imports define2-1-0.xsd and ODM 1.3.2).

The schemas are not shipped inside the `defineyaml` wheel (they live in the repository's
`define-xml/` part), so `schema_path()` looks, in order, at `$DEFINEYAML_SCHEMA_DIR`, a
`schema/` folder inside this package (for a build that vendors one), and the repository
checkout this package was installed from (an editable/workspace install). When none is
found, callers get `None` and must say validation didn't run - never report "valid".
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

_ENTRY = Path("cdisc-arm-1.0") / "arm1-0-0.xsd"
_compiled: dict[Path, etree.XMLSchema] = {}


@dataclass
class XsdError:
    line: int
    message: str
    # The nearest enclosing element with an OID (e.g. 'ItemGroupDef OID="IG.ADSL"'),
    # so a reader can find the object without counting lines in generated XML.
    context: str | None


def schema_path() -> Path | None:
    candidates = []
    if env := os.environ.get("DEFINEYAML_SCHEMA_DIR"):
        candidates.append(Path(env))
    here = Path(__file__).resolve().parent
    candidates.append(here / "schema")
    # src/defineyaml/xsd.py -> repo root is parents[3] in the workspace layout.
    if len(here.parents) > 2:
        candidates.append(here.parents[2] / "define-xml" / "schema")
    for base in candidates:
        if (base / _ENTRY).is_file():
            return base / _ENTRY
    return None


def _schema(path: Path) -> etree.XMLSchema:
    if path not in _compiled:
        _compiled[path] = etree.XMLSchema(etree.parse(str(path)))
    return _compiled[path]


def _context(element: etree._Element | None) -> str | None:
    while element is not None:
        if isinstance(element.tag, str):
            ident = element.get("OID") or element.get("ID")
            if ident:
                return f'{etree.QName(element).localname} OID="{ident}"'
        element = element.getparent()
    return None


def validate_bytes(xml: bytes) -> list[XsdError] | None:
    """Schema errors for a serialized define.xml, `[]` when valid, or `None` when no
    schema could be found (validation did not run)."""
    path = schema_path()
    if path is None:
        return None
    # Re-parse the serialized bytes so every element has a sourceline to report.
    doc = etree.fromstring(xml)
    schema = _schema(path)
    if schema.validate(doc):
        return []
    by_line: dict[int, etree._Element] = {}
    for element in doc.iter():
        if element.sourceline is not None:
            by_line.setdefault(element.sourceline, element)
    return [
        XsdError(e.line, e.message, _context(by_line.get(e.line)))
        for e in schema.error_log
    ]
