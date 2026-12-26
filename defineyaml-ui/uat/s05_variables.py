"""Variables: origins, reference pickers/suggestions, yes-only flags, variable rename."""

import re

from lib import expect


def row_of(s, name):
    names = s.col_values("name")
    return s.pg.locator(".table-list tbody tr").nth(names.index(name))


def details(s, name):
    row_of(s, name).locator("button[title^='Edit every field']").click()
    s.pg.wait_for_timeout(500)
    return s.modal()


def run(s):
    pg = s.pg

    @s.case(
        "V-01",
        "Origin dialog: type-specific field; a second origin saves as a list",
        "variables",
    )
    def _(ev):
        s.open("datasets", "adsl")
        row_of(s, "STUDYID").locator("td[data-col=origin] button.origin-chip").click()
        pg.wait_for_timeout(400)
        m = s.modal()
        labels = m.locator(".field-row > label").all_inner_texts()
        ev.append(f"Predecessor origin fields: {labels}")
        expect("Predecessor" in labels or "Source" in labels, "Predecessor field shown")
        m.locator(
            ".field-row:has(> label:text-is('Origin Type')) select"
        ).select_option("Derived")
        pg.wait_for_timeout(300)
        labels2 = m.locator(".field-row > label").all_inner_texts()
        ev.append(f"after → Derived: {labels2}")
        expect("Description" in labels2, "Description shown for Derived")
        m.locator("button:has-text('+ Add another origin')").click()
        pg.wait_for_timeout(300)
        ev.append(f"fieldsets: {m.locator('fieldset legend').all_inner_texts()}")
        s.modal_click("Done", 400)
        s.save()
        t = s.file("datasets/adsl.yaml")
        blk = t[t.index('- name: "STUDYID"') : t.index('- name: "USUBJID"')]
        ev.append(blk.replace("\n", " | ")[:400])
        expect(re.search(r"origin:\n\s+- type:", blk), "saved as a list")
        expect(
            "description: DM.STUDYID" in blk or "DM.STUDYID" in blk,
            "text moved to description",
        )

    @s.case(
        "V-02",
        "Collected (Investigator) origin without a CRF page is flagged",
        "variables",
    )
    def _(ev):
        s.open("datasets", "dm")
        row_of(s, "ARMCD").locator("td[data-col=origin] button.origin-chip").click()
        pg.wait_for_timeout(400)
        m = s.modal()
        m.locator(
            ".field-row:has(> label:text-is('Origin Type')) select"
        ).select_option("Collected")
        pg.wait_for_timeout(300)
        src = m.locator(".field-row:has(> label:text-is('Source')) select")
        if src.count():
            src.select_option("Investigator")
            pg.wait_for_timeout(300)
        txt = m.inner_text()
        ev.append(f"dialog: {txt[:400]!r}")
        expect("CRF page" in txt, "page warning shown")
        s.discard()

    @s.case(
        "V-03",
        "Codelist: double-click opens the picker; choosing sets the reference",
        "variables",
    )
    def _(ev):
        s.open("datasets", "dm")
        cell = row_of(s, "SUBJID").locator("td[data-col=codelist] input")
        cell.dblclick()
        pg.wait_for_timeout(600)
        m = s.modal()
        ev.append(f"picker: {m.locator('.modal-title').inner_text()}")
        expect(
            "Choose codelist" in m.locator(".modal-title").inner_text(), "picker opened"
        )
        m.locator("input[type=text]").first.fill("ny")
        pg.wait_for_timeout(600)
        m.locator("button:has-text('NY')").first.click()
        pg.wait_for_timeout(400)
        ev.append(f"value: {cell.input_value()}")
        expect(cell.input_value().lower() == "ny", "set")
        s.discard()

    @s.case(
        "V-04",
        "Same As suggests DATASET.VARIABLE and flags an unknown one amber",
        "variables",
    )
    def _(ev):
        s.open("datasets", "adsl")
        m = details(s, "USUBJID")
        inp = m.locator(
            ".field-row:has(> label:text-is('Same As (alias target)')) input"
        )
        lst = inp.get_attribute("list")
        n = pg.locator(f"datalist#{lst} option").count() if lst else 0
        ev.append(f"suggestions: {n}")
        expect(n > 10, "suggestions present")
        inp.fill("DM.NOPE")
        pg.wait_for_timeout(200)
        ev.append(f"DM.NOPE: {s.row_state(inp)}")
        expect(s.row_state(inp) == "warn", "amber")
        inp.fill("DM.USUBJID")
        pg.wait_for_timeout(200)
        expect(s.row_state(inp) == "", "known reference ok")
        pg.keyboard.press("Escape")
        s.discard()

    @s.case(
        "V-05",
        "Non-standard / No data: ticking writes `true`, unticking drops the line",
        "variables",
    )
    def _(ev):
        s.open("datasets", "adsl")
        m = details(s, "USUBJID")
        cb = m.locator(
            ".field-row:has(> label:text-is('Non-standard')) input[type=checkbox]"
        )
        cb.check()
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        s.save()
        expect("is_non_standard: true" in s.file("datasets/adsl.yaml"), "written")
        m = details(s, "USUBJID")
        m.locator(
            ".field-row:has(> label:text-is('Non-standard')) input[type=checkbox]"
        ).uncheck()
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        s.save()
        expect("is_non_standard" not in s.file("datasets/adsl.yaml"), "line removed")

    @s.case(
        "V-06",
        "✎ renames a variable and every DATASET.VARIABLE reference; tree builds",
        "variables",
    )
    def _(ev):
        refs_before = {
            p.name: p.read_text().count("ADLB.PARAMCD")
            for p in s.tree.rglob("*.yaml")
            if "ADLB.PARAMCD" in p.read_text()
        }
        ev.append(f"files referencing ADLB.PARAMCD: {refs_before}")
        s.open("datasets", "adlb")
        row_of(s, "PARAMCD").locator("button[title^='Rename this variable']").click()
        pg.wait_for_timeout(400)
        s.answer("PARMCD", wait=2000)
        ev.append(f"status: {s.status()}")

        def code_only(text):  # YAML comments are free text, not references
            return "\n".join(ln.split(" #")[0] for ln in text.splitlines())

        left = [
            p.name
            for p in s.tree.rglob("*.yaml")
            if "ADLB.PARAMCD" in code_only(p.read_text())
        ]
        ev.append(f"still referencing old name: {left}")
        expect(not left, "all references rewritten")
        expect("PARMCD" in s.col_values("name"), "table shows new name")
        code, body = s.srv.status_of("/api/render/xml")
        expect(code == 200, f"builds ({code}: {body[:200]})")

    @s.case(
        "V-07",
        "Origin: '+ cite several documents' saves origin.documents and builds two def:DocumentRef",
        "variables",
    )
    def _(ev):
        s.open("datasets", "dm")
        row_of(s, "SUBJID").locator("td[data-col=origin] button.origin-chip").click()
        pg.wait_for_timeout(400)
        m = s.modal()
        m.locator(
            ".field-row:has(> label:text-is('Origin Type')) select"
        ).select_option("Collected")
        m.locator(".field-row:has(> label:text-is('Source')) select").select_option(
            "Investigator"
        )
        m.locator("button:has-text('cite several documents')").click()
        pg.wait_for_timeout(400)
        rows = m.locator(".table-list tbody tr")
        ev.append(f"document rows: {rows.count()}")
        for i, pages in enumerate(["3", "7"]):
            rows.nth(i).locator("td[data-col=ref] input").fill("acrf")
            rows.nth(i).locator("td[data-col=pages] input").fill(pages)
        pg.wait_for_timeout(300)
        s.modal_click("Done")
        s.save()
        text = s.file("datasets/dm.yaml")
        block = text[text.find('name: "SUBJID"') :][:400]
        ev.append(block.replace("\n", "⏎")[:300])
        expect("documents:" in block and "pages:" in block, "origin.documents on disk")
        xml = s.srv.get("/api/render/xml", raw=True)
        item = xml[xml.find('ItemDef OID="IT.DM.SUBJID"') :]
        item = item[: item.find("</ItemDef>")]
        ev.append(f"DocumentRef in IT.DM.SUBJID: {item.count('<def:DocumentRef')}")
        expect(item.count("<def:DocumentRef") == 2, "two def:DocumentRef")

    @s.case(
        "V-08",
        "Page type: a bookmark named 12 is built as a NamedDestination; auto writes no key",
        "variables",
    )
    def _(ev):
        def origin():
            s.open("datasets", "dm")
            row_of(s, "ARMCD").locator("td[data-col=origin] button.origin-chip").click()
            pg.wait_for_timeout(400)
            return s.modal()

        def field(m, label, tag):
            return m.locator(f".field-row:has(> label:text-is('{label}')) {tag}").first

        def page_ref():
            xml = s.srv.get("/api/render/xml", raw=True)
            item = xml[xml.find('ItemDef OID="IT.DM.ARMCD"') :]
            item = item[: item.find("</ItemDef>")]
            return re.search(r"<def:PDFPageRef[^>]*>", item).group(0)

        m = origin()
        field(m, "Origin Type", "select").select_option("Collected")
        field(m, "Source", "select").select_option("Investigator")
        field(m, "Document", "input").fill("acrf")
        field(m, "Pages", "input").fill("12")
        field(m, "Page type", "select").select_option("NamedDestination")
        s.modal_click("Done")
        s.save()
        ev.append(f"{s.status()}; {page_ref()}")
        text = " ".join(s.file("datasets/dm.yaml").split())  # the line may wrap
        expect("pages_type: NamedDestination" in text, "saved")
        expect('Type="NamedDestination"' in page_ref(), "built with that type")
        field(origin(), "Page type", "select").select_option("")
        s.modal_click("Done")
        s.save()
        ev.append(f"auto: {page_ref()}")
        expect("pages_type" not in s.file("datasets/dm.yaml"), "no key for auto")
        expect('Type="PhysicalRef"' in page_ref(), "type follows the page number")

    @s.case(
        "V-09",
        "Translations of a variable label and a term decode reach the YAML",
        "variables",
    )
    def _(ev):
        s.open("datasets", "adsl")
        row_of(s, "STUDYID").locator("button[title^='Edit every field']").click()
        pg.wait_for_timeout(500)
        box = s.modal().locator(".row-details-grid details.translations").first
        box.locator("summary").click()
        box.locator("button:has-text('+ Add translation')").click()
        box.get_by_label("Translation 1 language").fill("lt")
        box.get_by_label("Translation 1 text").fill("Tyrimo numeris")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        s.save()
        t = s.file("datasets/adsl.yaml")
        blk = t[t.index('- name: "STUDYID"') : t.index('- name: "USUBJID"')]
        ev.append(blk.replace("\n", " | ")[:400])
        expect(
            re.search(r"translations:\n\s+label:\n\s+lt: .?Tyrimo numeris", blk),
            "variable label translation saved",
        )

        s.open("codelists", "trt01pn")
        pg.locator("button:has-text('Card view')").click()
        pg.wait_for_timeout(500)
        card = pg.locator(".card-list .expr-block").first
        card.locator("details.translations summary").click()
        card.locator("button:has-text('+ Add translation')").click()
        card.get_by_label("Translation 1 language").fill("lt")
        card.get_by_label("Translation 1 text").fill("Placebas")
        s.save()
        t = s.file("codelists/trt01pn.yaml")
        ev.append(t.replace("\n", " | ")[:400])
        expect(
            re.search(r"translations:\n\s+decode:\n\s+lt: .?Placebas", t),
            "term decode translation saved",
        )
        xml = s.srv.get("/api/render/xml", raw=True)
        expect("Tyrimo numeris" in xml and "Placebas" in xml, "both in define.xml")
        # back to the default view for the areas that follow
        pg.locator("button:has-text('Table view')").click()
        pg.wait_for_timeout(300)
