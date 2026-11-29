"""Run the editor UAT: run_all.py <outdir> [suite ...]

Writes <outdir>/results.json, <outdir>/report.md and per-case screenshots. Naming suites
re-runs just those and merges them into an existing results.json. See README.md.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from lib import CHROMIUM, Suite
from make_report import AREAS, write_report

ALL = list(AREAS)


def main(out: Path, names: list[str]) -> int:
    unknown = [n for n in names if n not in ALL]
    if unknown:
        print(f"unknown suite(s): {unknown}; choose from {ALL}")
        return 2
    names = names or ALL
    out.mkdir(parents=True, exist_ok=True)
    results, console = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROMIUM)
        for name in names:
            mod = importlib.import_module(name)
            print(f"\n=== {name}", flush=True)
            s = Suite(
                name,
                out,
                browser,
                8810 + ALL.index(name),
                launcher=getattr(mod, "LAUNCHER", False),
            )
            try:
                mod.run(s)
            finally:
                s.close()
            results += s.results
            console += s.console
        browser.close()

    prev = out / "results.json"
    partial = len(names) < len(ALL)
    if prev.exists() and partial:  # merge a partial re-run into the earlier results
        old = json.loads(prev.read_text())
        keep = [r for r in old["results"] if r["suite"] not in names]
        results = sorted(keep + results, key=lambda r: (ALL.index(r["suite"]), r["id"]))
        console = [
            c for c in old["console"] if not any(f"[{n}]" in c for n in names)
        ] + console
    prev.write_text(json.dumps({"results": results, "console": console}, indent=2))
    tot = write_report(out)
    print(f"\nsummary: {tot} - {out / 'report.md'}")
    return 0 if tot["FAIL"] == tot["ERROR"] == 0 else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:]))
