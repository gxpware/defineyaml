"""<outdir>/results.json -> <outdir>/report.md. Usage: make_report.py <outdir>

run_all.py calls this itself; run it by hand to rebuild a report from an earlier run.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

AREAS = {
    "s01_launcher": "Launcher & tree switching",
    "s02_navigation": "Navigation & editing basics",
    "s03_save": "Save fidelity & validation",
    "s04_datasets": "Datasets",
    "s05_variables": "Variables",
    "s06_codelists": "Codelists",
    "s07_linked": "Linked codelists, sorting, auto-rank",
    "s08_methods_comments": "Methods & comments",
    "s09_where_valuelists": "Where clauses & value lists",
    "s10_arm": "Analysis results (ARM)",
    "s11_rename": "Rename & duplicate",
    "s12_check_render": "Check, define.xml/html, usages",
    "s13_standards": "Standards & scaffolding",
    "s14_ct_browser": "Standards & CT browser window",
    "s15_versioning": "Version control",
}


def write_report(out: Path) -> dict:
    data = json.loads((out / "results.json").read_text())
    res = data["results"]
    tot = {s: sum(r["status"] == s for r in res) for s in ("PASS", "FAIL", "ERROR")}
    lines = [
        "# DefineYAML editor - UAT run\n",
        (
            "Headless Chromium driving `define edit` on a fresh copy of `defineyaml/examples/define` "
            "per area (plus the `cl-dsb` CT/IG fixture with LB/VS/EG TEST/TESTCD pairs and a sponsor "
            "TRT01P/TRT01PN pair), isolated HOME. Each case acts through the UI and checks the files "
            "on disk and/or the built define.xml.\n"
        ),
        f"**{len(res)} cases: {tot['PASS']} pass, {tot['FAIL']} fail, {tot['ERROR']} error.**\n",
        "| Area | Cases | Pass | Not pass |",
        "|---|---:|---:|---:|",
    ]
    for key, name in AREAS.items():
        rs = [r for r in res if r["suite"] == key]
        if rs:
            ok = sum(r["status"] == "PASS" for r in rs)
            lines.append(f"| {name} | {len(rs)} | {ok} | {len(rs) - ok} |")
    for key, name in AREAS.items():
        rs = [r for r in res if r["suite"] == key]
        if not rs:
            continue
        lines += [
            f"\n## {name}\n",
            "| ID | Case | Result | Evidence |",
            "|---|---|---|---|",
        ]
        for r in rs:
            ev = "; ".join(
                e.replace("|", "\\|").replace("\n", " ")
                for e in r["evidence"]
                if not e.startswith("Traceback")
            )[:300]
            mark = "✅" if r["status"] == "PASS" else f"❌ {r['status']}"
            lines.append(f"| {r['id']} | {r['title']} | {mark} | {ev} |")
    lines.append("\n## Console / HTTP errors\n")
    seen: dict[str, int] = {}
    for c in data["console"]:
        # The harness reloads past intentionally-dirty pages; that prompt isn't an error.
        if "native dialog: beforeunload" not in c:
            seen[c] = seen.get(c, 0) + 1
    lines += [f"- {c} ×{n}" for c, n in seen.items()] or ["- none"]
    lines.append(
        "\nCases that test a rejection (invalid save, taken name, broken reference) "
        "produce expected 4xx responses here."
    )
    (out / "report.md").write_text("\n".join(lines) + "\n")
    return tot


if __name__ == "__main__":
    print(write_report(Path(sys.argv[1])))
