"""End-to-end check of a built `define` binary: python packaging/smoke_test.py dist/define

`--help` passes on a binary with missing data files or lazily imported modules. This
imports and rebuilds a CDISC example, then serves it and fetches the pages that need the
bundled static assets, the XSLT and uvicorn's backends. Standard library only.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STARTUP_SECONDS = 60


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def wait_until_up(url: str, server: subprocess.Popen) -> None:
    deadline = time.monotonic() + STARTUP_SECONDS
    while time.monotonic() < deadline:
        if server.poll() is not None:
            sys.exit(f"define edit exited with {server.returncode}")
        try:
            fetch(url)
        except urllib.error.HTTPError:
            raise
        except OSError:
            time.sleep(0.5)
        else:
            return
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

        port = free_port()
        base = f"http://127.0.0.1:{port}"
        args = ["edit", "--source", str(tree), "--port", str(port), "--no-open"]
        server = subprocess.Popen([binary, *args])
        try:
            wait_until_up(f"{base}/", server)
            for path, expected in {
                "/": b"<html",
                "/static/app/boot.js": b"function",
                "/api/render/html": b"<html",
                "/api/render/xml": b"<ItemGroupDef",
            }.items():
                if expected not in fetch(base + path):
                    sys.exit(f"{path}: {expected!r} not in the response")
                print("ok", path, flush=True)
        finally:
            server.terminate()
            server.wait(timeout=30)


if __name__ == "__main__":
    main()
