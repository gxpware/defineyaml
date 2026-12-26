"""End-to-end check of a built `define` binary: python packaging/smoke_test.py dist/define

`--help` passes on a binary with missing data files or lazily imported modules. This
imports and rebuilds a CDISC example, then serves it and fetches the pages that need the
bundled static assets, the XSLT and uvicorn's backends. Standard library only.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STARTUP_SECONDS = 60


# Keeps the cookie that the printed link sets.
SIGNED_IN = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def fetch(url: str) -> bytes:
    with SIGNED_IN.open(url, timeout=60) as response:
        return response.read()


def printed_link(log: Path, server: subprocess.Popen) -> str:
    deadline = time.monotonic() + STARTUP_SECONDS
    while time.monotonic() < deadline:
        found = re.search(r"open (http://\S+)", log.read_text(encoding="utf-8"))
        if found:
            return found[1]
        if server.poll() is not None:
            sys.exit(f"define edit exited with {server.returncode}: {log.read_text()}")
        time.sleep(0.5)
    sys.exit(f"define edit did not answer within {STARTUP_SECONDS} s")


def main() -> None:
    binary = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tree, xml = Path(tmp) / "define", Path(tmp) / "define.xml"
        example = REPO / "define-xml" / "examples" / "adam.xml"

        def run(*args: str) -> None:
            print("define", *args, flush=True)
            subprocess.run([binary, *args], check=True)

        run("--help")
        run("import", str(example), "--destination", str(tree))
        run("build", "--source", str(tree), "--output", str(xml))
        if b"<ItemGroupDef" not in xml.read_bytes():
            sys.exit("the built define.xml has no datasets")

        log = Path(tmp) / "server.log"
        # the build carries no XSDs; the user can point it at a copy
        schemas = str(REPO / "define-xml" / "schema")
        env = os.environ | {"DEFINEYAML_SCHEMA_DIR": schemas}
        args = ["edit", "--source", str(tree), "--port", "0", "--no-open"]
        with log.open("w", encoding="utf-8") as out:
            server = subprocess.Popen([binary, *args], stdout=out, stderr=out, env=env)
        try:
            link = printed_link(log, server)
            base = link.partition("/?")[0]
            try:
                urllib.request.urlopen(base, timeout=60).close()
            except urllib.error.HTTPError as exc:
                if exc.code != 401:
                    raise
            else:
                sys.exit("the editor answered without its link")
            fetch(link)
            for path, expected in {
                "/": b"<html",
                "/static/app/boot.js": b"function",
                "/api/render/html": b"<html",
                "/api/render/xml": b"<ItemGroupDef",
                "/api/check": b'"xsd":[]',
            }.items():
                if expected not in fetch(base + path):
                    sys.exit(f"{path}: {expected!r} not in the response")
                print("ok", path, flush=True)
        finally:
            server.terminate()
            server.wait(timeout=30)


if __name__ == "__main__":
    main()
