"""On GitHub, every failure also becomes an annotation: readable without the log, which
needs a login. All phases, and crashed pytest-xdist workers, which have none."""

import os

import pytest


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    on_github = os.environ.get("GITHUB_ACTIONS") == "true"
    if not (on_github and report.failed) or "PYTEST_XDIST_WORKER" in os.environ:
        return
    text = f"{report.nodeid} ({report.when})\n{report.longreprtext[-3000:]}"
    for char, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
        text = text.replace(char, code)
    # a Windows runner's cp1252 stdout can't hold every character; an error here ends the run
    text = text.encode("ascii", "backslashreplace").decode("ascii")
    print(f"\n::error title=pytest::{text}", flush=True)
