"""Launcher (bare `define`), browse/open, create, import define.xml, Recent, Switch…,
bad --source."""

import shutil

from lib import REPO, Server, expect

LAUNCHER = True


def run(s):
    pg = s.pg
    home = s.fx["home"]
    studies = home / "studies"
    studies.mkdir()
    shutil.copytree(s.tree, studies / "example")

    @s.case("L-01", "With no tree, the editor starts on the launcher", "launcher")
    def _(ev):
        pg.goto(s.base + "/")
        pg.wait_for_timeout(1500)
        title = pg.locator(".setup-title").inner_text()
        ev.append(f"title: {title}")
        expect(title == "Open a define tree", "launcher title")
        expect(s.srv.get("/api/info")["source"] is None, "/api/info source is null")

    @s.case(
        "L-02",
        "Browse to a folder, see it flagged as a define tree, open it",
        "launcher",
    )
    def _(ev):
        pg.locator(".setup-row:has(.setup-row-name:text-is('studies'))").click()
        pg.wait_for_timeout(700)
        row = pg.locator(".setup-row:has(.setup-row-name:text-is('example'))")
        ev.append(f"row: {row.inner_text()}")
        expect("define tree" in row.inner_text().lower(), "tagged as define tree")
        row.click()
        pg.wait_for_timeout(700)
        pg.click("button:has-text('Open this folder')")
        pg.wait_for_timeout(2500)
        head = pg.locator(".sidebar-header-title").inner_text()
        ev.append(f"sidebar header: {head}; tab title: {pg.title()}")
        expect("Example Study" in head, "editor opened on the tree")
        expect("Example Study" in pg.title(), "tab title names the study")

    @s.case("L-03", "Switch… returns to the launcher with Recent and Back", "launcher")
    def _(ev):
        pg.click("button.sidebar-switch")
        pg.wait_for_timeout(1200)
        recent = pg.locator(".setup-recent-row").all_inner_texts()
        ev.append(f"recent: {recent}")
        expect(any("example" in r for r in recent), "recent lists the opened tree")
        expect(
            pg.locator("button.setup-back").count() == 1, "Back to current tree offered"
        )

    @s.case("L-04", "Create a new tree from the launcher", "launcher")
    def _(ev):
        if pg.locator("details.setup-folder:not([open]) > summary").count():
            pg.click("details.setup-folder > summary")
            pg.wait_for_timeout(300)
        # browse to HOME (where the new folder goes)
        if pg.locator(".setup-row.up").count():
            pg.click(".setup-row.up")
            pg.wait_for_timeout(600)
        ev.append(f"location: {pg.locator('.setup-path').inner_text()}")
        s.field("New folder name").fill("newstudy")
        s.field("Study name").fill("UAT-101")
        pg.click("button:has-text('Create & open')")
        pg.wait_for_timeout(2500)
        head = pg.locator(".sidebar-header-title").inner_text()
        ev.append(f"header: {head}")
        created = [p.name for p in home.rglob("study.yaml") if "newstudy" in str(p)]
        ev.append(f"created files: {created}")
        expect("UAT-101" in head, "editor on the new tree")
        bad = [c for c in s.console if "HTTP 404" in c]
        ev.append(f"404s: {bad}")
        expect(not bad, "no failed requests for files a new tree doesn't have yet")
        expect(created, "study.yaml written")

    @s.case(
        "L-05",
        "Recent keeps both trees, most recent first; reopen from Recent",
        "launcher",
    )
    def _(ev):
        pg.click("button.sidebar-switch")
        pg.wait_for_timeout(1200)
        recent = pg.locator(".setup-recent-row").all_inner_texts()
        ev.append(f"recent: {recent}")
        expect(len(recent) >= 2 and "UAT-101" in recent[0], "newest first")
        pg.locator(".setup-recent-row", has_text="example").click()
        pg.wait_for_timeout(2500)
        expect(
            "Example Study" in pg.locator(".sidebar-header-title").inner_text(),
            "reopened",
        )

    @s.case(
        "L-06",
        "Import a define.xml from the launcher; define.xml ↗ renders with its stylesheet",
        "launcher",
    )
    def _(ev):
        pg.click("button.sidebar-switch")
        pg.wait_for_timeout(1200)
        if pg.locator("details.setup-folder:not([open]) > summary").count():
            pg.click("details.setup-folder > summary")
            pg.wait_for_timeout(300)
        box = pg.locator(".setup-create", has=pg.locator("input[type=file]"))
        box.locator("input[type=file]").set_input_files(
            str(REPO / "define-xml" / "examples" / "sdtm.xml")
        )
        box.locator(".field-row:has(> label:text-is('New folder name')) input").fill(
            "imported"
        )
        box.locator("button:has-text('Import & open')").click()
        pg.wait_for_timeout(4000)
        if pg.locator(".setup-report:not([hidden])").count():
            ev.append(f"report: {pg.locator('.setup-report pre').inner_text()[:300]}")
            pg.click(".setup-report button:has-text('Open the tree')")
            pg.wait_for_timeout(2500)
        head = pg.locator(".sidebar-header-title").inner_text()
        written = sorted(p.name for p in (home / "studies" / "imported").iterdir())
        ev.append(f"header: {head}; written: {written}")
        expect("study.yaml" in written and "datasets" in written, "tree written")
        expect(s.srv.get("/api/info")["source"].endswith("imported"), "tree adopted")
        code, _ = s.srv.status_of("/api/render/xml")
        expect(code == 200, "imported tree builds")
        xml = s.srv.get("/api/render/xml", raw=True)
        expect("define2-1.xsl" in xml[:400], "stylesheet PI kept")
        code, _ = s.srv.status_of("/stylesheets/define2-1.xsl")
        ev.append(f"stylesheet status: {code}")
        expect(code == 200, "the PI's stylesheet resolves")
        # Importing again into the now non-empty folder is refused, not cleared.
        pg.click("button.sidebar-switch")
        pg.wait_for_timeout(1200)
        if pg.locator("details.setup-folder:not([open]) > summary").count():
            pg.click("details.setup-folder > summary")
            pg.wait_for_timeout(300)
        box.locator("input[type=file]").set_input_files(
            str(REPO / "define-xml" / "examples" / "sdtm.xml")
        )
        box.locator(".field-row:has(> label:text-is('New folder name')) input").fill(
            "imported"
        )
        box.locator("button:has-text('Import & open')").click()
        pg.wait_for_timeout(1500)
        err = pg.locator(".setup-error").inner_text()
        ev.append(f"second import: {err}")
        expect("already exists" in err, "existing folder refused")

    @s.case(
        "L-07",
        "`define edit --source <missing>` prints a note and starts on the launcher",
        "launcher",
    )
    def _(ev):
        srv = Server(s.out, home, 8899, s.out / "does-not-exist")
        try:
            srv.sign_in(s.ctx)
            pg.goto(srv.base + "/")
            pg.wait_for_timeout(1500)
            t = pg.locator(".setup-title").inner_text()
            ev.append(f"title: {t}; log tail: {srv.log.read_text()[-300:]!r}")
            expect(t == "Open a define tree", "launcher shown")
        finally:
            srv.stop()
