"""Linked codelists (LBTEST/LBTESTCD), sorting and auto-rank - the user's request of
2026-11-29, end to end through the UI."""

from lib import expect

LINK = "Values from another codelist's Decodes (linked - DefineYAML)"


def ct_dialog(s, values):
    pg = s.pg
    s.go("")
    pg.click("button.kind-add[title='New codelist']")
    pg.wait_for_timeout(500)
    pg.locator(".modal-body select").first.select_option("CDISC/NCI SDTM")
    pg.wait_for_timeout(300)
    for v in values:
        pg.fill(".modal-body input[placeholder^='Filter codelists']", v)
        pg.wait_for_timeout(900)
        pg.locator(f".modal-body label:has(b:text-is('{v}')) input").check()
        pg.wait_for_timeout(400)
    pg.wait_for_timeout(600)


def create(s):
    s.pg.click(".modal-body button.primary:has-text('Create')")
    s.pg.wait_for_timeout(1800)


def linked_values(s):
    return [
        x.inner_text() for x in s.pg.locator(".link-terms tbody td:nth-child(2)").all()
    ]


def run(s):
    pg = s.pg

    @s.case(
        "LK-01",
        "A TEST/TESTCD pair picked together is offered linked (ticked)",
        "linked: add",
    )
    def _(ev):
        ct_dialog(s, ["LBTEST", "LBTESTCD"])
        boxes = pg.locator(".modal-body label.link-adopt")
        ev.append(f"link boxes: {boxes.all_inner_texts()}")
        expect(
            boxes.count() == 1 and "Link to LBTESTCD" in boxes.first.inner_text(),
            "one box on LBTEST",
        )
        expect(boxes.first.locator("input").is_checked(), "ticked")
        expect(
            pg.locator(".modal-body :text('Terms follow LBTESTCD.')").count() == 1,
            "term picker replaced",
        )
        create(s)  # LK-02 checks the result (the runner closes dialogs between cases)

    @s.case(
        "LK-02",
        "Create links LBTEST → LBTESTCD, keeping LBTEST's submission values",
        "linked: add",
    )
    def _(ev):
        ev.append(f"status: {s.status()}")
        expect("Linked: lbtest → LBTESTCD" in s.status(), "status")
        t = s.file("codelists/lbtest.yaml")
        expect("linked_to" in t and "terms" not in t, "link only")
        cd = s.file("codelists/lbtestcd.yaml")
        expect(
            "Albumin" in cd and "Measurement" not in cd, "decodes = submission values"
        )

    @s.case("LK-03", "Unticking the box creates the pair independently", "linked: add")
    def _(ev):
        ct_dialog(s, ["VSTEST", "VSTESTCD"])
        pg.locator(".modal-body label.link-adopt input").uncheck()
        pg.wait_for_timeout(300)
        create(s)
        t = s.file("codelists/vstest.yaml")
        expect("linked_to" not in t and "Systolic Blood Pressure" in t, "independent")

    @s.case(
        "LK-04",
        "Adding one list whose partner is already in the tree offers the link",
        "linked: add",
    )
    def _(ev):
        ct_dialog(s, ["EGTESTCD"])
        create(s)
        ct_dialog(s, ["EGTEST"])
        boxes = pg.locator(".modal-body label.link-adopt")
        ev.append(f"boxes: {boxes.all_inner_texts()}")
        expect(boxes.count() == 1 and "EGTESTCD" in boxes.first.inner_text(), "offered")
        create(s)
        expect("linked_to" in s.file("codelists/egtest.yaml"), "linked")

    @s.case(
        "LK-05",
        "Link an existing sponsor pair via Codelist kind (name pair preselected)",
        "linked: edit",
    )
    def _(ev):
        s.open("codelists", "trt01p")
        pg.locator(f'select:has(option:text-is("{LINK}"))').select_option(label=LINK)
        pg.wait_for_timeout(1500)
        chosen = pg.locator(".link-candidate.is-chosen")
        ev.append(
            f"preselected: {chosen.all_inner_texts()}; summary: {pg.locator('.link-summary').inner_text()}"
        )
        expect(
            chosen.count() == 1
            and "TRT01PN" in chosen.inner_text()
            and "name pair" in chosen.inner_text(),
            "TRT01PN",
        )
        pg.click(".modal-body button.primary:has-text('Link')")
        pg.wait_for_timeout(1800)
        ev.append(f"values: {linked_values(s)}")
        expect(linked_values(s) == ["Placebo", "Drug X 10 mg"], "source order")
        expect("terms" not in s.file("codelists/trt01p.yaml"), "no terms stored")

    @s.case(
        "LK-06",
        "Link an existing CT pair keeping this list's values (adopt by NCI code)",
        "linked: edit",
    )
    def _(ev):
        s.open("codelists", "vstest")
        pg.click(".link-row button:has-text('Link to…')")
        pg.wait_for_timeout(1500)
        if pg.locator(".link-candidate.is-chosen").count() == 0:
            pg.locator(".link-candidate:has(b:text-is('VSTESTCD')) input").check()
            pg.wait_for_timeout(1000)
        ev.append(f"summary: {pg.locator('.link-summary').inner_text()}")
        expect(
            pg.locator(".modal-body label.link-adopt input").is_checked(),
            "keep values ticked",
        )
        pg.click(".modal-body button.primary:has-text('Link')")
        pg.wait_for_timeout(1800)
        ev.append(f"status: {s.status()}")
        cd = s.file("codelists/vstestcd.yaml")
        expect(
            "Systolic Blood Pressure Measurement" not in cd
            and "Systolic Blood Pressure" in cd,
            "adopted",
        )

    @s.case(
        "LK-07",
        "The source shows who links to it; the name links there; no 'Link to…'",
        "linked: visible",
    )
    def _(ev):
        s.open("codelists", "lbtestcd")
        row = pg.locator(".link-row").inner_text()
        ev.append(f"row: {row!r}")
        expect("LBTEST takes its values" in row, "dependent named")
        expect(
            pg.locator(".link-row button:has-text('Link to…')").count() == 0,
            "no Link on a source",
        )
        pg.click(".link-row button.link-btn:has-text('LBTEST')")
        pg.wait_for_timeout(1300)
        expect(pg.url.endswith("#/codelists/lbtest"), "navigates")
        banner = pg.locator(".link-banner").inner_text()
        ev.append(f"banner: {banner[:160]!r}")
        expect(
            "Decodes of LBTESTCD" in banner
            and "Unlink" in banner
            and "Change source" in banner,
            "banner + actions",
        )

    @s.case(
        "LK-08",
        "Edit the decode once in LBTESTCD; LBTEST and define.xml follow",
        "linked: one place",
    )
    def _(ev):
        s.open("codelists", "lbtestcd")
        dec = s.col("decode")
        dec.nth(s.col_values("decode").index("Albumin")).fill("Albumin (serum)")
        s.save()
        s.open("codelists", "lbtest")
        ev.append(f"LBTEST: {linked_values(s)}")
        expect("Albumin (serum)" in linked_values(s), "follows")
        xml = s.srv.get("/api/render/xml", raw=True)
        blk = xml[xml.index('Name="LBTEST"') :]
        blk = blk[: blk.index("</CodeList>")]
        expect('<EnumeratedItem CodedValue="Albumin (serum)"' in blk, "define.xml")
        expect("linked" not in xml.lower(), "no trace of the link in define.xml")
        chk = s.srv.get("/api/check")
        ev.append(f"check: build_error={chk['build_error']} xsd={chk['xsd']}")
        expect(chk["build_error"] is None and chk["xsd"] == [], "valid")
        html = s.srv.get("/api/render/html", raw=True)
        expect("Albumin (serum)" in html, "define.html")

    @s.case(
        "LK-09",
        "Renaming the source (Name field + Save) keeps the link",
        "linked: one place",
    )
    def _(ev):
        s.open("codelists", "lbtestcd")
        s.field("Name").fill("LBTCD")
        s.save(2200)
        ev.append(f"status: {s.status()}")
        expect(
            '"LBTCD"' in s.file("codelists/lbtest.yaml")
            or "LBTCD" in s.file("codelists/lbtest.yaml"),
            "rewritten",
        )
        s.open("codelists", "lbtest")
        expect(
            "Decodes of LBTCD" in pg.locator(".link-banner").inner_text(),
            "banner follows",
        )

    @s.case("LK-10", "Unlink copies the values in as editable terms", "linked: unlink")
    def _(ev):
        s.open("codelists", "lbtest")
        pg.click(".link-banner button:has-text('Unlink')")
        pg.wait_for_timeout(500)
        s.modal_click("Unlink", 1800)
        msgs = s.status()
        ev.append(
            f"status: {msgs!r}; dirty after reload: {s.dirty()} {pg.locator('#dirty-indicator').inner_text()!r}"
        )
        expect(
            "Unlinked - 3 term(s)" in msgs,
            "Unlink's confirmation is shown (not replaced by the CT-alignment note)",
        )
        t = s.file("codelists/lbtest.yaml")
        expect("linked_to" not in t and t.count("- code:") == 3, "3 own terms on disk")
        expect(
            s.col_values("code")
            == ["Albumin (serum)", "Alanine Aminotransferase", "Glucose"],
            "editable",
        )

    @s.case(
        "LK-11",
        "Guards: linked lists aren't offered as sources; unsaved list must be saved first",
        "linked: guards",
    )
    def _(ev):
        s.open("codelists", "sex")
        pg.click(".link-row button:has-text('Link to…')")
        pg.wait_for_timeout(1500)
        names = [x.inner_text() for x in pg.locator(".link-candidate b").all()]
        ev.append(f"candidates for SEX: {names}")
        expect(
            "TRT01P" not in names and "EGTEST" not in names and "SEX" not in names,
            "excluded",
        )
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(300)
        s.go("")
        pg.click("button.kind-add[title='New codelist']")
        pg.wait_for_timeout(500)
        pg.click(".modal-body button:has-text('Blank codelist')")
        pg.wait_for_timeout(900)
        if s.has_modal() and s.modal().locator("input.dialog-input").count():
            s.answer("uatblank")
        pg.locator(f'select:has(option:text-is("{LINK}"))').select_option(label=LINK)
        pg.wait_for_timeout(600)
        msg = s.modal().inner_text() if s.has_modal() else ""
        ev.append(f"dialog: {msg[:140]!r}")
        expect("Save this codelist first" in msg, "save-first")

    @s.case(
        "LK-12",
        "Sort terms by any column asc/desc (blanks last); file follows",
        "sorting",
    )
    def _(ev):
        s.open("codelists", "aesev")
        pg.click("button.row-add:text-is('+ Add term')")
        pg.wait_for_timeout(300)
        s.col("code").last.fill("UNK")
        s.col("code").last.press("Tab")  # commit (re-renders the row) before Decode
        pg.wait_for_timeout(300)
        s.col("decode").last.fill("Unknown")
        s.col("decode").last.press("Tab")  # Decode commit re-renders too (see C-04b)
        pg.wait_for_timeout(300)
        s.col("rank").last.fill("4")  # AESEV is ranked; rank is all-or-none
        s.col("decode").last.press("Tab")
        pg.wait_for_timeout(300)
        seen = {}
        for col, d in (
            ("decode", "asc"),
            ("decode", "desc"),
            ("nci_code", "asc"),
            ("nci_code", "desc"),
            ("code", "asc"),
        ):
            pg.click(f"th[data-col='{col}'] button.th-sort")
            pg.wait_for_timeout(250)
            seen[f"{col} {d}"] = s.col_values("code")
            ev.append(f"{col} {d}: {seen[f'{col} {d}']}")
        expect(
            seen["decode asc"] == ["MILD", "MODERATE", "SEVERE", "UNK"], "decode asc"
        )
        expect(
            seen["decode desc"] == ["UNK", "SEVERE", "MODERATE", "MILD"], "decode desc"
        )
        expect(
            seen["nci_code asc"][-1] == "UNK" and seen["nci_code desc"][-1] == "UNK",
            "blank NCI last both ways",
        )
        expect(seen["nci_code desc"][:3] == ["SEVERE", "MODERATE", "MILD"], "nci desc")
        ev.append(
            f"new row before save: {[c.input_value() for c in pg.locator('.table-list tbody tr').last.locator('input').all()]}"
        )
        s.save()
        ev.append(
            f"save: status={s.status()!r} errors={pg.locator('#error-box').inner_text()[:300]!r}"
        )
        order = [
            ln.split('"')[1]
            for ln in s.file("codelists/aesev.yaml").splitlines()
            if ln.startswith("- code:")
        ]
        ev.append(f"file: {order}")
        expect(order == seen["code asc"], "file order = table order")

    @s.case(
        "LK-13",
        "Rank = row order numbers the terms; Clear ranks removes them",
        "auto-rank",
    )
    def _(ev):
        s.open("codelists", "aesev")
        pg.click("th[data-col='decode'] button.th-sort")
        pg.wait_for_timeout(250)
        pg.click("button:has-text('Rank = row order')")
        pg.wait_for_timeout(250)
        ev.append(f"ranks: {list(zip(s.col_values('code'), s.col_values('rank')))}")
        s.save()
        pairs, code = [], None
        for ln in s.file("codelists/aesev.yaml").splitlines():
            if ln.startswith("- code:"):
                code = ln.split('"')[1]
            if ln.strip().startswith("rank:"):
                pairs.append((code, int(ln.split(":")[1])))
        ev.append(f"file: {pairs}")
        expect(
            pairs == [("MILD", 1), ("MODERATE", 2), ("SEVERE", 3), ("UNK", 4)], "1..4"
        )
        pg.click("button:has-text('Clear ranks')")
        pg.wait_for_timeout(250)
        s.save()
        expect("rank:" not in s.file("codelists/aesev.yaml"), "cleared")

    @s.case(
        "LK-14",
        "A sort is a real reorder: the linked list follows the source's new order",
        "sorting",
    )
    def _(ev):
        s.open("codelists", "trt01pn")
        pg.click("th[data-col='decode'] button.th-sort")
        pg.wait_for_timeout(250)
        s.save()
        s.open("codelists", "trt01p")
        ev.append(f"TRT01P now: {linked_values(s)}")
        expect(linked_values(s) == ["Drug X 10 mg", "Placebo"], "follows source order")
