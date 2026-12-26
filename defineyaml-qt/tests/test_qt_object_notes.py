"""The object's own notes: used-by, check badges and problems, amber notes on
conditions and dataset variables, the clause in words.
"""

from PySide6.QtCore import QThreadPool

from defineyaml import tree
from defineyaml_qt import checks
from defineyaml_qt.hints import StandardHints
from defineyaml_qt.inputs import ConditionsTable


def settle(qapp) -> None:
    for _ in range(4):
        QThreadPool.globalInstance().waitForDone()
        qapp.processEvents()


def rows(view) -> list[str]:
    return [view.item(i).text() for i in range(view.count())]


def node(window, kind, key):
    return next(
        i
        for i in window.sidebar._all()
        if i.data(0, 0x0100) == (kind, key) or i.data(0, 0x0100) == [kind, key]
    )


def test_used_by_lists_references_and_opens_them_at_the_field(window, qapp):
    editor = window.open_object("codelists", "sex")
    settle(qapp)
    panel = editor.used_by
    assert panel.isVisible() and not panel.note.isVisible()
    assert panel.title.text().startswith("Used by ")
    row = next(i for i, t in enumerate(rows(panel.list)) if "SEX (codelist)" in t)
    panel.list.itemClicked.emit(panel.list.item(row))
    target = window.current()
    assert target.document.kind == "datasets"
    spec, at = target.listing.model.specs, target.listing.view.currentIndex()
    assert spec[at.column()].name == "codelist"
    assert target.listing.model.items()[at.row()]["name"] == "SEX"


def test_used_by_says_unused_and_follows_a_change(window, qapp, tree_dir):
    tree.save_object(tree_dir, "comments", "nobody", {"description": "x"})
    window.tree_changed()
    editor = window.open_object("comments", "nobody")
    settle(qapp)
    assert editor.used_by.note.isVisible()
    assert not editor.used_by.title.isVisible()

    data = tree.read_object(tree_dir, "datasets", "dm")
    data["comment"] = "nobody"
    tree.save_object(tree_dir, "datasets", "dm", data)
    window.tree_changed()
    settle(qapp)
    assert not editor.used_by.note.isVisible()
    assert "(comment)" in rows(editor.used_by.list)[0]


def test_used_by_is_hidden_for_a_dataset_nothing_references(window, qapp):
    editor = window.open_object("analysis_results", "t14-2-1")
    settle(qapp)
    assert not editor.used_by.isVisible()


def test_check_badges_and_problems(window, qapp, tree_dir):
    data = tree.read_object(tree_dir, "datasets", "dm")
    variable = data["variables"][0]
    variable.pop("length")
    tree.save_object(tree_dir, "datasets", "dm", data)
    window.tree_changed()
    editor = window.open_object("datasets", "dm")
    assert not editor.problems.isVisible()

    window.checks.show_result(checks.check_tree(window.root))
    item = node(window, "datasets", "dm")
    assert int(item.text(1)) >= 1 and "errors" in item.toolTip(1)
    assert int(item.parent().text(1)) >= int(item.text(1))
    assert editor.problems.isVisible()
    wanted = f"DM.{variable['name']}"
    row = next(
        i
        for i, t in enumerate(rows(editor.problems.list))
        if wanted in t and " length " in t
    )
    assert rows(editor.problems.list)[row].startswith("error · length")
    editor.problems.list.itemClicked.emit(editor.problems.list.item(row))
    at = editor.listing.view.currentIndex()
    assert editor.listing.model.specs[at.column()].name == "length"
    assert editor.listing.model.items()[at.row()]["name"] == variable["name"]

    editor.undo_stack.clear()
    window.checks.mark_stale()
    item = node(window, "datasets", "dm")
    assert item.text(1).startswith("(") and "out of date" in item.toolTip(1)
    assert "out of date" in editor.problems.title.text()
    window.sidebar.load(window.root)  # a rebuilt list keeps its badges
    assert node(window, "datasets", "dm").text(1).startswith("(")


def test_value_list_and_analysis_variables_not_in_the_dataset(window, qapp):
    editor = window.open_object("valuelists", "adlb__aval")
    assert editor.caution_text(("variable",)) == ""
    editor.document.data["variable"] = "NOPE"
    assert editor.caution_text(("variable",)) == "ADLB has no saved variable NOPE."

    editor = window.open_object("analysis_results", "t14-2-1")
    path = ("results", 0, "datasets", 0, "variables")
    assert editor.caution_text(path) == ""
    editor.document.data["results"][0]["datasets"][0]["variables"].append("NOPE")
    assert editor.caution_text(path) == "Not variables of ADLB: NOPE."


def test_clause_in_words_and_ordering_on_coded_text(window, qapp, tree_dir):
    tree.save_object(
        tree_dir,
        "whereclauses",
        "coded",
        {
            "conditions": [
                {"variable": "DM.SEX", "comparator": "GT", "values": ["F"]},
                {"variable": "DM.SEX", "comparator": "IN", "values": ["M", "zz"]},
            ]
        },
    )
    window.tree_changed()
    editor = window.open_object("whereclauses", "coded")
    settle(qapp)
    table = editor.findChild(ConditionsTable)
    assert table.readback.text() == (
        'Applies when DM.SEX > "F" (Female)  AND  DM.SEX in ("M" (Male), "zz")'
    )
    assert table.off_list.text() == "GT on coded text compares spellings, not order."
    table.table.setCurrentCell(1, 0)
    assert table.off_list.text().startswith("Not in the codelist: zz")


def test_codelists_are_read_off_the_gui_thread(window, qapp):
    editor = window.open_object("datasets", "dm")
    seen = []
    editor.hints.tree_codelists = lambda generation: seen.append(generation)
    editor._variable_hint = lambda row: {"codelist": ["SEX"]}
    assert editor.caution_text(("variables", 0, "codelist")) == ""
    assert seen == [window.refs.generation]


def test_used_by_shows_places_that_read_the_same_once(window, qapp, tree_dir):
    condition = {"variable": "DM.SEX", "comparator": "EQ", "values": ["F"]}
    clause = {"conditions": [condition, condition]}
    tree.save_object(tree_dir, "whereclauses", "twice", clause)
    window.tree_changed()
    editor = window.open_object("datasets", "dm")
    settle(qapp)
    found = [t for t in rows(editor.used_by.list) if "DM.SEX" in t]
    assert len(found) == 1


def test_the_last_answer_stays_until_the_next_is_read(qapp, tree_dir):
    hints = StandardHints(tree_dir)

    assert hints.tree_codelists(1) is None
    settle(qapp)
    first = hints.tree_codelists(1)
    assert first and hints.tree_codelists(2) is first
    settle(qapp)
    second = hints.tree_codelists(2)
    assert second == first and second is not first
    assert ("codelists", 1) not in hints._cache  # doesn't grow with every save
