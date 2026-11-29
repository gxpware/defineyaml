"""Standards editor, standards folder, scaffolding from IG/CT CSVs, IG hints on variables,
add variables from standards, missing codelists, study editor."""

from lib import expect


def run(s):
    pg = s.pg
    holder = {}

    @s.case(
        "T-01",
        "Standards: Name and Publishing Set are drop-downs; folder status shows the CSV count",
        "standards",
    )
    def _(ev):
        s.open("standards", "standards")
        status = pg.locator(
            "#editor-body .field-hint:has-text('CSV file')"
        ).first.inner_text()
        ev.append(f"folder status: {status!r}")
        expect("✓" in status, "folder resolves")
        sel = pg.locator(".table-list td[data-col=name] select").first
        ev.append(f"name options: {sel.locator('option').count()}")
        expect(sel.count() == 1 and sel.locator("option").count() > 3, "Name drop-down")
        expect(
            pg.locator(".table-list td[data-col=publishing_set] select").count() >= 1,
            "Publishing set drop-down",
        )

    @s.case(
        "T-02",
        "A missing folder shows ⚠ with 'Create this folder', which creates it",
        "standards",
    )
    def _(ev):
        s.open("standards", "standards")
        import shutil

        shutil.rmtree(
            s.tree.parent / "uat-new-folder", ignore_errors=True
        )  # from an earlier run
        f = s.field("Local CSV standards folder")
        holder["orig"] = f.input_value()
        f.fill("../uat-new-folder")
        s.save()
        pg.wait_for_timeout(1000)
        btn = pg.locator("button:text-is('Create this folder')")
        line = pg.locator("#editor-body .field-hint").first.inner_text()
        ev.append(f"right after Save: button={btn.count()} status line={line[:90]!r}")
        expect(
            btn.count() == 1,
            "status + button update after Save (design log: 'catches up after that save')",
        )

    @s.case("T-02b", "…after a reload, 'Create this folder' creates it", "standards")
    def _(ev):
        try:
            s.open("standards", "standards")
            pg.wait_for_timeout(1500)
            btn = pg.locator("button:text-is('Create this folder')")
            ev.append(
                f"file: {[l for l in s.file('standards.yaml').splitlines() if 'folder' in l]}; "
                f"api: {s.srv.get('/api/standards/config')}; status: {s.status()!r}"
            )
            ev.append(f"after reload: button={btn.count()}")
            expect(btn.count() == 1, "offered")
            btn.click()
            pg.wait_for_timeout(1000)
            expect((s.tree.parent / "uat-new-folder").is_dir(), "created")
        finally:
            s.open("standards", "standards")
            s.field("Local CSV standards folder").fill(holder["orig"])
            s.save()

    @s.case(
        "T-03",
        "+ Add standard from local folder adds an entry with its CSV",
        "standards",
    )
    def _(ev):
        s.open("standards", "standards")
        pg.click("button:text-is('+ Add standard from local folder')")
        pg.wait_for_timeout(500)
        sel = (
            pg.locator("#editor-body select")
            .filter(has=pg.locator("option:has-text('.csv'), option[value$='.csv']"))
            .first
        )
        opts = sel.locator("option").evaluate_all("os => os.map(o => o.value)")
        ev.append(f"files: {opts}")
        sel.select_option(opts[-1])
        pg.click("#editor-body button:text-is('Add')")
        pg.wait_for_timeout(500)
        files = s.col_values("standards_file")
        ev.append(f"standards_file column: {files}")
        expect(opts[-1] in files, "entry added")
        s.discard()

    @s.case(
        "T-04",
        "New dataset from SDTMIG DM: all standard variables, XSD class, standard set",
        "scaffold",
    )
    def _(ev):
        s.go("")
        pg.click("button.kind-add[title='New dataset']")
        pg.wait_for_timeout(600)
        m = s.modal()
        opts = m.locator("select").first.locator("option").all_inner_texts()
        m.locator("select").first.select_option(
            label=next(o for o in opts if o.startswith("SDTMIG"))
        )
        pg.wait_for_timeout(700)
        m.locator("select").nth(1).select_option("DM")
        m.locator("input[placeholder^='Dataset name']").fill("DM2")
        m.locator("input[placeholder^='File name']").fill("dm2")
        s.modal_click("Create dataset", 2000)
        t = s.file("datasets/dm2.yaml")
        n = t.count("- name:")
        ev.append(
            f"variables: {n}; class line: {[ln for ln in t.splitlines() if ln.startswith('class')]}"
        )
        expect(n == 32, "32 DM variables")
        expect("class: SPECIAL PURPOSE" in t, "XSD class")

    @s.case(
        "T-05",
        "+ Add variable(s) from standards: filter, tick, add with SAS name + Role",
        "scaffold",
    )
    def _(ev):
        s.open("datasets", "dm")
        pg.click("button:text-is('+ Add variable(s) from standards')")
        pg.wait_for_timeout(1200)
        m = s.modal()
        m.locator("select").nth(1).select_option(label="AE") if m.locator("select").nth(
            1
        ).locator("option:text-is('AE')").count() else None
        m.locator("input[placeholder^='Search name']").fill("AETERM")
        pg.wait_for_timeout(900)
        m.locator("input[type=checkbox]").first.check()
        ev.append(f"overlay: {m.inner_text()[:300]!r}")
        s.modal().locator("button.primary").last.click()
        pg.wait_for_timeout(800)
        row = pg.locator(".table-list tbody tr").last
        name = row.locator("td[data-col=name] input").input_value()
        role = row.locator("td[data-col=role] input").input_value()
        ev.append(f"added: {name} role={role!r}")
        expect(name == "AETERM" and role, "added with role")
        s.discard()

    @s.case("T-06", "ⓘ Standard opens the IG definition for a variable", "IG hints")
    def _(ev):
        s.open("datasets", "dm")
        chip = pg.locator(
            ".table-list td[data-col=__standard] button.origin-chip"
        ).first
        ev.append(f"chip: {chip.inner_text()!r}")
        chip.click()
        pg.wait_for_timeout(500)
        txt = s.modal().inner_text()
        ev.append(f"overlay: {txt[:200]!r}")
        expect("SDTMIG" in txt and "Identifier" in txt, "definition shown")

    @s.case(
        "T-07",
        "Codelist turns amber when it differs from the IG; fixing it clears",
        "IG hints",
    )
    def _(ev):
        s.open("datasets", "dm")
        names = s.col_values("name")
        cell = (
            pg.locator(".table-list tbody tr")
            .nth(names.index("SEX"))
            .locator("td[data-col=codelist] input")
        )
        ev.append(f"SEX codelist: {cell.input_value()!r} state={s.row_state(cell)!r}")
        cell.fill("AGEU")
        pg.wait_for_timeout(300)
        st = s.row_state(cell)
        ev.append(f"AGEU → {st!r}")
        expect(st == "warn", "amber")
        cell.fill("SEX")
        pg.wait_for_timeout(300)
        expect(s.row_state(cell) == "", "clears")
        s.discard()

    @s.case("T-08", "Role field suggests the IG's role for the variable", "IG hints")
    def _(ev):
        s.open("datasets", "dm")
        names = s.col_values("name")
        cell = (
            pg.locator(".table-list tbody tr")
            .nth(names.index("USUBJID"))
            .locator("td[data-col=role] input")
        )
        lst = cell.get_attribute("list")
        opts = (
            pg.locator(f"datalist#{lst} option").evaluate_all(
                "os => os.map(o => o.value)"
            )
            if lst
            else []
        )
        ev.append(f"role suggestions: {opts}")
        expect("Identifier" in opts, "suggested")

    @s.case(
        "T-09",
        "'Add referenced-but-missing codelists' creates them from CT",
        "scaffold",
    )
    def _(ev):
        s.open("datasets", "dm")
        names = s.col_values("name")
        cell = (
            pg.locator(".table-list tbody tr")
            .nth(names.index("SEX"))
            .locator("td[data-col=codelist] input")
        )
        cell.fill("AESEV")
        s.save()
        (s.tree / "codelists/aesev.yaml").rename(s.tree / "codelists/aesev.bak")
        try:
            s.go("")
            pg.click("button.kind-add[title='New codelist']")
            pg.wait_for_timeout(900)
            btn = s.modal().locator("button:has-text('referenced-but-missing')")
            ev.append(
                f"button: {btn.all_inner_texts()}; hints: {s.modal().locator('.field-hint').all_inner_texts()[:3]}"
            )
            expect(btn.count() == 1, "offered")
            btn.click()
            pg.wait_for_timeout(1500)
            ev.append(f"status: {s.status()}")
            expect((s.tree / "codelists/aesev.yaml").exists(), "AESEV created from CT")
        finally:
            if (s.tree / "codelists/aesev.bak").exists():
                (s.tree / "codelists/aesev.bak").unlink()

    @s.case("T-10", "Study editor: Context select and define-level comment", "study")
    def _(ev):
        s.open("study", "study")
        sel = pg.locator(".field-row:has(> label:text-is('Context')) select")
        opts = sel.locator("option").all_inner_texts() if sel.count() else []
        ev.append(f"context options: {opts}")
        expect("Submission" in opts and "Other" in opts, "select")
        sel.select_option("Other")
        s.save()
        expect("context: Other" in s.file("study.yaml"), "saved")
