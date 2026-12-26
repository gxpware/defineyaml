"""Shared UAT harness for the defineyaml web editor: fixture, server, browser, case runner.

Each suite gets a fresh copy of the example tree, the cl-dsb CT/IG fixture folder (plus
paired TEST/TESTCD codelists), an isolated HOME, and its own `define edit` server, killed
by process group at the end (never pkill - the pattern matches the calling shell).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import time
import traceback
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# A system Chromium by default (no browser download); UAT_CHROMIUM="" uses Playwright's own.
CHROMIUM = os.environ.get("UAT_CHROMIUM", "/usr/bin/chromium") or None
SD = "SDTM CT 2026-03-27"


class Fail(AssertionError):
    pass


def expect(cond, msg):
    if not cond:
        raise Fail(msg)


def _ct_pair(cd_code, cd_val, cd_name, t_code, t_val, t_name, terms):
    rows = [
        f'"{cd_code}","","Yes","{cd_name}","{cd_val}","{cd_name}","x","{cd_name} Terminology","{SD}"'
    ]
    rows += [
        f'"{c}","{cd_code}","","{cd_name}","{sub}","{syn}","x","{pt}","{SD}"'
        for c, sub, syn, pt in terms
    ]
    rows.append(
        f'"{t_code}","","Yes","{t_name}","{t_val}","{t_name}","x","{t_name} Terminology","{SD}"'
    )
    rows += [
        f'"{c}","{t_code}","","{t_name}","{syn}","{syn}","x","{pt}","{SD}"'
        for c, sub, syn, pt in terms
    ]
    return rows


def build_fixture(work: Path) -> dict:
    tree, ct, home = work / "tree", work / "cl-dsb", work / "home"
    for d in (tree, ct, home):
        shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(REPO / "defineyaml/examples/define", tree)
    shutil.copytree(REPO / "defineyaml-editor/tests/fixtures/cl-dsb", ct)
    home.mkdir(parents=True)
    (tree / "codelists/trt01pn.yaml").write_text(
        'name: "TRT01PN"\nlabel: Planned Treatment (N)\ntype: integer\nis_non_standard: true\nterms:\n'
        '- code: "1"\n  decode: Placebo\n- code: "2"\n  decode: Drug X 10 mg\n'
    )
    (tree / "codelists/trt01p.yaml").write_text(
        'name: "TRT01P"\nlabel: Planned Treatment\nis_non_standard: true\nterms:\n'
        '- code: "Drug X 10 mg"\n- code: "Placebo"\n'
    )
    rows = []
    rows += _ct_pair(
        "C65047",
        "LBTESTCD",
        "Laboratory Test Code",
        "C67154",
        "LBTEST",
        "Laboratory Test Name",
        [
            ("C64431", "ALB", "Albumin", "Albumin Measurement"),
            (
                "C64433",
                "ALT",
                "Alanine Aminotransferase",
                "Alanine Aminotransferase Measurement",
            ),
            ("C105585", "GLUC", "Glucose", "Glucose Measurement"),
        ],
    )
    rows += _ct_pair(
        "C66741",
        "VSTESTCD",
        "Vital Signs Test Code",
        "C67153",
        "VSTEST",
        "Vital Signs Test Name",
        [
            (
                "C25298",
                "SYSBP",
                "Systolic Blood Pressure",
                "Systolic Blood Pressure Measurement",
            ),
            (
                "C25299",
                "DIABP",
                "Diastolic Blood Pressure",
                "Diastolic Blood Pressure Measurement",
            ),
        ],
    )
    rows += _ct_pair(
        "C71153",
        "EGTESTCD",
        "ECG Test Code",
        "C71152",
        "EGTEST",
        "ECG Test Name",
        [
            ("C117890", "PRAG", "PR Interval, Aggregate", "PR Interval, Aggregate"),
            (
                "C117891",
                "QTAG",
                "QT Interval, Aggregate",
                "QT Interval Aggregate Measurement",
            ),
        ],
    )
    csv = ct / "terminology/sdtm/SDTM_CT_2026-03-27.csv"
    csv.write_text(csv.read_text().rstrip("\n") + "\n" + "\n".join(rows) + "\n")
    return {"tree": tree, "ct": ct, "home": home}


class Server:
    def __init__(self, work: Path, home: Path, port: int, source: Path | None):
        self.base = f"http://127.0.0.1:{port}"
        # No tree -> a missing --source, which starts on the same launcher a bare
        # `define` shows (bare `define` can't take --port and always opens a browser).
        src = source if source is not None else work / "no-tree-here"
        args = [
            "uv",
            "run",
            "define",
            "edit",
            "--source",
            str(src),
            "--port",
            str(port),
            "--no-open",
        ]
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        self.log = work / f"server-{port}.log"
        self._log = self.log.open("w")
        self.proc = subprocess.Popen(
            args,
            cwd=REPO,
            env={**env, "HOME": str(home)},
            stdout=self._log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        # The link with this run's secret signs a client in: urllib here, a browser
        # context in sign_in().
        self.http = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar())
        )
        for _ in range(80):
            found = re.search(r"open (http\S+)", self.log.read_text())
            if found:
                self.link = found[1]
                self.http.open(self.link, timeout=90).close()
                return
            if self.proc.poll() is not None:
                break
            time.sleep(0.4)
        raise RuntimeError(f"server didn't start: {self.log.read_text()[-2000:]}")

    def sign_in(self, context):
        context.request.get(self.link)

    def get(self, path, raw=False):
        with self.http.open(self.base + path, timeout=90) as r:
            body = r.read().decode()
        return body if raw else json.loads(body)

    def status_of(self, path):
        try:
            with self.http.open(self.base + path, timeout=90) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def stop(self):
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(timeout=15)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            os.killpg(self.proc.pid, signal.SIGKILL)
        finally:
            self._log.close()


class Suite:
    """One area of the editor: fixture + server + page, and a case runner."""

    def __init__(
        self,
        name: str,
        out: Path,
        browser,
        port: int,
        launcher: bool = False,
        viewport=(1400, 950),
    ):
        self.name, self.out = name, out / name
        self.out.mkdir(parents=True, exist_ok=True)
        self.fx = build_fixture(self.out)
        self.tree = self.fx["tree"]
        self.srv = Server(
            self.out, self.fx["home"], port, None if launcher else self.tree
        )
        self.base = self.srv.base
        self.ctx = browser.new_context(
            viewport={"width": viewport[0], "height": viewport[1]}
        )
        self.srv.sign_in(self.ctx)
        self.pg = self.ctx.new_page()
        self.results: list[dict] = []
        self.console: list[str] = []
        self._hook(self.pg)

    def _hook(self, page):
        page.on(
            "pageerror", lambda e: self.console.append(f"[{self.name}] pageerror: {e}")
        )
        page.on(
            "console",
            lambda m: (
                m.type == "error"
                and self.console.append(f"[{self.name}] console: {m.text}")
            ),
        )
        page.on(
            "response",
            lambda r: (
                r.status >= 400
                and self.console.append(
                    f"[{self.name}] HTTP {r.status} {r.request.method} {r.url.replace(self.base, '')}"
                )
            ),
        )
        page.on(
            "dialog",
            lambda d: (
                self.console.append(
                    f"[{self.name}] native dialog: {d.type} {d.message}"
                ),
                d.accept(),
            ),
        )

    # ------------------------------------------------------------- navigation
    def go(self, hash_: str = "", wait=1300):
        """A real page load onto #/hash. Unsaved state left behind is logged (the
        beforeunload prompt is auto-accepted) - a case meant to test the guard uses
        in-app navigation instead."""
        if self.pg.url.startswith(self.base) and self.dirty():
            self.note_dirty = f"left with unsaved changes: {self.pg.url}"
        self.pg.goto("about:blank")
        self.pg.goto(f"{self.base}/#/{hash_}")
        self.pg.wait_for_timeout(wait)

    def open(self, kind, key, wait=1300):
        self.go(f"{kind}/{key}", wait)

    def dirty(self) -> bool:
        try:
            return bool(
                self.pg.locator("#dirty-indicator").inner_text(timeout=500).strip()
            )
        except Exception:  # noqa: BLE001 - no editor on screen
            return False

    def save(self, wait=1600):
        self.pg.keyboard.press("Control+s")
        self.pg.wait_for_timeout(wait)

    def status(self) -> str:
        return self.pg.locator("#status-bar").inner_text()

    def modal(self):
        return self.pg.locator(".modal-overlay").last

    def has_modal(self) -> bool:
        return self.pg.locator(".modal-overlay").count() > 0

    def modal_click(self, text, wait=900):
        self.modal().locator(f"button:has-text('{text}')").last.click()
        self.pg.wait_for_timeout(wait)

    def answer(self, text, ok=None, wait=1200):
        """Fill the in-page prompt (smallDialog) and submit it."""
        inp = self.modal().locator("input.dialog-input")
        inp.fill(text)
        if ok:
            self.modal_click(ok, wait)
        else:
            inp.press("Enter")
            self.pg.wait_for_timeout(wait)

    def row_state(self, locator):
        """'error' / 'warn' / '' for the validation state of the row holding `locator`."""
        return locator.evaluate(
            "e => { const r = e.closest('.has-error, .has-warn'); "
            "return r ? (r.classList.contains('has-error') ? 'error' : 'warn') : ''; }"
        )

    def discard(self):
        if self.has_modal() and "Unsaved changes" in self.modal().inner_text():
            self.modal_click("Discard changes")
            return True
        return False

    def field(self, label):
        """The control of a form field row by its exact label."""
        return (
            self.pg.locator(f".field-row:has(> label:text-is('{label}'))")
            .first.locator("input, select, textarea")
            .first
        )

    def col(self, key):
        return self.pg.locator(f".table-list td[data-col='{key}'] input")

    def col_values(self, key):
        return [x.input_value() for x in self.col(key).all()]

    def sidebar_item(self, kind, key):
        return self.pg.locator(
            f"#sidebar-tree button.kind-item[data-kind='{kind}'][data-key='{key}']"
        )

    def file(self, rel) -> str:
        return (self.tree / rel).read_text()

    # ------------------------------------------------------------- cases
    def case(self, cid, title, req=""):
        def deco(fn):
            ev: list[str] = []
            self.note_dirty = None
            n_console = len(self.console)
            try:
                fn(ev)
                status = "PASS"
            except Fail as e:
                status = "FAIL"
                ev.append(f"FAILED: {e}")
            except Exception as e:  # noqa: BLE001 - harness/product error: record, continue
                status = "ERROR"
                ev.append(f"{type(e).__name__}: {str(e).splitlines()[0][:300]}")
                ev.append(traceback.format_exc(limit=4)[-900:])
            new_console = self.console[n_console:]
            if new_console:
                ev.append(f"console: {new_console}")
            if self.note_dirty:
                ev.append(self.note_dirty)
            shot = self.out / f"{cid}.png"
            try:
                self.pg.screenshot(path=str(shot), full_page=False)
            except Exception:  # noqa: BLE001 - screenshot is best-effort
                shot = None
            self.results.append(
                {
                    "suite": self.name,
                    "id": cid,
                    "title": title,
                    "req": req,
                    "status": status,
                    "evidence": ev,
                    "shot": str(shot) if shot else None,
                }
            )
            print(f"{status:5} {cid} {title}", flush=True)
            if status != "PASS":
                for line in ev:
                    print(
                        "       " + str(line)[:600].replace("\n", "\n       "),
                        flush=True,
                    )
            # Leave no modal/dirty state for the next case.
            try:
                for _ in range(4):
                    if not self.has_modal():
                        break
                    self.pg.keyboard.press("Escape")
                    self.pg.wait_for_timeout(250)
            except Exception:  # noqa: BLE001, S110 - best-effort tidy-up between cases
                pass
            return fn

        return deco

    def close(self):
        self.ctx.close()
        self.srv.stop()
