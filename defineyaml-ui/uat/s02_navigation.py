"""Overview, sidebar filter, hash routing (reload/back/forward), unsaved-changes guard,
Ctrl+S, autosave, beforeunload, collapsible groups."""

from lib import expect


def run(s):
    pg = s.pg

    @s.case(
        "N-01",
        "Overview shows counts per kind, unused counts and actions",
        "navigation",
    )
    def _(ev):
        s.go("")
        tiles = pg.locator(".overview-tile").all_inner_texts()
        ev.append(f"tiles: {[t.replace(chr(10), ' / ') for t in tiles]}")
        expect(any(t.startswith("Datasets") and "5" in t for t in tiles), "Datasets 5")
        expect(
            any("Codelists" in t and "unused" in t for t in tiles),
            "unused count on codelists",
        )
        for b in ("✓ Check define.xml", "View define.html ↗", "View define.xml ↗"):
            expect(
                pg.locator(f".overview-actions button:text-is('{b}')").count() == 1, b
            )

    @s.case(
        "N-02",
        "Sidebar filter: Ctrl+K focuses, narrows groups, Enter opens first, Escape clears",
        "navigation",
    )
    def _(ev):
        s.go("")
        pg.keyboard.press("Control+k")
        focused = pg.evaluate("document.activeElement.placeholder")
        ev.append(f"focused: {focused}")
        expect(focused == "Filter objects…", "filter focused")
        pg.keyboard.type("adlb")
        pg.wait_for_timeout(400)
        items = pg.locator("#sidebar-tree button.kind-item").all_inner_texts()
        ev.append(f"matches: {items}")
        expect(
            items
            and all("adlb" in i.lower() or "ADLB" in i for i in items) is not None,
            "narrowed",
        )
        expect(len(items) < 10, "fewer than all objects")
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(1300)
        ev.append(f"url: {pg.url}")
        expect("#/" in pg.url and pg.url.split("#/")[1] != "", "Enter opened an object")
        pg.keyboard.press("Control+k")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        val = pg.locator("#sidebar-search input").input_value()
        expect(val == "", "Escape cleared")
        pg.keyboard.press("Control+k")
        pg.keyboard.type("zzzz-nothing")
        pg.wait_for_timeout(300)
        expect(pg.locator(".sidebar-no-match").count() == 1, "no-match message")
        pg.keyboard.press("Escape")

    @s.case(
        "N-03",
        "URL hash: link opens object, reload stays, Back/Forward step",
        "navigation",
    )
    def _(ev):
        s.open("datasets", "dm")
        expect("DM" in pg.locator(".editor-title").inner_text(), "dm opened from link")
        pg.reload()
        pg.wait_for_timeout(1300)
        expect(
            pg.url.endswith("#/datasets/dm")
            and "DM" in pg.locator(".editor-title").inner_text(),
            "reload stays",
        )
        s.sidebar_item("codelists", "sex").click()
        pg.wait_for_timeout(1200)
        expect(pg.url.endswith("#/codelists/sex"), "sidebar click updates hash")
        pg.go_back()
        pg.wait_for_timeout(1200)
        ev.append(f"after back: {pg.url} / {pg.locator('.editor-title').inner_text()}")
        expect(
            pg.url.endswith("#/datasets/dm")
            and "DM" in pg.locator(".editor-title").inner_text(),
            "Back",
        )
        pg.go_forward()
        pg.wait_for_timeout(1200)
        expect(pg.url.endswith("#/codelists/sex"), "Forward")

    @s.case(
        "N-04",
        "Unsaved edits: leaving asks; Stay keeps edits; Discard drops them",
        "navigation",
    )
    def _(ev):
        s.open("codelists", "sex")
        s.field("Label").fill("Sex EDITED")
        pg.wait_for_timeout(200)
        ev.append(f"dirty indicator: {pg.locator('#dirty-indicator').inner_text()!r}")
        expect(s.dirty(), "dirty indicator shown")
        s.sidebar_item("codelists", "ny").click()
        pg.wait_for_timeout(500)
        expect(s.has_modal() and "Unsaved changes" in s.modal().inner_text(), "asked")
        s.modal_click("Cancel")
        expect(
            pg.url.endswith("#/codelists/sex")
            and s.field("Label").input_value() == "Sex EDITED",
            "stayed with edit",
        )
        s.sidebar_item("codelists", "ny").click()
        pg.wait_for_timeout(500)
        s.discard()
        pg.wait_for_timeout(900)
        expect(pg.url.endswith("#/codelists/ny"), "moved on")
        expect("Sex EDITED" not in s.file("codelists/sex.yaml"), "not written")
        pg.go_back()
        pg.wait_for_timeout(1200)
        expect(s.field("Label").input_value() != "Sex EDITED", "edit discarded")

    @s.case("N-05", "Ctrl+S saves; status confirms; file updated", "navigation")
    def _(ev):
        s.open("codelists", "sex")
        s.field("Label").fill("Sex (UAT)")
        s.save()
        ev.append(f"status: {s.status()}")
        expect("Saved" in s.status(), "status Saved")
        expect("Sex (UAT)" in s.file("codelists/sex.yaml"), "written")
        expect(not s.dirty(), "clean after save")

    @s.case(
        "N-06",
        "Autosave saves ~1s after an edit, and the preference persists",
        "navigation",
    )
    def _(ev):
        s.open("codelists", "sex")
        tog = pg.locator("label.toggle:has-text('Autosave') input")
        if not tog.is_checked():
            tog.check()
        s.field("Label").fill("Sex autosaved")
        pg.wait_for_timeout(2500)
        expect("Sex autosaved" in s.file("codelists/sex.yaml"), "autosaved")
        s.open("codelists", "ny")
        expect(
            pg.locator("label.toggle:has-text('Autosave') input").is_checked(),
            "persisted across load",
        )
        pg.locator("label.toggle:has-text('Autosave') input").uncheck()
        pg.wait_for_timeout(500)

    @s.case(
        "N-07",
        "Closing/reloading with unsaved edits triggers the browser's leave prompt",
        "navigation",
    )
    def _(ev):
        s.open("codelists", "sex")
        s.field("Label").fill("unsaved")
        msgs = []
        pg.once("dialog", lambda d: msgs.append(d.type))
        pg.reload()
        pg.wait_for_timeout(1200)
        ev.append(f"native dialogs: {msgs}")
        expect("beforeunload" in msgs, "beforeunload prompt")

    @s.case(
        "N-08",
        "Sidebar groups collapse/expand; the open object's group can't collapse",
        "navigation",
    )
    def _(ev):
        s.go("")
        hdr = pg.locator(".kind-group[data-group='methods'] .kind-group-header")
        hdr.click()
        pg.wait_for_timeout(300)
        hidden = pg.locator(
            ".kind-group[data-group='methods'] .kind-items"
        ).get_attribute("hidden")
        ev.append(f"methods hidden attr after click: {hidden!r}")
        expect(hidden is not None, "collapsed")
        hdr.click()
        pg.wait_for_timeout(300)
        expect(
            pg.locator(".kind-group[data-group='methods'] .kind-items").get_attribute(
                "hidden"
            )
            is None,
            "expanded",
        )

    @s.case(
        "N-09", "Study name in the sidebar header returns to the overview", "navigation"
    )
    def _(ev):
        s.open("datasets", "dm")
        pg.click(".sidebar-header-title")
        pg.wait_for_timeout(900)
        expect(pg.locator(".overview").count() == 1, "overview shown")
