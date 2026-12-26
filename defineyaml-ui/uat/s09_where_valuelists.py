"""Where clauses (join comment rule) and value lists (Applies-when radio, inline
conditions, variable check)."""

import re

from lib import REPO, expect


def run(s):
    pg = s.pg

    @s.case(
        "W-01",
        "A where clause spanning two datasets needs a Join comment (red until set)",
        "where clauses",
    )
    def _(ev):
        s.open("whereclauses", "alt-week4")
        jc = s.field("Join comment")
        ev.append(f"one dataset: {s.row_state(jc)!r}")
        expect(s.row_state(jc) == "", "fine with one dataset")
        pg.click("button.row-add")
        pg.wait_for_timeout(300)
        row = pg.locator(".table-list tbody tr").last
        row.locator("td[data-col=variable] input").fill("ADSL.SAFFL")
        row.locator("td[data-col=comparator] select").select_option("EQ")
        row.locator("td[data-col=values] input").fill("Y")
        pg.wait_for_timeout(300)
        ev.append(
            f"two datasets, no comment: {s.row_state(jc)!r} {jc.evaluate('e => e.closest(".field-row").innerText')[:160]!r}"
        )
        expect(s.row_state(jc) == "error", "red")
        jc.fill("join-adsl-adlb")
        pg.wait_for_timeout(300)
        expect(s.row_state(jc) == "", "cleared once set")
        s.save()
        ev.append(f"status: {s.status()}")
        expect("Saved" in s.status(), "saved")
        code, body = s.srv.status_of("/api/render/xml")
        expect(code == 200, f"builds: {body[:200]}")

    @s.case(
        "W-02",
        "Condition variable suggests DATASET.VARIABLE; unknown one is amber",
        "where clauses",
    )
    def _(ev):
        s.open("whereclauses", "alt-week24")
        v = s.col("variable").first
        lst = v.get_attribute("list")
        n = pg.locator(f"datalist#{lst} option").count() if lst else 0
        v.fill("ADLB.NOPE")
        pg.wait_for_timeout(200)
        ev.append(f"suggestions={n}; ADLB.NOPE state={s.row_state(v)!r}")
        expect(n > 10 and s.row_state(v) == "warn", "suggested + amber")
        s.discard()

    @s.case(
        "W-03",
        "Value-list entry: switching named ↔ inline keeps each side's value; inline saves a where: list",
        "value lists",
    )
    def _(ev):
        s.open("valuelists", "adlb__aval")
        radios = pg.locator("input[type=radio][value=inline]").first
        named_val = pg.locator(
            ".field-row:has(> label:text-is('Where clause')) input"
        ).first.input_value()
        ev.append(f"named where clause: {named_val!r}")
        radios.check()
        pg.wait_for_timeout(400)
        add = pg.locator("button.row-add").filter(has_text="condition").first
        if add.count():
            add.click()
            pg.wait_for_timeout(300)
        cond = pg.locator("td[data-col=variable] input").first
        cond.fill("ADLB.PARAMCD")
        pg.locator("td[data-col=values] input").first.fill("AST")
        pg.locator("input[type=radio][value=named]").first.check()
        pg.wait_for_timeout(300)
        back = pg.locator(
            ".field-row:has(> label:text-is('Where clause')) input"
        ).first.input_value()
        ev.append(f"back to named: {back!r}")
        expect(back == named_val, "named value kept")
        pg.locator("input[type=radio][value=inline]").first.check()
        pg.wait_for_timeout(300)
        expect(
            pg.locator("td[data-col=variable] input").first.input_value()
            == "ADLB.PARAMCD",
            "inline kept",
        )
        s.save()
        t = s.file("valuelists/adlb__aval.yaml")
        ev.append(t[:400].replace("\n", "⏎"))
        expect(
            "  where:" in t
            and "comparator: EQ" in t
            and "ADLB.PARAMCD" in t
            and "AST" in t,
            "inline where list saved",
        )

    @s.case(
        "W-04",
        "Value list Variable is amber when the dataset has no such saved variable",
        "value lists",
    )
    def _(ev):
        s.open("valuelists", "adlb__aval")
        v = s.field("Variable")
        v.fill("NOPE")
        pg.wait_for_timeout(200)
        ev.append(f"state={s.row_state(v)!r}")
        expect(s.row_state(v) == "warn", "amber")
        s.discard()

    @s.case(
        "W-05",
        "Value-list entry: 'any of several alternatives' saves where: {any: [...]} and builds one def:WhereClauseRef per alternative (OR)",
        "value lists",
    )
    def _(ev):
        s.open("valuelists", "adlb__aval")
        pg.locator("input[type=radio][value=any]").first.check()
        pg.wait_for_timeout(400)
        # The first alternative is seeded with the entry's current where: (W-03 left it
        # inline), the second is a blank named reference.
        alts = pg.locator("fieldset:has(> legend:text-matches('^Alternative'))")
        refs = pg.locator(".field-row:has(> label:text-is('Where clause')) input")
        ev.append(f"alternatives shown: {alts.count()}; named fields: {refs.count()}")
        expect(alts.count() == 2, "two alternatives, seeded from the current where:")
        refs.last.fill("alt-week24")
        pg.wait_for_timeout(300)
        s.save()
        text = s.file("valuelists/adlb__aval.yaml")
        ev.append(text[text.find("where:") :][:120].replace("\n", "⏎"))
        expect("any:" in text and "alt-week24" in text, "where: {any: [...]} on disk")
        ev.append(f"dirty after save: {s.dirty()}")
        expect(not s.dirty(), "clean after save")
        s.open("valuelists", "adlb__aval")
        ev.append(f"dirty after reopening: {s.dirty()}")
        expect(not s.dirty(), "opening an any: entry doesn't dirty the form")
        xml = s.srv.get("/api/render/xml", raw=True)
        vld = xml[xml.find('ValueListDef OID="VL.ADLB.AVAL"') :]
        first_ref = vld[: vld.find("</ItemRef>")]
        n = first_ref.count("WhereClauseRef")
        ev.append(f"WhereClauseRef in the first ItemRef: {n}")
        expect(n == 2, "two def:WhereClauseRef")

    @s.case(
        "W-06",
        "Builder: a condition's Values suggest the variable's codelist codes with decodes; a second value switches EQ to IN; the preview reads the clause",
        "where clauses",
    )
    def _(ev):
        s.open("whereclauses", "alt-week24")
        pg.click("button.row-add:text-is('+ Add condition')")
        pg.wait_for_timeout(300)
        row = pg.locator(".table-list tbody tr").last
        row.locator("td[data-col=variable] input").fill("ADSL.SAFFL")
        row.locator("td[data-col=variable] input").press("Tab")
        pg.wait_for_timeout(700)
        cell = row.locator("td[data-col=values]")
        inp = cell.locator("input.where-values-input")
        lst = inp.get_attribute("list")
        opts = pg.locator(f"datalist#{lst} option").evaluate_all(
            "os => os.map(o => o.value + '=' + o.textContent)"
        )
        ev.append(
            f"suggestions: {opts}; title: {cell.locator('.where-values').get_attribute('title')!r}"
        )
        expect(
            "Y=Yes" in opts and "N=No" in opts, "codes with decodes from codelist NY"
        )
        inp.fill("Y")
        inp.press("Enter")
        inp.fill("N")
        inp.press("Enter")
        pg.wait_for_timeout(300)
        comparator = row.locator("td[data-col=comparator] select").input_value()
        chips = cell.locator(".value-chip").all_inner_texts()
        ev.append(f"chips: {chips}; comparator: {comparator}")
        expect(comparator == "IN", "EQ switched to IN")
        expect(any("Yes" in c for c in chips), "chips show the decode")
        preview = pg.locator(".where-preview").first.inner_text()
        ev.append(f"preview: {preview!r}")
        expect(
            'ADSL.SAFFL in ("Y" (Yes), "N" (No))' in preview, "preview reads the clause"
        )
        inp.fill("Maybe")
        inp.press("Enter")
        pg.wait_for_timeout(300)
        state = s.row_state(inp)
        ev.append(
            f"off-list value: {state!r} {cell.locator('.where-values-note').inner_text()!r}"
        )
        expect(state == "warn", "an off-codelist value is amber")
        cell.locator(".value-chip-x[title='Remove Maybe']").click()
        pg.wait_for_timeout(200)
        s.save()
        text = s.file("whereclauses/alt-week24.yaml")
        ev.append(text.replace("\n", "⏎")[-160:])
        expect(
            re.search(
                r"ADSL\.SAFFL\s+comparator: IN\s+values:\s*(- \"?Y\"?\s+- \"?N\"?|\[\"?Y\"?, \"?N\"?\])",
                text,
            ),
            "saved as IN [Y, N]",
        )

    @s.case(
        "W-07",
        "Builder: ☰ ticks values from the list; with no codelist in the tree the values come from the standard's CT",
        "where clauses",
    )
    def _(ev):
        dm = s.tree / "datasets" / "dm.yaml"
        dm.write_text(re.sub(r"\n  codelist: sex\b", "", dm.read_text(), count=1))
        s.open("whereclauses", "alt-week24")
        pg.click("button.row-add:text-is('+ Add condition')")
        pg.wait_for_timeout(300)
        row = pg.locator(".table-list tbody tr").last
        row.locator("td[data-col=variable] input").fill("DM.SEX")
        row.locator("td[data-col=variable] input").press("Tab")
        pg.wait_for_timeout(900)
        cell = row.locator("td[data-col=values]")
        title = cell.locator(".where-values").get_attribute("title")
        ev.append(f"source: {title!r}")
        expect(title and "CT SEX" in title, "values from the standard's CT SEX")
        cell.locator("button.where-values-pick").click()
        pg.wait_for_timeout(400)
        m = s.modal()
        m.locator(".where-values-picker-row:has(code:text-is('F')) input").check()
        m.locator(".where-values-picker-row:has(code:text-is('M')) input").check()
        s.modal_click("Use these values")
        chips = cell.locator(".value-chip").all_inner_texts()
        comparator = row.locator("td[data-col=comparator] select").input_value()
        ev.append(f"chips: {chips}; comparator: {comparator}")
        expect(
            len(chips) == 2 and comparator == "IN", "two ticked values, comparator IN"
        )
        s.discard()

    @s.case(
        "W-08",
        "Key Sequence on a value's item: saved, built as ItemRef/@KeySequence, removed when cleared",
        "value lists",
    )
    def _(ev):
        # W-06 leaves this clause joining two datasets with no comment (won't build).
        clause = "whereclauses/alt-week24.yaml"
        original = REPO / "defineyaml/examples/define" / clause
        (s.tree / clause).write_text(original.read_text())
        s.open("valuelists", "adlb__aval")
        s.field("Key Sequence").fill("2")
        s.save()
        ev.append(f"status: {s.status()}")
        expect("key_sequence: 2" in s.file("valuelists/adlb__aval.yaml"), "saved")
        xml = s.srv.get("/api/render/xml", raw=True)
        vl = xml[xml.find('ValueListDef OID="VL.ADLB.AVAL"') :]
        vl = vl[: vl.find("</def:ValueListDef>")]
        ev.append(vl[:300])
        expect(vl.count('KeySequence="2"') == 1, "in the XML, on one ItemRef")
        s.field("Key Sequence").fill("")
        s.save()
        text = s.file("valuelists/adlb__aval.yaml")
        expect("key_sequence" not in text, "key gone once cleared")
