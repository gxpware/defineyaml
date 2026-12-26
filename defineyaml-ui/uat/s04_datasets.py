"""Dataset editor: metadata collapse, variables table, columns, details, filter, row
actions, reorder, enums, sidebar dataset order, delete."""

import re

from lib import expect

DEFAULT_ORDER = [
    "name",
    "label",
    "type",
    "length",
    "codelist",
    "origin",
    "mandatory",
    "role",
    "method",
    "comment",
    "valuelist",
    "display_format",
    "significant_digits",
]


def header_keys(pg):
    return [
        k
        for k in pg.locator(".table-list thead th[data-col]").evaluate_all(
            "ths => ths.map(t => t.dataset.col)"
        )
        if k
    ]


def reset_columns(s):
    s.pg.click("button:has-text('⚙ Columns')")
    s.pg.wait_for_timeout(300)
    s.modal_click("Reset to default", 400)
    s.pg.keyboard.press("Escape")
    s.pg.wait_for_timeout(300)


def run(s):
    pg = s.pg

    @s.case(
        "D-01",
        "Dataset with variables opens metadata collapsed; toggle sticks for the session",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "adlb")
        summ = pg.locator(".section-collapse-summary").inner_text()
        ev.append(f"summary: {summ!r}")
        expect(
            summ.strip() != "" and not s.field("Structure").is_visible(),
            "collapsed with summary",
        )
        pg.click("button.section-collapse")
        pg.wait_for_timeout(300)
        expect(s.field("Structure").is_visible(), "expanded")
        s.sidebar_item("datasets", "adsl").click()
        pg.wait_for_timeout(1000)
        s.sidebar_item("datasets", "adlb").click()
        pg.wait_for_timeout(1000)
        expect(s.field("Structure").is_visible(), "still expanded for ADLB")

    @s.case("D-02", "A new blank dataset opens with metadata expanded", "datasets")
    def _(ev):
        s.go("")
        pg.click("button.kind-add[title='New dataset']")
        pg.wait_for_timeout(500)
        pg.click(".modal-body button:has-text('Blank dataset')")
        pg.wait_for_timeout(600)
        if s.has_modal():
            s.answer("uatds")
        ev.append(f"url: {pg.url}; crumbs: {pg.locator('.editor-crumbs').inner_text()}")
        expect(
            s.field("Name").is_visible() and s.field("Structure").is_visible(),
            "metadata expanded",
        )
        s.field("Name").fill("UATDS")
        s.field("Label").fill("UAT dataset")
        pg.locator(".field-row:has(> label:text-is('Class')) select").select_option(
            index=1
        )
        s.field("Structure").fill("One record per thing")
        s.save()
        ev.append(f"status: {s.status()}")
        expect(
            (s.tree / "datasets/uatds.yaml").exists(), "saved to datasets/uatds.yaml"
        )

    @s.case(
        "D-03",
        "Variables table: default column order; rarely-used columns hidden",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "adsl")
        keys = header_keys(pg)
        ev.append(f"columns: {keys}")
        shown = [k for k in keys if k != "__standard"]
        expect(shown == DEFAULT_ORDER, "default order")
        for k in ("sas_field_name", "same_as", "is_non_standard", "has_no_data", "oid"):
            expect(k not in keys, f"{k} hidden")

    @s.case(
        "D-04",
        "Row actions (⤢ ✎ ⧉ ✕) stay visible at the right edge of a wide table",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "dm")
        btn = pg.locator(".table-list tbody tr").first.locator(
            "td.row-table-actions button.row-remove"
        )
        box = btn.bounding_box()
        vw = pg.viewport_size["width"]
        ev.append(f"✕ at x={box['x']:.0f} (viewport {vw})")
        expect(
            box and box["x"] + box["width"] <= vw,
            "✕ inside the viewport without scrolling",
        )
        acts = (
            pg.locator(".table-list tbody tr")
            .first.locator("td.row-table-actions")
            .inner_text()
        )
        ev.append(f"actions: {acts!r}")

    @s.case(
        "D-05",
        "⚙ Columns hides/moves columns; layout persists across reload; Reset",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "adsl")
        pg.click("button:has-text('⚙ Columns')")
        pg.wait_for_timeout(400)
        m = s.modal()
        m.locator(".columns-row:has-text('Label') input[type=checkbox]").uncheck()
        m.locator(
            ".columns-row:has-text('SAS Field Name') input[type=checkbox]"
        ).check()
        role = m.locator(".columns-row").filter(has=pg.locator("text='Role'"))
        for _ in range(4):
            role.locator("button[title='Move up']").click()
            pg.wait_for_timeout(100)
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
        live = header_keys(pg)
        ev.append(f"live: {live}")
        expect("label" not in live and "sas_field_name" in live, "applied live")
        expect(live.index("role") < live.index("codelist"), "Role moved up")
        pg.reload()
        pg.wait_for_timeout(1500)
        after = header_keys(pg)
        ev.append(f"after reload: {after}")
        expect(after == live, "persisted")
        btn = pg.locator("button:has-text('⚙ Columns')").inner_text()
        ev.append(f"button: {btn}")
        reset_columns(s)
        expect(
            [k for k in header_keys(pg) if k != "__standard"] == DEFAULT_ORDER, "reset"
        )

    @s.case(
        "D-06",
        "⤢ opens one variable with every field; Next steps; edits show in the table",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "adsl")
        if "label" not in header_keys(pg):
            reset_columns(s)
        pg.locator(".table-list tbody tr").first.locator(
            "button[title^='Edit every field']"
        ).click()
        pg.wait_for_timeout(500)
        m = s.modal()
        title = m.locator(".modal-title").inner_text()
        labels = m.locator(".field-row > label").all_inner_texts()
        ev.append(f"title: {title}; {len(labels)} fields: {labels}")
        expect(
            "SAS Field Name" in labels
            and "OID override" in " ".join(labels)
            or "SAS Field Name" in labels,
            "hidden columns present",
        )
        m.locator("button:has-text('Next ›')").click()
        pg.wait_for_timeout(300)
        t2 = s.modal().locator(".modal-title").inner_text()
        ev.append(f"after Next: {t2}")
        expect(t2 != title, "stepped to next row")
        s.modal().locator(".field-row:has(> label:text-is('Label')) input").fill(
            "USUBJID label (UAT)"
        )
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
        vals = s.col_values("label")
        ev.append(f"labels: {vals[:3]}")
        expect("USUBJID label (UAT)" in vals, "table shows the edit")
        s.discard()

    @s.case(
        "D-07",
        "Filter rows (≥12 rows) narrows the table and pauses reordering",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "dm")
        f = pg.locator(".table-list-wrap input[aria-label='Filter rows']")
        expect(f.count() == 1, "filter shown for 32 rows")
        n0 = pg.locator(".table-list tbody tr").count()
        f.fill("DTC")
        pg.wait_for_timeout(400)
        names = s.col_values("name")
        ev.append(f"{n0} rows → {names}")
        expect(names and all("DTC" in n for n in names), "only matching rows")
        expect(
            pg.locator(".table-list tbody button.row-move").count() == 0,
            "no ▲▼ while filtering",
        )

    @s.case(
        "D-08", "Add, duplicate and remove a variable; save writes them", "datasets"
    )
    def _(ev):
        s.open("datasets", "adsl")
        n0 = len(s.col_values("name"))
        pg.click("button.row-add:text-is('+ Add variable')")
        pg.wait_for_timeout(400)
        s.col("name").last.fill("NEWVAR")
        s.col("label").last.fill("New variable")
        pg.locator(".table-list tbody tr").nth(n0).locator(
            "td[data-col=type] select"
        ).select_option("text")
        pg.locator(".table-list tbody tr").nth(n0).locator(
            "button.row-duplicate[title^='Duplicate']"
        ).click()
        pg.wait_for_timeout(500)
        if s.has_modal():
            ev.append(f"duplicate prompt: {s.modal().inner_text()[:120]!r}")
            s.answer("NEWVAR2")
            if s.has_modal():  # second prompt: the duplicate's label
                ev.append(f"second prompt: {s.modal().inner_text()[:80]!r}")
                s.answer("Copy of new variable")
        names = s.col_values("name")
        ev.append(f"names: {names}")
        expect("NEWVAR" in names and "NEWVAR2" in names, "added + duplicated")
        idx = names.index("NEWVAR")
        pg.locator(".table-list tbody tr").nth(idx).locator("button.row-remove").click()
        pg.wait_for_timeout(300)
        s.save()
        t = s.file("datasets/adsl.yaml")
        expect(
            "NEWVAR2" in t and '"NEWVAR"' not in t and "name: NEWVAR\n" not in t,
            "file has only NEWVAR2",
        )

    @s.case(
        "D-09",
        "Reordering variables (▼) changes file order and comments travel with them",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "adsl")
        pg.locator(".table-list tbody tr").first.locator(
            "button[title='Move down']"
        ).click()
        pg.wait_for_timeout(300)
        s.save()
        t = s.file("datasets/adsl.yaml")
        names = re.findall(r'^- name: "?([A-Z0-9_]+)', t, re.MULTILINE)
        sid = [
            ln for ln in t.splitlines() if "STUDYID" in ln and ln.startswith("- name")
        ]
        ev.append(f"order: {names[:3]}; STUDYID line: {sid}")
        expect(names[:2] == ["USUBJID", "STUDYID"], "order changed")
        expect(sid and "IT.ADSL.STUDYID" in sid[0], "comment moved with STUDYID")
        xml = s.srv.get("/api/render/xml", raw=True)
        expect(
            xml.index('ItemOID="IT.ADSL.USUBJID"')
            < xml.index('ItemOID="IT.ADSL.STUDYID"'),
            "define.xml order",
        )

    @s.case(
        "D-10",
        "Class is a drop-down of XSD values; an off-list value shows red",
        "datasets",
    )
    def _(ev):
        p = s.tree / "datasets/ADCM.yaml"
        p.write_text(
            re.sub(
                r"^class:.*$",
                "class: Events",
                p.read_text(),
                count=1,
                flags=re.MULTILINE,
            )
        )
        s.open("datasets", "ADCM")
        if (
            pg.locator("button.section-collapse").count()
            and not s.field("Structure").is_visible()
        ):
            pg.click("button.section-collapse")
            pg.wait_for_timeout(300)
        sel = pg.locator(".field-row:has(> label:text-is('Class')) select")
        opts = sel.locator("option").all_inner_texts()
        ev.append(f"options: {opts}; state: {s.row_state(sel)}")
        expect(
            "EVENTS" in opts and "SUBJECT LEVEL ANALYSIS DATASET" in opts, "XSD values"
        )
        expect(
            sel.input_value() == "Events" and s.row_state(sel) == "error",
            "off-list shown red",
        )

    @s.case(
        "D-11",
        "Sidebar dataset ▲/▼ writes dataset_order; define.xml follows",
        "datasets",
    )
    def _(ev):
        s.go("")
        before = pg.locator(
            "#sidebar-tree .kind-group[data-group='datasets'] button.kind-item"
        ).evaluate_all("bs => bs.map(b => b.dataset.key)")
        pg.locator(
            "#sidebar-tree .kind-item-row:has(button[data-key='dm']) button[title='Move up']"
        ).click()
        pg.wait_for_timeout(1000)
        after = pg.locator(
            "#sidebar-tree .kind-group[data-group='datasets'] button.kind-item"
        ).evaluate_all("bs => bs.map(b => b.dataset.key)")
        st = s.file("study.yaml")
        ev.append(
            f"{before} → {after}; dataset_order in study.yaml: {'dataset_order' in st}"
        )
        expect(after.index("dm") == before.index("dm") - 1, "moved up")
        expect("dataset_order" in st, "written")
        xml = s.srv.get("/api/render/xml", raw=True)
        oids = re.findall(r'<ItemGroupDef OID="([^"]+)"', xml)
        ev.append(f"ItemGroupDef order: {oids}")
        expect(
            oids.index("IG.DM")
            < oids.index("IG." + after[after.index("dm") + 1].upper()),
            "define.xml order",
        )

    @s.case(
        "D-12",
        "Delete… via ⋯ warns how many references break; file removed",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "uatds")
        pg.click("details.menu > summary")
        pg.click(".menu-list button:has-text('Delete…')")
        pg.wait_for_timeout(400)
        ev.append(f"confirm: {s.modal().inner_text()[:160]!r}")
        s.modal_click("Delete", 1200)
        ev.append(f"status: {s.status()}")
        expect(not (s.tree / "datasets/uatds.yaml").exists(), "deleted")
        s.open("datasets", "adsl")
        pg.click("details.menu > summary")
        pg.click(".menu-list button:has-text('Delete…')")
        pg.wait_for_timeout(400)
        msg = s.modal().inner_text()
        ev.append(f"ADSL confirm: {msg[:200]!r}")
        expect("reference" in msg, "reference count warned")
        s.modal_click("Cancel")
        expect((s.tree / "datasets/adsl.yaml").exists(), "cancel keeps it")

    @s.case(
        "D-13",
        "Variable buttons line up; no view toggle on an empty list; clipped cells have a tooltip",
        "datasets",
    )
    def _(ev):
        s.open("datasets", "dm")
        a = pg.locator("button:text-is('+ Add variable(s) from standards')")
        b = pg.locator("button:text-is('Copy variables from...')")
        boxes = [a.bounding_box(), b.bounding_box()]
        ev.append(f"boxes: {boxes}")
        expect(boxes[0]["y"] == boxes[1]["y"], "same top")
        expect(boxes[0]["height"] == boxes[1]["height"], "same height")
        chip = pg.locator(".table-list td[data-col='origin'] .origin-chip").first
        title = chip.get_attribute("title")
        expect(title.startswith(chip.inner_text()), "origin chip title")
        cell = pg.locator(".table-list td[data-col='label'] input").first
        cell.fill("A label far too long to fit in the visible width of the cell " * 3)
        cell.hover()
        expect(cell.get_attribute("title") == cell.input_value(), "clipped cell title")
        pg.click("button.section-collapse")
        subclasses = pg.locator("h4:text-is('Subclasses (def:SubClass)') ~ div").last
        toggle = subclasses.locator("button:text-is('Card view')")
        expect(not toggle.is_visible(), "hidden while empty")
        pg.click("button.row-add:text-is('+ Add subclass')")
        pg.wait_for_timeout(300)
        expect(toggle.is_visible(), "shown with a row")
        s.go("")
        s.discard()
