"""Check define.xml panel, define.xml / define.html links, broken-reference handling,
usages panel and unused badges."""

import re

from lib import expect


def run(s):
    pg = s.pg

    @s.case(
        "K-01",
        "Check define.xml: builds + schema-valid verdict on the example tree",
        "check",
    )
    def _(ev):
        s.go("")
        pg.click("#sidebar-actions button:has-text('Check define.xml')")
        pg.wait_for_timeout(3000)
        v = s.modal().locator(".check-verdict")
        ev.append(f"verdict: {v.inner_text()!r} ({v.get_attribute('class')})")
        heads = s.modal().locator(".sub-heading").all_inner_texts()
        ev.append(f"sections: {heads}")
        expect("ok" in v.get_attribute("class"), "valid")

    @s.case("K-02", "A lint finding links to its object", "check")
    def _(ev):
        s.go("")
        pg.click("#sidebar-actions button:has-text('Check define.xml')")
        pg.wait_for_timeout(3000)
        link = s.modal().locator("a:has-text('open ')").first
        target = link.inner_text()
        ev.append(f"link: {target}")
        link.click()
        pg.wait_for_timeout(1300)
        kind, key = target.replace("open ", "").split("/", 1)
        ev.append(f"url: {pg.url}")
        expect(pg.url.endswith(f"#/{kind}/{key}"), "opened")

    @s.case("K-03", "define.xml ↗ / define.html ↗ open the built documents", "render")
    def _(ev):
        s.go("")
        with s.ctx.expect_page() as pinfo:
            pg.click("#sidebar-actions a:has-text('define.xml')")
        xmlp = pinfo.value
        xmlp.wait_for_load_state()
        body = xmlp.content()
        ev.append(f"define.xml tab: {xmlp.url} ({len(body)} chars)")
        expect("ODM" in body, "XML")
        xmlp.close()
        with s.ctx.expect_page() as pinfo:
            pg.click("#sidebar-actions a:has-text('define.html')")
        hp = pinfo.value
        hp.wait_for_load_state()
        ev.append(f"define.html tab: {hp.url}; title: {hp.title()!r}")
        expect("ADSL" in hp.content(), "HTML with datasets")
        hp.close()

    @s.case(
        "K-04",
        "A broken reference: Check shows the build error; define.xml returns 422 with the message",
        "check",
    )
    def _(ev):
        p = s.tree / "datasets/adsl.yaml"
        good = p.read_text()
        p.write_text(
            re.sub(r"codelist: studyid", "codelist: no_such_list", good, count=1)
        )
        try:
            code, body = s.srv.status_of("/api/render/xml")
            ev.append(f"/api/render/xml → {code}: {body[:200]}")
            expect(code == 422 and "no_such_list" in body, "422 + message")
            s.go("")
            pg.click("#sidebar-actions button:has-text('Check define.xml')")
            pg.wait_for_timeout(3000)
            v = s.modal().locator(".check-verdict")
            ev.append(f"verdict: {v.inner_text()!r}")
            expect("can't be built" in v.inner_text(), "build error verdict")
        finally:
            p.write_text(good)

    @s.case(
        "K-05",
        "Used-by panel lists referencing objects; links open them; unused badge shown",
        "usages",
    )
    def _(ev):
        s.open("comments", "studyid_com")
        txt = pg.locator(".editor-header ~ *, #editor").first.inner_text()
        has = "Used by" in txt or "USED BY" in txt
        ev.append(f"used-by present: {has}")
        expect(has, "panel")
        s.open("codelists", "acn")
        badge = s.sidebar_item("codelists", "acn").locator(".orphan-badge").count()
        ev.append(f"ACN unused badge: {badge}")
        expect(badge == 1, "unused badge")

    def check():
        pg.click("#check-button")
        pg.wait_for_selector(".modal .check-verdict", timeout=60000)

    @s.case(
        "K-06",
        "Check findings persist: badges, Problems panel with row jump, overview; a save marks them stale",
        "check",
    )
    def _(ev):
        p = s.tree / "datasets/adsl.yaml"
        good = p.read_text()
        p.write_text(good.replace("type: integer", "type: float", 1))
        try:
            s.go("")
            expect(pg.locator(".check-badge").count() == 0, "never run by itself")
            check()
            pg.keyboard.press("Escape")
            summary = pg.locator("#check-summary").inner_text()
            ev.append(f"summary: {summary!r}")
            found = [f["severity"] for f in s.srv.get("/api/check")["findings"]]
            errors = found.count("error")
            expect(errors >= 1, "the edit is an error")
            expect(f"{errors} error" in summary, "overview summary")
            expect(
                pg.locator("#check-button .check-badge.error").count() == 1, "button"
            )
            badge = s.sidebar_item("datasets", "adsl").locator(".check-badge")
            expect("error" in badge.get_attribute("class"), "red badge")
            expect("1 error" in badge.get_attribute("title"), "badge title")
            # ACN is only an orphan: the "unused" badge already says so.
            acn = s.sidebar_item("codelists", "acn")
            expect(acn.locator(".check-badge").count() == 0, "no double badge")
            header = pg.locator(".kind-group[data-group='datasets'] .kind-group-header")
            header.click()
            expect(header.locator(".check-badge").count() == 1, "collapsed group")
            header.click()
            s.sidebar_item("datasets", "adsl").click()
            pg.wait_for_timeout(1500)
            panel = pg.locator(".problems-panel")
            ev.append(f"panel: {panel.inner_text()[:200]!r}")
            expect("Problems (" in panel.inner_text().title(), "panel")
            panel.locator(".problem-jump").first.click()
            pg.wait_for_timeout(300)
            row = pg.locator(".variables-host tr.row-flash td[data-col='name'] input")
            expect(row.count() == 1, "row highlighted")
            ev.append(f"jumped to {row.input_value()}")
            pg.click("button.section-collapse")
            s.field("Structure").fill("One record per subject (UAT)")
            s.save()
            expect("before your last save" in panel.inner_text(), "stale, not removed")
            expect(pg.locator("#check-button .check-badge.stale").count() > 0, "button")
            pg.click(".sidebar-header-title")
            pg.wait_for_timeout(500)
            expect(
                "before your last save" in pg.locator("#check-summary").inner_text(),
                "stale on the overview",
            )
            pg.click("#check-summary button:has-text('Re-check')")
            pg.wait_for_selector(".modal .check-verdict", timeout=60000)
            pg.keyboard.press("Escape")
            expect(pg.locator(".check-stale").count() == 0, "fresh again")
        finally:
            p.write_text(good)

    def filtering(ev):
        s.go("")
        check()
        groups = s.modal().locator(".check-group > summary").all_inner_texts()
        ev.append(f"groups: {groups}")
        expect(any("warning · orphan (" in g for g in groups), "grouped with counts")
        rows = s.modal().locator(".check-row:visible")
        total = rows.count()
        ev.append(f"rows: {total}")
        expect(total > 10, "fixture has more than 10 findings")
        box = s.modal().locator(".check-filter input")
        box.fill("acn")
        expect(rows.count() == 1, "text filter")
        box.fill("")
        s.modal().locator(".check-filter select").select_option("error")
        errors = s.modal().locator(".check-row.error").count()
        expect(rows.count() == errors, "severity filter")
        s.modal().locator(".check-filter select").select_option("")
        box.fill("acn")
        s.modal().locator("a:has-text('open codelists/acn')").click()
        pg.wait_for_timeout(1300)
        expect(pg.url.endswith("#/codelists/acn") and not s.has_modal(), "opened")

    @s.case(
        "K-07",
        "Check dialog groups by severity and rule and filters a long list; links open objects",
        "check",
    )
    def _(ev):
        p = s.tree / "datasets/adsl.yaml"
        good = p.read_text()
        # Missing lengths: more than the ten findings the filter appears at.
        p.write_text(re.sub(r"(?m)^\s+length: .*\n", "", good, count=4))
        try:
            filtering(ev)
        finally:
            p.write_text(good)

    @s.case(
        "K-08",
        "Check dialog's helper line: raccoon when clean or warnings only, badger on errors",
        "check",
    )
    def _(ev):
        line = pg.locator(".modal .helper-line")

        def said():
            check()
            line.wait_for(state="visible", timeout=10000)
            return line.inner_text()

        s.go("")
        quiet = said()
        ev.append(f"warnings only: {quiet!r}")
        expect("Raccoon:" in quiet, "raccoon")
        p = s.tree / "datasets/adsl.yaml"
        good = p.read_text()
        p.write_text(
            re.sub(r"codelist: studyid", "codelist: no_such_list", good, count=1)
        )
        try:
            s.go("")
            loud = said()
            ev.append(f"build error: {loud!r}")
            expect("Badger:" in loud and "build error" in loud, "badger")
            expect(
                "can't be built" in s.modal().locator(".check-verdict").inner_text(),
                "the real verdict is untouched",
            )
        finally:
            p.write_text(good)

    @s.case(
        "K-20",
        "Preferences: the stylesheet and dark mode apply at once and survive a reload",
        "preferences",
    )
    def _(ev):
        s.go("")
        pg.click("#sidebar-foot button:has-text('Preferences')")
        pg.select_option("#pref-stylesheet", "define2-1")
        pg.check("input[name=pref-appearance][value=dark]")
        pg.wait_for_timeout(400)
        pg.keyboard.press("Escape")
        pg.reload()
        pg.wait_for_selector("#stylesheet-select")
        now = (
            pg.evaluate("document.documentElement.dataset.theme"),
            pg.input_value("#stylesheet-select"),
        )
        ev.append(f"after a reload: {now}")
        expect(now == ("dark", "define2-1"), "remembered")
        same = pg.evaluate(
            """async () => {
              const read = async (url) => (await fetch(url)).text();
              const link = await read(document.getElementById("html-link").href);
              const by = (name) => read(`/api/render/html?stylesheet=${name}`);
              return [link === await by("define2-1"), link === await by("define2-1-periodic")];
            }"""
        )
        ev.append(f"the link renders classic, periodic: {same}")
        expect(same == [True, False], "the link renders the chosen one")
        pg.click("#sidebar-foot button:has-text('Preferences')")
        pg.select_option("#pref-stylesheet", "define2-1-periodic")
        pg.check("input[name=pref-appearance][value=system]")
        pg.wait_for_timeout(400)
        pg.keyboard.press("Escape")

    @s.case("K-21", "? opens Help; About tells jokes until helpers are hidden", "help")
    def _(ev):
        s.go("")
        pg.keyboard.press("?")
        tabs = pg.locator(".modal [role=tab]")
        tabs.first.wait_for()
        pg.keyboard.press("ArrowRight")
        chosen = pg.locator(".modal [role=tab][aria-selected=true]").inner_text()
        ev.append(f"{tabs.count()} tabs, arrow key to {chosen!r}")
        expect("wrong" in chosen, "arrow keys")
        pg.keyboard.press("Escape")
        pg.click("#sidebar-foot button:has-text('About')")
        joke = pg.locator(".about-joke")
        joke.wait_for()
        first = joke.inner_text()
        pg.click(".modal button:has-text('Another one')")
        ev.append(f"{first!r} -> {joke.inner_text()!r}")
        expect(first != joke.inner_text(), "another one")
        pg.keyboard.press("Escape")
        pg.evaluate("setHelpers(false)")
        try:
            pg.click("#sidebar-foot button:has-text('About')")
            pg.locator(".about-hero").wait_for()
            expect(joke.count() == 0, "no jokes")
            expect("MIT" in s.modal().inner_text(), "the facts stay")
            pg.keyboard.press("Escape")
        finally:
            pg.evaluate("setHelpers(true)")
