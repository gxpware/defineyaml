"""Codelist editor: kinds, CT-aware terms, rank validation, aliases, case-sensitive codes,
external dictionary, table/card toggle."""

from lib import expect

KIND = "Codelist kind"
DEC = "Coded values with Decode (CodeListItem)"
ENUM = "Coded values only, no Decode (EnumeratedItem)"
EXT = "External dictionary reference (ExternalCodeList)"
LINK = "Values from another codelist's Decodes (linked - DefineYAML)"


def kind_select(s):
    return s.pg.locator(f".field-row:has(> label:text-is('{KIND}')) select")


def run(s):
    pg = s.pg

    @s.case("C-01", "Codelist kind offers the four shapes", "codelists")
    def _(ev):
        s.open("codelists", "sex")
        kind_select(s).wait_for()  # the first page load can outlast open()'s pause
        opts = kind_select(s).locator("option").all_inner_texts()
        ev.append(f"options: {opts}; current: {kind_select(s).input_value()}")
        expect(opts == [DEC, ENUM, EXT, LINK], "four kinds")
        expect(kind_select(s).input_value() == DEC, "SEX is decoded")

    @s.case(
        "C-02",
        "Decoded → EnumeratedItem asks before dropping decodes; file has none",
        "codelists",
    )
    def _(ev):
        s.open("codelists", "timefl")
        before = s.file("codelists/timefl.yaml")
        kind_select(s).select_option(label=ENUM)
        pg.wait_for_timeout(500)
        if s.has_modal():
            ev.append(f"confirm: {s.modal().inner_text()[:160]!r}")
            s.modal_click("Continue")
        expect(
            pg.locator(".table-list td[data-col='decode']").count() == 0,
            "Decode column gone",
        )
        s.save()
        after = s.file("codelists/timefl.yaml")
        ev.append(
            f"decode lines before/after: {before.count('decode:')}/{after.count('decode:')}"
        )
        expect("decode:" not in after, "no decodes saved")

    @s.case(
        "C-03",
        "External dictionary: Dictionary field suggests CT dictionary names",
        "codelists",
    )
    def _(ev):
        s.open("codelists", "meddra")
        expect(kind_select(s).input_value() == EXT, "MEDDRA is external")
        d = s.field("Dictionary")
        lst = d.get_attribute("list")
        opts = (
            pg.locator(f"datalist#{lst} option").evaluate_all(
                "os => os.map(o => o.value)"
            )
            if lst
            else []
        )
        ev.append(f"dictionary: {d.input_value()}; suggestions: {opts}")
        expect(opts, "suggestions from C66788 (DICTNAM)")

    @s.case(
        "C-04",
        "CT terms: a standard Code auto-fills Decode + NCI; an off-CT Code is Extended",
        "codelists",
    )
    def _(ev):
        s.open("codelists", "sex")
        codes = s.col_values("code")
        pg.locator(".table-list tbody tr").nth(codes.index("U")).locator(
            "button.row-remove"
        ).click()
        pg.wait_for_timeout(300)
        pg.click("button.row-add:text-is('+ Add term')")
        pg.wait_for_timeout(300)
        c = s.col("code").last
        c.fill("U")
        c.press("Tab")
        pg.wait_for_timeout(400)
        dec, nci = s.col_values("decode")[-1], s.col_values("nci_code")[-1]
        ev.append(f"U → decode={dec!r} nci={nci!r}")
        expect(dec == "Unknown" and nci == "C17998", "auto-filled from CT")
        pg.click("button.row-add:text-is('+ Add term')")
        pg.wait_for_timeout(300)
        c = s.col("code").last
        c.fill("X")
        c.press("Tab")
        pg.wait_for_timeout(400)
        last = pg.locator(".table-list tbody tr").last
        ext = last.locator("td[data-col=extended] input[type=checkbox]").is_checked()
        nci_dis = last.locator("td[data-col=nci_code] input").is_disabled()
        ev.append(f"X → extended={ext} nci disabled={nci_dis}")
        expect(ext and nci_dis, "extended + NCI disabled")
        lst = s.col("code").first.get_attribute("list")
        n = pg.locator(f"datalist#{lst} option").count() if lst else 0
        ev.append(f"code suggestions: {n}")
        expect(n >= 4, "Code suggests CT terms")
        s.discard()

    @s.case(
        "C-04b",
        "Keyboard entry: type a Code, Tab, type the Decode (CT and non-CT lists)",
        "codelists",
    )
    def _(ev):
        problems = []
        for key in ("sex", "TRT"):
            s.open("codelists", key)
            pg.click("button.row-add:text-is('+ Add term')")
            pg.wait_for_timeout(300)
            s.col("code").last.click()
            pg.keyboard.type("KB1")
            pg.keyboard.press("Tab")
            pg.wait_for_timeout(400)
            focus = pg.evaluate(
                "(() => { const a=document.activeElement; const td=a && a.closest('td'); "
                "return (a ? a.tagName : '') + ':' + (td ? td.dataset.col : ''); })()"
            )
            pg.keyboard.type("Typed decode")
            pg.wait_for_timeout(200)
            got = s.col_values("decode")[-1]
            ev.append(f"{key}: focus after Tab = {focus}; decode cell = {got!r}")
            if got != "Typed decode":
                problems.append(key)
            s.discard()
        expect(not problems, f"typed Decode lost in: {problems}")

    @s.case(
        "C-05",
        "Rank on only some terms is flagged; codes are case-sensitive",
        "codelists",
    )
    def _(ev):
        s.open("codelists", "sex")
        r = s.col("rank").first
        r.fill("1")
        pg.wait_for_timeout(200)
        ev.append(f"one rank: {s.row_state(r)}")
        expect(s.row_state(r) in ("warn", "error"), "flagged")
        r.fill("")
        pg.click("button.row-add:text-is('+ Add term')")
        pg.wait_for_timeout(300)
        s.col("code").last.fill("m")
        s.col("code").last.press("Tab")
        pg.wait_for_timeout(300)
        s.col("decode").last.fill("male lowercase")
        s.save()
        ev.append(f"status after adding 'm' next to 'M': {s.status()}")
        expect("Saved" in s.status(), "'m' and 'M' are distinct terms")
        pg.click("button.row-add:text-is('+ Add term')")
        pg.wait_for_timeout(300)
        s.col("code").last.fill("M")
        s.col("code").last.press("Tab")
        pg.wait_for_timeout(400)
        alert = s.modal().inner_text() if s.has_modal() else ""
        ev.append(f"duplicate 'M': alert={alert[:120]!r}")
        expect("Duplicate code" in alert, "duplicate refused with an alert")
        s.modal_click("OK", 300)
        ev.append(f"cell after OK: {s.col_values('code')[-1]!r}")
        expect(s.col_values("code")[-1] != "M", "reverted")
        s.discard()

    @s.case(
        "C-06",
        "Aliases: the chip opens a list editor; a new alias is saved",
        "codelists",
    )
    def _(ev):
        s.open("codelists", "ny")
        pg.locator(".field-row:has(> label:text-is('Aliases')) button").click()
        pg.wait_for_timeout(400)
        m = s.modal()
        m.locator("button.row-add").click()
        pg.wait_for_timeout(300)
        inputs = m.locator("input[type=text], select")
        ev.append(f"alias editor fields: {inputs.count()}")
        m.locator(
            "td[data-col=context] input, .field-row:has(> label:text-is('Context')) input"
        ).first.fill("SPONSOR")
        m.locator(
            "td[data-col=name] input, .field-row:has(> label:text-is('Name')) input"
        ).first.fill("YN-SPONSOR")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        s.save()
        t = s.file("codelists/ny.yaml")
        ev.append(f"aliases in file: {'aliases' in t}")
        expect("aliases" in t and "YN-SPONSOR" in t, "alias saved")

    @s.case(
        "C-06b",
        "Reserved alias context nci:ExtCodeID: field red, save refused with a readable message",
        "codelists",
    )
    def _(ev):
        s.open("codelists", "sex")
        pg.locator(".field-row:has(> label:text-is('Aliases')) button").click()
        pg.wait_for_timeout(400)
        m = s.modal()
        m.locator("button.row-add").click()
        pg.wait_for_timeout(300)
        ctx = m.locator(
            "td[data-col=context] input, .field-row:has(> label:text-is('Context')) input"
        ).first
        ctx.fill("nci:ExtCodeID")
        m.locator(
            "td[data-col=name] input, .field-row:has(> label:text-is('Name')) input"
        ).first.fill("C66731")
        pg.wait_for_timeout(200)
        state = s.row_state(ctx)
        ev.append(f"context field: {state!r}")
        expect(state == "error", "flagged red")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        s.save()
        err = pg.locator("#error-box").inner_text().strip()
        ev.append(f"error: {err!r}")
        expect(
            err and not err.startswith(":") and "Value error" not in err,
            "readable message",
        )
        s.discard()

    @s.case(
        "C-07", "Terms switch to Card view and back; the choice persists", "codelists"
    )
    def _(ev):
        s.open("codelists", "sex")
        pg.click("button:text-is('Card view')")
        pg.wait_for_timeout(400)
        expect(pg.locator(".card-list").count() >= 1, "cards shown")
        pg.reload()
        pg.wait_for_timeout(1300)
        expect(pg.locator("button:text-is('Table view')").count() == 1, "persisted")
        pg.click("button:text-is('Table view')")
        pg.wait_for_timeout(400)
        expect(pg.locator(".table-list").count() >= 1, "table back")

    @s.case(
        "C-10",
        "External codelist: Description, Href and the codelist fields (NCI code, Comment) save and build",
        "codelists",
    )
    def _(ev):
        s.open("codelists", "meddra")
        s.field("Description").fill("Medical dictionary")
        s.field("Href").fill("https://www.meddra.org")
        s.field("NCI Code").fill("C43820")
        pg.wait_for_timeout(300)
        s.save()
        text = s.file("codelists/meddra.yaml")
        ev.append(text.replace("\n", "⏎")[:300])
        expect(
            "description: Medical dictionary" in text
            and "href:" in text
            and "nci_code:" in text,
            "on disk",
        )
        xml = s.srv.get("/api/render/xml", raw=True)
        cl = xml[xml.find('CodeList OID="CL.MEDDRA"') :]
        cl = cl[: cl.find("</CodeList>")]
        ev.append(cl.replace("\n", " ")[:300])
        expect(
            "<Description>" in cl
            and 'href="https://www.meddra.org"' in cl
            and "C43820" in cl,
            "in define.xml",
        )
        code, body = s.srv.status_of("/api/check")
        expect(
            code == 200 and '"xsd":[]' in body.replace(" ", ""),
            f"XSD-valid: {body[-300:]}",
        )
