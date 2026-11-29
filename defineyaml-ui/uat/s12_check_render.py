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
