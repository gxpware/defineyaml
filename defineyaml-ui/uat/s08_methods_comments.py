"""Methods (expressions, documentation refs + pages), comments (documents), pickers
creating new objects."""

import re

from lib import expect

CODE = "if x > 0 then do;\n    y = log(x);\nend;\n"


def run(s):
    pg = s.pg

    @s.case(
        "M-01",
        "Add a formal expression: multi-line code saved as a block scalar, indentation intact",
        "methods",
    )
    def _(ev):
        s.open("methods", "labaval")
        pg.click("button.row-add:text-is('+ Add expression')")
        pg.wait_for_timeout(300)
        rows = pg.locator(".table-list tbody tr")
        last = rows.last
        last.locator("td[data-col=context] input").fill("R 4.4")
        last.locator("td[data-col=code] textarea").fill(CODE)
        s.save()
        t = s.file("methods/labaval.yaml")
        ev.append(t[-300:].replace("\n", "⏎"))
        expect("context: R 4.4" in t or 'context: "R 4.4"' in t, "context saved")
        lines = t.splitlines()
        i = next(k for k, ln in enumerate(lines) if ln.strip() == "if x > 0 then do;")
        ind = lambda ln: len(ln) - len(ln.lstrip())
        expect(
            "code: |" in t
            and ind(lines[i + 1]) - ind(lines[i]) == 4
            and lines[i + 2].strip() == "end;",
            "block scalar, relative indent kept",
        )

    @s.case("M-02", "Expressions without a Description are rejected", "methods")
    def _(ev):
        s.open("methods", "labaval")
        before = s.file("methods/labaval.yaml")
        s.field("Description").fill("")
        s.save()
        err = pg.locator("#error-box").inner_text()
        ev.append(f"status={s.status()!r} errors={err[:200]!r}")
        expect(
            "Saved" not in s.status() and s.file("methods/labaval.yaml") == before,
            "rejected, untouched",
        )
        s.discard()

    @s.case(
        "M-03",
        "Two expressions with the same Context save, and Check warns (Define-XML allows it)",
        "methods",
    )
    def _(ev):
        s.open("methods", "labaval")
        ctx = s.col_values("context")
        pg.click("button.row-add:text-is('+ Add expression')")
        pg.wait_for_timeout(300)
        last = pg.locator(".table-list tbody tr").last
        last.locator("td[data-col=context] input").fill(ctx[0])
        last.locator("td[data-col=code] textarea").fill("x = 1;")
        s.save()
        ev.append(
            f"status={s.status()!r} errors={pg.locator('#error-box').inner_text()[:200]!r}"
        )
        expect("Saved" in s.status(), "saved")
        rules = [f["rule"] for f in s.srv.get("/api/check")["findings"]]
        ev.append(f"lint rules: {sorted(set(rules))}")
        expect("duplicate-expression-context" in rules, "lint warns")

    @s.case(
        "M-04",
        "Documentation reference with page numbers / a page range is saved in the model's shapes",
        "methods",
    )
    def _(ev):
        s.open("methods", "labaval")
        pg.click("button.row-add:text-is('+ Add document reference')")
        pg.wait_for_timeout(300)
        docs = s.srv.get("/api/kinds/documents/items/documents")["data"]["documents"]
        name = docs[0]["name"]
        ev.append(f"document: {name}")
        tbl = pg.locator(".table-list").last
        tbl.locator("tbody tr").last.locator("td[data-col=ref] input").fill(name)
        tbl.locator("tbody tr").last.locator("td[data-col=pages] input").fill("112-114")
        pg.click("button.row-add:text-is('+ Add document reference')")
        pg.wait_for_timeout(300)
        tbl.locator("tbody tr").last.locator("td[data-col=ref] input").fill(name)
        tbl.locator("tbody tr").last.locator("td[data-col=pages] input").fill("4 5")
        s.save()
        t = s.file("methods/labaval.yaml")
        ev.append(t[t.find("documents") :].replace("\n", "⏎")[:300])
        expect(
            re.search(r"first: 112", t) and re.search(r"last: 114", t),
            "range → first/last",
        )
        expect(
            re.search(r"pages: \[4, 5\]|pages:\n\s+- 4\n\s+- 5", t), "numbers → list"
        )

    @s.case("M-05", "Comment: a named destination page ref is saved", "comments")
    def _(ev):
        s.open("comments", "studyid_com")
        pg.click("button.row-add:text-is('+ Add document reference')")
        pg.wait_for_timeout(300)
        docs = s.srv.get("/api/kinds/documents/items/documents")["data"]["documents"]
        row = pg.locator(".table-list tbody tr").last
        row.locator("td[data-col=ref] input").fill(docs[0]["name"])
        row.locator("td[data-col=pages] input").fill("section2.1")
        s.save()
        t = s.file("comments/studyid_com.yaml")
        ev.append(t.replace("\n", "⏎")[:300])
        expect("section2.1" in t, "named destination saved")

    @s.case(
        "M-06",
        "Method picker: typing a new path offers Create and opens a new method",
        "methods",
    )
    def _(ev):
        s.open("datasets", "adsl")
        names = s.col_values("name")
        cell = (
            pg.locator(".table-list tbody tr")
            .nth(names.index("TRTSDT"))
            .locator("td[data-col=method] input")
        )
        cell.dblclick()
        pg.wait_for_timeout(600)
        m = s.modal()
        expect("Choose method" in m.locator(".modal-title").inner_text(), "picker")
        m.locator("input[type=text]").first.fill("adsl/uat-new-method")
        pg.wait_for_timeout(500)
        ev.append(f"picker: {m.inner_text()[:200]!r}")
        m.locator("button.primary").first.click()
        pg.wait_for_timeout(600)
        if s.has_modal():
            ev.append(f"next: {s.modal().inner_text()[:200]!r}")
            s.modal().locator("button.primary").last.click()
            pg.wait_for_timeout(1000)
        s.discard()
        pg.wait_for_timeout(800)
        ev.append(
            f"url: {pg.url}; crumbs: {pg.locator('.editor-crumbs').inner_text()!r}"
        )
        expect(
            "methods" in pg.locator(".editor-crumbs").inner_text().lower()
            and "uat-new-method" in pg.locator(".editor-crumbs").inner_text(),
            "new method opened",
        )
