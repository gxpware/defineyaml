"""Check (lint + build + XSD), define.xml export and define.html preview. No GUI;
all of these read the saved files.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from defineyaml import html_render, xsd
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml.linker import LinkError
from defineyaml.lint import run_lint
from defineyaml.xml_emit import render_xml_bytes, write_define_xml
from defineyaml_editor import preferences
from defineyaml_editor.findings import finding_dict

# Everything a build of a broken tree is known to raise.
BUILD_ERRORS = (LinkError, ValueError, *LOAD_ERRORS)


@dataclass(frozen=True)
class Finding:
    severity: str  # error | warning | info
    rule: str
    message: str
    kind: str = ""
    key: str = ""
    variable: str = ""


@dataclass(frozen=True)
class CheckResult:
    findings: tuple[Finding, ...]
    xsd_ran: bool


def check_tree(root: Path) -> CheckResult:
    datasets: dict[str, object] = {}
    findings = [Finding(**finding_dict(root, f, datasets)) for f in run_lint(root)]
    xsd_ran = False
    try:
        data = render_xml_bytes(root)
    except BUILD_ERRORS as exc:
        findings.insert(0, Finding("error", "build", str(exc)))
    else:
        errors = xsd.validate_bytes(data)
        xsd_ran = errors is not None
        for e in errors or []:
            context = f" [{e.context}]" if e.context else ""
            message = f"line {e.line}: {e.message}{context}"
            findings.append(Finding("error", "xsd", message))
    order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: order.get(f.severity, 3))
    return CheckResult(tuple(findings), xsd_ran)


def export_xml(root: Path, output: Path) -> None:
    write_define_xml(root, output)


def preview_html(root: Path, directory: Path | None = None) -> Path:
    """define.html in a private temporary folder, for the system browser."""
    directory = directory or Path(tempfile.mkdtemp(prefix="defineyaml-"))
    out = directory / "define.html"
    out.write_bytes(html_render.render_html(root, preferences.get()["stylesheet"]))
    return out
