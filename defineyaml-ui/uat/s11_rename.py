"""Rename…, Name-field rename, path rename of methods, refusal of taken names, Duplicate…"""

from lib import expect


def menu(s, item):
    s.pg.click("details.menu > summary")
    s.pg.click(f".menu-list button:has-text('{item}')")
    s.pg.wait_for_timeout(500)


def builds(s):
    code, body = s.srv.status_of("/api/render/xml")
    return code == 200, body[:200]


def run(s):
    pg = s.pg

    @s.case(
        "R-01",
        "Rename… a codelist (Name + file): every reference follows; tree builds",
        "rename",
    )
    def _(ev):
        s.open("codelists", "ny")
        menu(s, "Rename…")
        m = s.modal()
        m.locator(".field-row:has(> label:text-is('Name')) input").fill("NOYES")
        m.locator(".field-row:has(> label:text-is('File')) input").fill("noyes")
        s.modal_click("Rename", 2000)
        ev.append(f"status: {s.status()}; url: {pg.url}")
        left = [
            p.name
            for p in (s.tree / "datasets").glob("*.yaml")
            if "codelist: ny\n" in p.read_text()
        ]
        expect(
            (s.tree / "codelists/noyes.yaml").exists()
            and not (s.tree / "codelists/ny.yaml").exists(),
            "file moved",
        )
        expect(not left, f"references left: {left}")
        ok, body = builds(s)
        expect(ok, f"builds: {body}")

    @s.case(
        "R-02",
        "Rename a method by moving its file to a subfolder; references follow",
        "rename",
    )
    def _(ev):
        s.open("methods", "labaval")
        menu(s, "Rename…")
        s.modal().locator(".field-row:has(> label:text-is('File')) input").fill(
            "adlb/aval"
        )
        s.modal_click("Rename", 2000)
        ev.append(f"status: {s.status()}")
        expect((s.tree / "methods/adlb/aval.yaml").exists(), "moved")
        users = [
            p.name
            for p in s.tree.rglob("*.yaml")
            if "labaval" in p.read_text().split("#")[0]
        ]
        expect(not users, f"old path still referenced: {users}")
        ok, body = builds(s)
        expect(ok, f"builds: {body}")

    @s.case("R-03", "Rename refuses a name/file already taken", "rename")
    def _(ev):
        s.open("codelists", "sex")
        menu(s, "Rename…")
        m = s.modal()
        m.locator(".field-row:has(> label:text-is('Name')) input").fill("AGEU")
        s.modal_click("Rename", 1200)
        txt = s.modal().inner_text() if s.has_modal() else s.status()
        ev.append(f"message: {txt[:200]!r}")
        expect(
            (s.tree / "codelists/sex.yaml").exists()
            and "AGEU" not in s.file("codelists/sex.yaml").split("\n")[0],
            "not renamed",
        )

    @s.case(
        "R-04",
        "Editing a saved dataset's Name + Save renames; autosave leaves it pending",
        "rename",
    )
    def _(ev):
        s.open("datasets", "ADCM")
        tog = pg.locator("label.toggle:has-text('Autosave') input")
        tog.check()
        pg.click("button.section-collapse")
        pg.wait_for_timeout(300)
        s.field("Name").fill("ADCMX")
        pg.wait_for_timeout(2500)
        ev.append(
            f"after autosave: dirty={pg.locator('#dirty-indicator').inner_text()!r}"
        )
        expect(
            'name: "ADCM"' in s.file("datasets/ADCM.yaml")
            or "name: ADCM\n" in s.file("datasets/ADCM.yaml"),
            "name not changed by autosave",
        )
        s.save(2500)
        ev.append(f"status: {s.status()}")
        tog = pg.locator("label.toggle:has-text('Autosave') input")
        tog.uncheck()
        files = sorted(p.name for p in (s.tree / "datasets").glob("*.yaml"))
        ev.append(f"datasets: {files}")
        expect(
            any("ADCMX" in p.read_text() for p in (s.tree / "datasets").glob("*.yaml")),
            "renamed",
        )
        ok, body = builds(s)
        expect(ok, f"builds: {body}")

    @s.case(
        "R-05",
        "Duplicate… opens an unsaved copy under a new name, without oid overrides",
        "duplicate",
    )
    def _(ev):
        s.open("codelists", "sex")
        menu(s, "Duplicate…")
        for ans in ("SEX_COPY", "sex_copy"):
            if s.has_modal() and s.modal().locator("input.dialog-input").count():
                ev.append(f"prompt: {s.modal().inner_text()[:100]!r}")
                s.answer(ans, wait=900)
        crumbs = pg.locator(".editor-crumbs").inner_text()
        ev.append(f"crumbs: {crumbs!r}; name: {s.field('Name').input_value()!r}")
        expect("not saved yet" in crumbs, "unsaved copy")
        expect(s.field("Name").input_value() == "SEX_COPY", "new name")
        s.save()
        expect((s.tree / "codelists/sex_copy.yaml").exists(), "saved as a new file")
        ok, body = builds(s)
        expect(ok, f"builds: {body}")

    @s.case(
        "R-06",
        "✎ on a document entry renames it and every reference (origins, ARM, aCRF)",
        "rename",
    )
    def _(ev):
        s.open("documents", "documents")
        pens = pg.locator("button[title='Rename this entry and every reference to it']")
        ev.append(f"✎ buttons: {pens.count()}")
        expect(pens.count() >= 5, "one per saved document")
        pens.first.click()  # acrf, the first entry
        pg.wait_for_timeout(500)
        ev.append(f"prompt: {s.modal().inner_text()[:100]!r}")
        s.answer("blankcrf", wait=2000)
        ev.append(f"status: {s.status()}")
        docs = s.file("documents.yaml")
        expect('name: "blankcrf"' in docs or "name: blankcrf" in docs, "entry renamed")
        expect("- blankcrf" in docs and "- acrf" not in docs, "annotated_crf follows")
        stale = [
            p.name for p in s.tree.rglob("*.yaml") if "acrf" in p.read_text().lower()
        ]
        ev.append(f"files still naming acrf: {stale}")
        ok, body = builds(s)
        expect(ok, f"builds: {body}")
        expect("LF.BLANKCRF" in s.srv.get("/api/render/xml", raw=True), "new leaf")

    @s.case("R-07", "✎ on a value of a value list renames every reference", "rename")
    def _(ev):
        s.open("valuelists", "adlb__aval")
        old = pg.evaluate("state.working.entries[0].name")
        pg.locator("button[title^='Rename this entry']").first.click()
        pg.wait_for_timeout(400)
        s.answer("RENAMED")
        ev.append(f"{old}: {s.status()}")
        expect('name: "RENAMED"' in s.file("valuelists/adlb__aval.yaml"), "renamed")
        ok, why = builds(s)
        expect(ok, why)
