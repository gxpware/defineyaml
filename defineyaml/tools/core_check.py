"""Check a define.xml with the CDISC rules engine (CORE).

Run the engine's rules on a study's data and its define.xml (about a minute):

    uv run python defineyaml/tools/core_check.py --engine ~/cdisc-rules-engine \\
        --standard sdtmig --version 3-4 --data sdtm/ define.xml

Or compare what the engine's own Define-XML reader finds in two files, say an original
and its import + build (seconds, no data; exit 1 if they differ):

    uv run python defineyaml/tools/core_check.py --engine ~/cdisc-rules-engine \\
        original.xml rebuilt.xml

Reports aren't compared: hardly any rule looks at define.xml, so a damaged one gives the
same report. What the engine covers: define-xml/DEFINEXML.md §4. It runs offline, on its
bundled rules, and needs its own environment (<engine>/venv or .venv).

Two workarounds, neither touching the engine or your files:
- its reader (odmlib 0.1.4) accepts DefineVersion 2.1.0 but no later 2.1.n, so it gets a
  temporary copy saying 2.1.0;
- it wants a CDISC Library key or another URL even when it uses only its cache.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_VERSION = re.compile(rb'(DefineVersion=["\'])2\.1\.\d+')
_NOWHERE = "http://127.0.0.1:9"  # nothing listens there: no request leaves the machine
# Runs in the engine's environment. Callables (value-level filters) can't be compared;
# OrderNumber is left out because build numbers items 1..n whatever the source had.
_READER = """
import json, sys
from cdisc_rules_engine.services import logger
from cdisc_rules_engine.services.define_xml.define_xml_reader_factory import (
    DefineXMLReaderFactory,
)
logger.disabled = True
def plain(row):
    return {k: v for k, v in row.items() if not callable(v) and "order_number" not in k}
reader, found = DefineXMLReaderFactory.from_filename(sys.argv[1]), {}
for ds in reader.read():
    name, domain = ds["define_dataset_name"], ds["define_dataset_domain"]
    found[name] = {
        "dataset": ds,
        "keys": reader.get_dataset_key_sequence(name),
        "variables": [plain(v) for v in
            reader.extract_variables_metadata(domain_name=domain, name=name)],
        "values": [plain(v) for v in
            reader.extract_value_level_metadata(domain_name=domain)],
    }
json.dump(found, open(sys.argv[2], "w", encoding="utf-8"), default=str)
"""


def _python(engine: Path) -> Path:
    for venv in ("venv", ".venv"):
        for python in ("bin/python", "Scripts/python.exe"):
            if (engine / venv / python).is_file():
                return engine / venv / python
    sys.exit(f"no venv/ or .venv/ in {engine} - set the engine up first")


def _engine(engine: Path, define: Path, arguments: list, output: Path) -> dict:
    """Run the engine's python with `arguments`; the JSON it wrote to `output`."""
    env = {
        **os.environ,
        "CDISC_LIBRARY_API_URL": _NOWHERE,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(engine),
    }
    done = subprocess.run(  # noqa: S603 - the user's own engine checkout
        [_python(engine), *arguments],
        cwd=engine,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode or not output.is_file():
        sys.exit(f"{define}: the engine failed\n{(done.stdout + done.stderr)[-3000:]}")
    return json.loads(output.read_text(encoding="utf-8"))


def _copy(define: Path, work: Path) -> Path:
    work.mkdir()
    copy = work / "define.xml"
    copy.write_bytes(_VERSION.sub(rb"\g<1>2.1.0", define.read_bytes()))
    return copy


def run_rules(define: Path, args: argparse.Namespace, work: Path) -> dict:
    """The engine's JSON report for one define.xml and its data."""
    command = [
        *("core.py", "validate", "-s", args.standard, "-v", args.version),
        *("-d", args.data.resolve(), "-dxp", _copy(define, work)),
        *("-of", "JSON", "-o", work / "report", "-p", "disabled", "-l", "error"),
        *("-ps", str(max(1, min(8, (os.cpu_count() or 2) // 2)))),
    ]
    return _engine(args.engine, define, command, work / "report.json")


def read_define(define: Path, engine: Path, work: Path) -> dict:
    """Datasets, keys, variables and values as the engine's reader sees them."""
    copy, output = _copy(define, work), work / "read.json"
    return _engine(engine, define, ["-c", _READER, copy, output], output)


def _summary(define: Path, report: dict) -> None:
    status = Counter(rule["status"] for rule in report["Rules_Report"])
    counts = ", ".join(f"{n} {name.lower()}" for name, n in status.most_common())
    print(f"{define}: {len(report['Rules_Report'])} rules ({counts or 'none ran'})")
    for issue in report["Issue_Summary"]:
        print(
            f"  {issue['core_id']} {issue['dataset']} x{issue['issues']}: "
            f"{issue['message']}"
        )


def differences(first, second, where: str = "") -> list[str]:
    if isinstance(first, dict) and isinstance(second, dict):
        pairs = [(k, first.get(k), second.get(k)) for k in {**first, **second}]
    elif (
        isinstance(first, list)
        and isinstance(second, list)
        and len(first) == len(second)
    ):
        pairs = [
            (_row_name(x, i), x, y)
            for i, (x, y) in enumerate(zip(first, second, strict=True))
        ]
    else:
        same = first == second
        return [] if same else [f"{where}: {str(first)[:200]} != {str(second)[:200]}"]
    return [d for k, x, y in pairs for d in differences(x, y, f"{where}/{k}")]


def _row_name(row: object, index: int) -> str:
    name = row.get("define_variable_name") if isinstance(row, dict) else None
    return str(name or index)


def _compare(args: argparse.Namespace, tmp: str) -> int:
    with ThreadPoolExecutor() as threads:
        jobs = [
            threads.submit(read_define, define, args.engine, Path(tmp, str(i)))
            for i, define in enumerate(args.define)
        ]
        first, second = (job.result() for job in jobs)
    found = differences(first, second)
    print(*found[:50], sep="\n", end="\n" if found else "")
    counts = ", ".join(
        f"{sum(len(ds[part]) for ds in first.values())} {part}"
        for part in ("variables", "values")
    )
    print(
        f"{len(first)} datasets, {counts}: "
        + (f"{len(found)} differences" if found else "the reader sees no difference")
    )
    return int(bool(found))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("define", type=Path, nargs="+", help="one file, or two to compare")
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--data", type=Path, help="folder of .xpt files (one file only)")
    parser.add_argument("--standard", default="sdtmig")
    parser.add_argument("--version", default="3-4")
    args = parser.parse_args()
    if len(args.define) > 2 or (len(args.define) == 1) != (args.data is not None):
        parser.error("give one define.xml with --data, or two define.xml without it")
    args.engine = args.engine.expanduser().resolve()

    with tempfile.TemporaryDirectory() as tmp:
        if len(args.define) == 2:
            return _compare(args, tmp)
        report = run_rules(args.define[0], args, Path(tmp, "0"))
    _summary(args.define[0], report)
    if not report["Rules_Report"]:
        print("no rule ran: the engine has none for this standard and version")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
