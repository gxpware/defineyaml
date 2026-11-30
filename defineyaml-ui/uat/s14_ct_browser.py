"""Standards & CT browser window: local folder tab, global search, hash reload; NCI EVS tab
(network: ADaM, the smallest release), Save to standards folder."""

from lib import expect


def run(s):
    pg = s.pg
    holder = {}

    @s.case("B-01", "Sidebar link opens the Standards & CT window", "CT browser")
    def _(ev):
        s.go("")
        with s.ctx.expect_page() as pinfo:
            pg.click("#sidebar-actions a:has-text('Standards & CT browser')")
        w = pinfo.value
        w.wait_for_load_state()
        w.wait_for_timeout(1200)
        s._hook(w)
        holder["w"] = w
        tabs = w.locator(".sv-tabs button").all_inner_texts()
        ev.append(f"url: {w.url}; tabs: {tabs}")
        expect(tabs == ["Controlled Terminology", "Local folder"], "two tabs")

    @s.case(
        "B-02",
        "Local folder: files grouped; open the CT CSV; row filter; reload keeps it",
        "CT browser",
    )
    def _(ev):
        w = holder["w"]
        w.click(".sv-tabs button[data-tab=folder]")
        w.wait_for_timeout(1200)
        groups = w.locator("#folder-files .sv-group").all_inner_texts()
        ev.append(f"groups: {groups}")
        expect(len(groups) >= 3, "grouped")
        w.locator("#folder-files .sv-item[data-path*='SDTM_CT']").click()
        w.wait_for_timeout(1200)
        rows = w.locator("#folder-main table.sv-table tbody tr").count()
        w.locator("#folder-main input.sv-filter").fill("Glucose")
        w.wait_for_timeout(900)
        rows2 = w.locator("#folder-main table.sv-table tbody tr").count()
        ev.append(f"rows {rows} → filtered {rows2}; hash {w.url.split('#')[1]}")
        expect(0 < rows2 < rows, "filtered")
        w.reload()
        w.wait_for_timeout(1500)
        expect(
            w.locator("#folder-main table.sv-table").count() == 1
            and "folder/" in w.url,
            "reload keeps the file",
        )

    @s.case(
        "B-03",
        "Global search across every CSV; Escape restores the open file",
        "CT browser",
    )
    def _(ev):
        w = holder["w"]
        w.locator("input.sv-global").fill("AETERM")
        w.wait_for_timeout(1200)
        txt = w.locator("#folder-main").inner_text()
        ev.append(f"results: {txt[:200]!r}")
        expect("AETERM" in txt, "hits")
        w.locator("input.sv-global").press("Escape")
        w.wait_for_timeout(700)
        expect(w.locator("#folder-main table.sv-table").count() >= 1, "file restored")

    @s.case(
        "B-04",
        "NCI EVS: ADaM releases listed, download, filter + Enter opens a codelist (network)",
        "CT browser",
    )
    def _(ev):
        w = holder["w"]
        w.click(".sv-tabs button[data-tab=ct]")
        w.wait_for_timeout(1500)
        w.locator(".sv-seg button:has-text('ADaM')").click()
        w.wait_for_timeout(6000)
        sel = w.locator("select.sv-version")
        n = sel.locator("option").count() if sel.count() else 0
        dl = w.locator(
            "#ct-toolbar button:has-text('Download'), #ct-list button:has-text('Download'), .sv-empty button:has-text('Download')"
        )
        ev.append(f"release options: {n}; download button: {dl.all_inner_texts()}")
        if dl.count():
            dl.first.click()
            w.wait_for_timeout(8000)
        items = w.locator("#ct-list .sv-item").count()
        ev.append(f"codelists: {items}")
        expect(n > 10 and items > 5, "listed and loaded")
        w.locator("#ct-list input.sv-filter").fill("DATEFL")
        w.locator("#ct-list input.sv-filter").press("Enter")
        w.wait_for_timeout(1500)
        head = w.locator("#ct-terms h2").inner_text()
        ev.append(f"opened: {head!r}; hash: {w.url.split('#')[1]}")
        expect(head.startswith("DATEFL"), "exact match opened")

    @s.case(
        "B-05",
        "Save to standards folder writes a CT CSV the editor can scaffold from",
        "CT browser",
    )
    def _(ev):
        w = holder["w"]
        btn = w.locator("button:has-text('Save to standards folder')")
        expect(btn.count() == 1, "offered (folder configured)")
        btn.click()
        w.wait_for_timeout(3000)
        made = sorted(p.name for p in (s.fx["ct"] / "terminology").rglob("*.csv"))
        ev.append(f"CT CSVs now: {made}; msg: {w.locator('#ct-msg').inner_text()!r}")
        expect(
            any(n.upper().startswith("ADAM_CT_") for n in made), "ADaM CT CSV written"
        )
