"""Save fidelity: comments/format kept, Form/JSON, invalid JSON, server-side validation,
cleared fields drop their line, open→Save leaves every untouched file identical."""

import json

from lib import expect


def run(s):
    pg = s.pg

    @s.case(
        "S-01", "An edit keeps every comment and untouched line of the file", "save"
    )
    def _(ev):
        before = s.file("datasets/adsl.yaml")
        s.open("datasets", "adsl")
        pg.click("button.section-collapse")  # metadata starts collapsed (has variables)
        pg.wait_for_timeout(300)
        s.field("Structure").fill("One record per subject (UAT)")
        s.save()
        after = s.file("datasets/adsl.yaml")
        changed = [
            (a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b
        ]
        ev.append(f"changed lines: {changed}")
        expect(len(before.splitlines()) == len(after.splitlines()), "same line count")
        expect(
            len(changed) == 1 and "UAT" in changed[0][1], "only the edited line changed"
        )
        expect(before.count("#") == after.count("#"), "comments kept")

    @s.case("S-02", "JSON view edits round-trip into the form and to disk", "save")
    def _(ev):
        s.open("codelists", "sex")
        pg.click(".segmented button:text-is('JSON')")
        pg.wait_for_timeout(400)
        ta = pg.locator("#editor-body textarea.code")
        data = json.loads(ta.input_value())
        data["label"] = "Sex via JSON"
        ta.fill(json.dumps(data, indent=2))
        pg.click(".segmented button:text-is('Form')")
        pg.wait_for_timeout(500)
        ev.append(f"form label after switch: {s.field('Label').input_value()}")
        expect(s.field("Label").input_value() == "Sex via JSON", "form shows JSON edit")
        s.save()
        expect("Sex via JSON" in s.file("codelists/sex.yaml"), "written")

    @s.case("S-03", "Invalid JSON is refused when switching back to Form", "save")
    def _(ev):
        s.open("codelists", "sex")
        pg.click(".segmented button:text-is('JSON')")
        pg.wait_for_timeout(300)
        pg.locator("#editor-body textarea.code").fill('{"name": "SEX", oops')
        pg.click(".segmented button:text-is('Form')")
        pg.wait_for_timeout(500)
        ev.append(f"status: {s.status()}")
        expect(pg.locator("#editor-body textarea.code").count() == 1, "stayed in JSON")
        expect(s.status().strip() != "", "message shown")
        s.discard()

    @s.case(
        "S-04",
        "An invalid save is rejected with the error shown; file untouched",
        "save",
    )
    def _(ev):
        before = s.file("codelists/sex.yaml")
        s.open("codelists", "sex")
        pg.click(".segmented button:text-is('JSON')")
        pg.wait_for_timeout(300)
        ta = pg.locator("#editor-body textarea.code")
        data = json.loads(ta.input_value())
        data["type"] = "bogus-type"
        ta.fill(json.dumps(data))
        s.save()
        err = pg.locator("#error-box").inner_text()
        ev.append(f"error box: {err[:200]!r}; status: {s.status()!r}")
        expect(err.strip() and "type" in err.lower(), "field error shown")
        expect(s.file("codelists/sex.yaml") == before, "file untouched")
        s.discard()

    @s.case("S-05", "Clearing an optional field removes its line from the YAML", "save")
    def _(ev):
        s.open("codelists", "aesev")
        s.field("NCI Code").fill("")
        s.save()
        top = [
            ln
            for ln in s.file("codelists/aesev.yaml").splitlines()
            if ln.startswith("nci_code")
        ]
        ev.append(f"top-level nci_code lines: {top}")
        expect(not top, "line removed")

    @s.case(
        "S-06",
        "Open → Save without edits leaves each file byte-identical (all kinds)",
        "save",
    )
    def _(ev):
        items = []
        for kind in (
            "datasets",
            "codelists",
            "methods",
            "comments",
            "whereclauses",
            "valuelists",
            "analysis_results",
        ):
            for it in s.srv.get(f"/api/kinds/{kind}/items"):
                items.append((kind, it["key"]))
        items += [
            ("study", "study"),
            ("standards", "standards"),
            ("documents", "documents"),
        ]
        changed, dirty_on_open = [], []
        snap = {p: p.read_bytes() for p in s.tree.rglob("*.yaml")}
        for kind, key in items:
            s.open(kind, key, wait=900)
            if s.dirty():
                dirty_on_open.append(
                    f"{kind}/{key}: {pg.locator('#dirty-indicator').inner_text()}"
                )
            pg.click(".editor-actions button.primary:text-is('Save')")
            pg.wait_for_timeout(700)
        for p, b in snap.items():
            if p.read_bytes() != b:
                changed.append(str(p.relative_to(s.tree)))
        ev.append(f"opened+saved {len(items)} objects")
        ev.append(f"dirty right after opening: {dirty_on_open}")
        ev.append(f"files changed by an untouched save: {changed}")
        expect(not changed, "no file changed")

    @s.case(
        "S-07",
        "Live validation: required Name red, 40+ char label amber, bad variable name amber",
        "save",
    )
    def _(ev):
        s.open("datasets", "adsl")
        pg.click("button.section-collapse")
        pg.wait_for_timeout(300)
        lab = s.field("Label")
        lab.fill("x" * 45)
        ev.append(f"label 45 chars: {s.row_state(lab)}")
        expect(s.row_state(lab) == "warn", "amber")
        nm = s.field("Name")
        nm.fill("")
        ev.append(f"empty name: {s.row_state(nm)}")
        expect(s.row_state(nm) == "error", "red")
        v = s.col("name").first
        v.fill("studyid_toolong")
        ev.append(f"variable name 'studyid_toolong': {s.row_state(v)}")
        expect(s.row_state(v) == "warn", "amber variable name")
        s.discard()

    @s.case("S-08", "Two tabs: the second save is refused, not silently won", "save")
    def _(ev):
        s.open("codelists", "sex")
        other = pg.context.new_page()
        other.goto(pg.url)
        other.wait_for_selector(".field-row")
        s.field("Label").fill("from the first tab")
        s.save()
        label = other.locator(".field-row:has(> label:text-is('Label')) input").first
        label.fill("from the second tab")
        other.keyboard.press("Control+s")
        other.wait_for_selector(".disk-bar")
        ev.append(other.locator(".disk-bar").inner_text())
        expect("from the first tab" in s.file("codelists/sex.yaml"), "first kept")
        expect(label.input_value() == "from the second tab", "typing kept")
        other.click(".disk-bar button:has-text('Keep mine')")
        other.wait_for_timeout(500)
        other.keyboard.press("Control+s")
        other.wait_for_timeout(1200)
        expect("from the second tab" in s.file("codelists/sex.yaml"), "after a choice")
        other.close()

    @s.case("S-09", "Typing during a slow save stays unsaved, then saves", "save")
    def _(ev):
        s.open("codelists", "sex")
        url = "**/api/kinds/codelists/items/sex**"
        held = []
        pg.route(
            url,
            lambda r: held.append(r) if r.request.method == "PUT" else r.continue_(),
        )
        s.field("Label").fill("before")
        s.save(300)
        expect(len(held) == 1, "save under way")
        s.field("Label").fill("while saving")
        s.save(300)
        expect(len(held) == 1, "the second save waits for the first")
        held[0].continue_()
        pg.wait_for_timeout(800)
        expect(len(held) == 2, "then goes out")
        held[1].continue_()
        pg.wait_for_timeout(800)
        pg.unroute(url)
        expect("while saving" in s.file("codelists/sex.yaml"), "saved")
        expect(pg.locator(".disk-bar").count() == 0, "own saves don't clash")
        expect(not s.dirty(), "clean")

        pg.route(
            url,
            lambda r: held.append(r) if r.request.method == "PUT" else r.continue_(),
        )
        s.field("Label").fill("again")
        s.save(300)
        s.field("Label").fill("typed later")
        held[2].continue_()
        pg.wait_for_timeout(800)
        pg.unroute(url)
        expect(s.dirty(), "what was typed later is shown as unsaved")
        expect(s.field("Label").input_value() == "typed later", "and kept")
        s.save()
        expect("typed later" in s.file("codelists/sex.yaml"), "saved")

    @s.case("S-10", "Reordering datasets with an edited study open", "save")
    def _(ev):
        s.open("study", "study")
        s.field("OID").fill("Reordered")
        pg.evaluate(
            """() => {
              const all = state.itemsByKind.datasets.map((i) => i.name).reverse();
              return API.putDatasetOrder(all).then(datasetOrderSaved);
            }"""
        )
        s.save()
        text = s.file("study.yaml")
        ev.append(text[:600])
        expect("Reordered" in text, "the edit is saved")
        expect(text.index("- DM") < text.index("- ADSL"), "the new order survived")
