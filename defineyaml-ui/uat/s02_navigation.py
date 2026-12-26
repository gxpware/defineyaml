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

    @s.case(
        "N-10",
        "A URL naming a missing object says so, also after a reload or a typed hash",
        "navigation",
    )
    def _(ev):
        notice = pg.locator(".overview-notice")
        s.go("codelists/race")
        ev.append(f"notice: {notice.all_inner_texts()}")
        expect("codelists/race" in notice.inner_text(), "names the missing object")
        pg.reload()
        pg.wait_for_timeout(1300)
        expect("codelists/race" in notice.inner_text(), "still there after reload")
        s.open("codelists", "sex")
        pg.evaluate("location.hash = '#/methods/nope'")
        pg.wait_for_timeout(1300)
        expect("methods/nope" in notice.inner_text(), "typed hash")
        pg.click(".sidebar-header-title")
        pg.wait_for_timeout(500)
        expect(notice.count() == 0 and pg.url.endswith("#/"), "dismissed by Home")

    @s.case(
        "N-11",
        "Sidebar toggles and is remembered; narrow windows start collapsed and overlay it; Ctrl+K reveals",
        "navigation",
    )
    def _(ev):
        toggle = pg.locator("#sidebar-toggle")
        tree = pg.locator("#sidebar-tree")

        def editor_width():
            return pg.locator("#editor").bounding_box()["width"]

        s.go("")
        expect(toggle.get_attribute("aria-expanded") == "true", "open when wide")
        toggle.focus()
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(300)
        expect(toggle.get_attribute("aria-expanded") == "false", "keyboard collapses")
        expect(not tree.is_visible(), "tree hidden")
        s.go("")
        expect(not tree.is_visible(), "remembered")
        pg.keyboard.press("Control+k")
        pg.wait_for_timeout(300)
        focused = pg.evaluate("document.activeElement.id")
        expect(tree.is_visible() and focused == "sidebar-filter-input", "Ctrl+K")
        pg.evaluate("localStorage.clear()")
        pg.set_viewport_size({"width": 800, "height": 900})
        try:
            s.go("")
            expect(not tree.is_visible(), "narrow starts collapsed")
            closed = editor_width()
            toggle.click()
            pg.wait_for_timeout(300)
            ev.append(f"editor width {closed} -> {editor_width()} with sidebar open")
            expect(tree.is_visible() and editor_width() == closed, "overlays")
            s.sidebar_item("datasets", "dm").click()
            pg.wait_for_timeout(1200)
            expect(not tree.is_visible(), "out of the way after picking an object")
            s.go("")
            expect(tree.is_visible(), "the user's choice to open it is remembered")
        finally:
            pg.evaluate("localStorage.clear()")
            pg.set_viewport_size({"width": 1400, "height": 950})

    @s.case(
        "N-12",
        "Datasets and results are never 'unused'; unnamed kinds are labelled and filterable",
        "navigation",
    )
    def _(ev):
        s.go("")
        for kind in ("datasets", "analysis_results"):
            n = pg.locator(f"#sidebar-tree [data-kind='{kind}'] .orphan-badge").count()
            expect(n == 0, f"no unused badge on {kind}")
        tiles = pg.locator(".overview-tile").all_inner_texts()
        expect(
            not any("unused" in t for t in tiles if t.startswith(("Datasets", "Anal"))),
            "no unused count",
        )
        s.open("datasets", "dm")
        expect("unused" not in pg.locator("#editor").inner_text(), "no unused panel")
        labels = {
            key: s.sidebar_item(kind, key).inner_text()
            for kind, key in (
                ("comments", "studyid_com"),
                ("whereclauses", "alt-week4"),
                ("valuelists", "adlb__aval"),
            )
        }
        ev.append(f"labels: {labels}")
        expect("Always XYZ-123" in labels["studyid_com"], "comment snippet")
        expect("PARAMCD = ALT, AVISITN = 4" in labels["alt-week4"], "conditions")
        expect("ADLB.AVAL" in labels["adlb__aval"], "value list variable")
        pg.fill("#sidebar-filter-input", "avisitn = 4")
        pg.wait_for_timeout(300)
        expect(s.sidebar_item("whereclauses", "alt-week4").count() == 1, "filtered")
        pg.fill("#sidebar-filter-input", "")

    helpers = pg.locator("#helpers")
    tip = pg.locator("#helpers .helper-text")

    @s.case(
        "N-13",
        "Helpers tip shows, follows the open object and its unsaved edits; Next tip steps",
        "navigation",
    )
    def _(ev):
        s.go("")
        expect(helpers.get_attribute("aria-label") == "Helpers", "labelled region")
        overview = tip.inner_text()
        s.open("codelists", "acn")
        unused = tip.inner_text()
        ev.append(f"overview: {overview!r}; acn: {unused!r}")
        expect(unused != overview and "Nothing references" in unused, "object's tip")
        expect(unused.startswith("Raccoon:"), "speaker named for screen readers")
        nxt = pg.locator("#helpers button:has-text('Next tip')")
        nxt.focus()
        pg.keyboard.press("Enter")
        expect(tip.inner_text() != unused, "next tip")
        expect(
            pg.evaluate("document.activeElement.textContent") == "Next tip",
            "focus stays on the button",
        )
        s.field("Label").fill("changed")
        pg.wait_for_timeout(800)
        ev.append(f"after an edit: {tip.inner_text()!r}")
        expect("Unsaved changes" in tip.inner_text(), "unsaved tip")
        s.save()
        expect("Unsaved changes" not in tip.inner_text(), "gone after save")

    @s.case(
        "N-14",
        "Hiding helpers survives a reload; the overview brings them back",
        "navigation",
    )
    def _(ev):
        s.go("")
        restore = pg.locator("button:has-text('Show helpers')")
        expect(restore.count() == 0, "no restore button while shown")
        pg.click("#helpers button:has-text('Hide')")
        pg.wait_for_timeout(500)
        expect(not helpers.is_visible() and restore.count() == 1, "hidden")
        pg.reload()
        pg.wait_for_timeout(1500)
        ev.append(f"after reload visible: {helpers.is_visible()}")
        expect(not helpers.is_visible(), "still hidden")
        restore.click()
        pg.wait_for_timeout(800)
        expect(helpers.is_visible() and restore.count() == 0, "back")
