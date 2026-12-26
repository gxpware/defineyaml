"""Analysis results (ARM): result fields, analysis datasets, records-used radio, join
comment, documentation, programming code, required-field flags."""

from lib import REPO, expect


def run(s):
    pg = s.pg

    @s.case(
        "A-01",
        "Result form shows datasets, records used, documentation and programming code",
        "analysis results",
    )
    def _(ev):
        s.open("analysis_results", "t14-2-1")
        txt = pg.locator("#editor-body").inner_text()
        found = {
            k: k in txt
            for k in (
                "Analysis datasets",
                "Records used",
                "Join comment",
                "Documentation",
                "Programming code",
                "Analysis Reason",
                "Analysis Purpose",
            )
        }
        ev.append(f"{found}")
        expect(all(found.values()), "all sections present")

    @s.case(
        "A-02",
        "Analysis Reason / Purpose suggest the ARM values but accept free text",
        "analysis results",
    )
    def _(ev):
        s.open("analysis_results", "t14-2-1")
        r = (
            s.col("reason").first
            if s.col("reason").count()
            else pg.locator(
                ".field-row:has(> label:text-is('Analysis Reason')) input"
            ).first
        )
        lst = r.get_attribute("list")
        opts = (
            pg.locator(f"datalist#{lst} option").evaluate_all(
                "os => os.map(o => o.value)"
            )
            if lst
            else []
        )
        ev.append(f"reason suggestions: {opts}")
        expect(opts, "suggestions")
        r.fill("MY OWN REASON")
        pg.wait_for_timeout(200)
        expect(s.row_state(r) == "", "free text accepted")
        s.save()
        expect("MY OWN REASON" in s.file("analysis-results/t14-2-1.yaml"), "saved")

    @s.case(
        "A-03",
        "A result with no analysis dataset is flagged; define.xml requires one",
        "analysis results",
    )
    def _(ev):
        s.open("analysis_results", "t14-2-1")
        pg.click("button.row-add:text-is('+ Add result')")
        pg.wait_for_timeout(400)
        txt = pg.locator("#editor-body").inner_text()
        hit = [
            ln
            for ln in txt.splitlines()
            if "dataset" in ln.lower()
            and ("require" in ln.lower() or "no analysis" in ln.lower())
        ]
        ev.append(f"flag lines: {hit[:3]}")
        expect(hit, "flagged")
        s.discard()

    @s.case(
        "A-04",
        "Records used: all / named where clause / conditions here",
        "analysis results",
    )
    def _(ev):
        s.open("analysis_results", "t14-2-1")
        modes = pg.locator(
            "input[type=radio][value=all], input[type=radio][value=named], input[type=radio][value=inline]"
        )
        vals = modes.evaluate_all("rs => rs.map(r => r.value + (r.checked ? '*' : ''))")
        ev.append(f"radios: {vals}")
        expect(
            {"all", "named", "inline"} <= {v.rstrip("*") for v in vals}, "three modes"
        )
        pg.locator("input[type=radio][value=all]").first.check()
        pg.wait_for_timeout(300)
        s.save()
        ev.append(f"status: {s.status()}")
        expect("Saved" in s.status(), "saved")

    @s.case(
        "A-05",
        "Programming code: inline code and submitted program files can be given together",
        "analysis results",
    )
    def _(ev):
        s.open("analysis_results", "t14-2-1")
        box = pg.locator("fieldset:has(> legend:text-is('Programming code'))").first
        expect(box.locator("input[type=radio]").count() == 0, "no either/or")
        box.locator("button.row-add:has-text('Add document reference')").click()
        pg.wait_for_timeout(400)
        ref = box.locator("td[data-col='ref'] input, td[data-col='ref'] select").first
        ref.fill("sap")
        ref.press("Tab")
        expect("proc mixed" in box.locator("textarea").input_value(), "code kept")
        s.save()
        ev.append(f"status: {s.status()}")
        text = s.file("analysis-results/t14-2-1.yaml")
        pc = text.split("programming_code:", 1)[1].split("- name:", 1)[0]
        ev.append(pc)
        expect("code: |" in pc and "sap" in pc, "both saved")

    @s.case(
        "A-06", "Untouched analysis result saves byte-identical", "analysis results"
    )
    def _(ev):
        # Earlier cases edited it: start again from the example file.
        src = (
            REPO / "defineyaml/examples/define/analysis-results/t14-2-1.yaml"
        ).read_text()
        (s.tree / "analysis-results/t14-2-1.yaml").write_text(src)
        s.open("analysis_results", "t14-2-1")
        pg.click(".editor-actions button.primary:text-is('Save')")
        pg.wait_for_timeout(1200)
        expect(s.file("analysis-results/t14-2-1.yaml") == src, "byte-identical")
