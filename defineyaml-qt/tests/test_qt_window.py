"""The main window driven as a user would, offscreen."""

import pytest
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from defineyaml import tree
from defineyaml_editor import config
from defineyaml_qt.forms import Field
from defineyaml_qt.inputs import WhereEditor
from defineyaml_qt.schema import describe
from defineyaml_qt.widgets import LineEditor, YamlEditor


def _wait(qapp):
    QThreadPool.globalInstance().waitForDone()
    for _ in range(5):
        qapp.processEvents()


def _column(editor, name):
    return [s.name for s in editor.listing.model.specs].index(name)


def _cell(editor, row, name):
    return editor.listing.model.index(row, _column(editor, name))


def _names(editor):
    return [v.get("name") for v in editor.document.data["variables"]]


def test_start_screen_lists_the_opened_tree(window, tree_dir):
    assert config.get_recent_trees() == [tree_dir]
    window.close_tree()
    assert window.stack.currentWidget() is window.launcher
    assert str(tree_dir) in window.launcher.recent.item(0).text()
    assert not window.save_action.isEnabled()


def test_opening_something_else_than_a_tree_is_reported(window, tmp_path):
    window.answers["error"] = [None]
    assert not window.open_tree(tmp_path / "home")


def test_cell_edit_marks_the_tab_and_undo_clears_it(window):
    editor = window.open_object("datasets", "adsl")
    window.editors[("datasets", "adsl")].listing.select(0)
    editor.listing.model.setData(_cell(editor, 0, "label"), "Changed")
    assert window.tabs.tabText(0) == "ADSL*" and window.isWindowModified()
    assert editor.document.data["variables"][0]["label"] == "Changed"
    editor.undo_stack.undo()
    assert window.tabs.tabText(0) == "ADSL"
    editor.undo_stack.redo()
    assert editor.document.dirty


def test_typing_is_one_undo_step_and_ctrl_z_reaches_the_tab(window, qapp):
    editor = window.open_object("datasets", "adsl")
    window.activateWindow()
    field = editor.form.fields["label"].current
    assert isinstance(field, LineEditor)
    field.edit.setFocus()
    field.edit.selectAll()
    QTest.keyClicks(field.edit, "Subjects")
    qapp.processEvents()
    assert editor.document.data["label"] == "Subjects"
    assert editor.undo_stack.count() == 1
    QTest.keyClick(field.edit, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert editor.document.data["label"] == "Subject-Level Analysis Dataset"
    assert field.edit.text() == "Subject-Level Analysis Dataset"


def test_in_cell_editor_commits_on_save(window, qapp):
    editor = window.open_object("datasets", "adsl")
    view = editor.listing.view
    editor.listing.select(1, _column(editor, "label"))
    view.edit(view.currentIndex())
    line = view.viewport().findChild(QLineEdit)
    line.setText("Typed in the cell")
    window.save_current()
    assert "Typed in the cell" in editor.document.path.read_text(encoding="utf-8")


def test_row_operations(window):
    editor = window.open_object("datasets", "adsl")
    listing = editor.listing
    names = _names(editor)
    listing.select(0)
    listing.duplicate_rows()
    assert _names(editor)[:2] == [names[0], names[0]]
    listing.delete_rows()
    assert _names(editor) == names
    listing.select(0)
    listing.move(1)
    assert _names(editor)[:2] == [names[1], names[0]]
    listing.add_row()
    assert editor.document.data["variables"][2] == {}
    assert editor.error_list.count()
    while editor.undo_stack.canUndo():
        editor.undo_stack.undo()
    assert _names(editor) == names and not editor.document.dirty


def test_paste_from_a_spreadsheet_is_one_step(window):
    editor = window.open_object("codelists", "sex")
    listing = editor.listing
    count = listing.model.rowCount()
    listing.select(count - 1, _column(editor, "code"))
    listing.paste('UN\t"Unknown, really"\nX\tOther\n')
    terms = editor.document.data["terms"]
    assert len(terms) == count + 1
    assert [t["code"] for t in terms[-2:]] == ["UN", "X"]
    assert terms[-2]["decode"] == "Unknown, really"
    assert editor.undo_stack.count() == 1
    QApplication.clipboard().clear()
    listing.view.selectAll()
    listing.copy()
    assert "X\tOther" in QApplication.clipboard().text()


def test_columns_hidden_by_default_and_remembered(window):
    editor = window.open_object("datasets", "adsl")
    view = editor.listing.view
    assert view.isColumnHidden(_column(editor, "oid"))
    assert not view.isColumnHidden(_column(editor, "label"))
    action = next(
        a
        for a in editor.listing.findChildren(type(window.save_action))
        if a.text() == "Role"
    )
    action.setChecked(False)
    window.close_tab(0)
    editor = window.open_object("datasets", "dm")
    assert editor.listing.view.isColumnHidden(_column(editor, "role"))


def test_validation_error_is_shown_and_nothing_written(window):
    editor = window.open_object("datasets", "adsl")
    before = editor.document.path.read_bytes()
    editor.listing.model.setData(_cell(editor, 1, "length"), "abc")
    assert "variables[2].length" in editor.error_list.item(0).text()
    index = _cell(editor, 1, "length")
    assert editor.listing.model.data(index, Qt.ItemDataRole.BackgroundRole)
    assert not window.save_editor(editor)
    assert editor.document.path.read_bytes() == before
    editor.listing.select(1)
    field = editor.listing.details.fields["length"]
    assert "integer" in field.error.text() and not field.error.isHidden()


@pytest.mark.parametrize("answer", ["cancel", "reload", "overwrite"])
def test_changed_on_disk(window, answer):
    editor = window.open_object("datasets", "adsl")
    editor.listing.model.setData(_cell(editor, 0, "label"), "Mine")
    path = editor.document.path
    path.write_text(
        path.read_text(encoding="utf-8").replace("Subject-Level", "Their"),
        encoding="utf-8",
    )
    window.answers["conflict"] = [answer]
    window.save_editor(editor)
    text = path.read_text(encoding="utf-8")
    assert ("Mine" in text) == (answer == "overwrite")
    assert ("Their" in text) == (answer != "overwrite")
    assert editor.document.dirty == (answer == "cancel")
    if answer == "reload":
        assert editor.form.fields["label"].current.edit.text().startswith("Their")
        assert not editor.undo_stack.canUndo()


def test_closing_with_changes_asks(window):
    editor = window.open_object("datasets", "adsl")
    editor.listing.model.setData(_cell(editor, 0, "label"), "Mine")
    before = editor.document.path.read_bytes()
    window.answers["save_changes"] = ["cancel", "cancel", "discard"]
    assert not window.close_tab(0)
    assert not window.close()
    assert window.close_tab(0) and not window.editors
    assert editor.document.path.read_bytes() == before


def test_save_all_from_close(window, tree_dir):
    editor = window.open_object("datasets", "adsl")
    editor.listing.model.setData(_cell(editor, 0, "label"), "Mine")
    window.answers["save_changes"] = ["save"]
    window.close_tree()
    assert "Mine" in (tree_dir / "datasets" / "adsl.yaml").read_text(encoding="utf-8")


def test_new_object_then_delete(window, tree_dir):
    editor = window.new_object("codelists", "colour")
    assert editor.document.dirty
    editor.listing.add_row()
    editor.listing.model.setData(_cell(editor, 0, "code"), "RED")
    window.save_current()
    path = tree_dir / "codelists" / "colour.yaml"
    assert "RED" in path.read_text(encoding="utf-8")
    window.answers["confirm"] = [True]
    window.delete_current()
    assert not path.exists() and ("codelists", "colour") not in window.editors


def test_delete_lists_usages_and_can_be_refused(window, tree_dir):
    window.open_object("codelists", "sex")
    window.answers["confirm"] = [False]
    window.delete_current()
    _, text = window.asked[-1]
    assert "used by" in text and "datasets/" in text
    assert (tree_dir / "codelists" / "sex.yaml").exists()


def test_rename_updates_references_and_open_tabs(window, tree_dir):
    adsl = window.open_object("datasets", "adsl")
    window.open_object("methods", "adsl/trtsdt")
    window._rename("methods", "adsl/trtsdt", "adsl/first_dose", "")
    assert ("methods", "adsl/first_dose") in window.editors
    assert any(
        v.get("method") == "adsl/first_dose" for v in adsl.document.data["variables"]
    )
    assert not adsl.document.dirty and not adsl.document.changed_on_disk()


def test_saving_a_changed_dataset_name_offers_to_rename(window, tree_dir):
    editor = window.open_object("datasets", "adsl")
    spec = next(s for s in describe(editor.model_class) if s.name == "name")
    editor.edit(("name",), "ADSL2", spec, merge=False)
    window.answers["confirm"] = [True]
    window.save_current()
    assert "ADSL2" in (tree_dir / "study.yaml").read_text(encoding="utf-8")
    assert editor.document.data["name"] == "ADSL2" and not editor.document.dirty


def test_rename_variable(window, tree_dir):
    editor = window.open_object("datasets", "adsl")
    row = _names(editor).index("TRTSDT")
    window.answers["text"] = ["TRTSTDT"]
    window.rename_row(editor, row)
    assert _names(editor)[row] == "TRTSTDT"
    assert not editor.document.dirty


def test_rename_value(window):
    editor = window.open_object("valuelists", "adlb__aval")
    window.answers["text"] = ["ALANINE"]
    editor.listing.select(0)
    editor.listing.buttons["rename"].click()
    assert editor.document.data["entries"][0]["name"] == "ALANINE"
    assert not editor.document.dirty


def test_reference_names_complete_and_open(window):
    editor = window.open_object("datasets", "adsl")
    editor.listing.select(_names(editor).index("TRTSDT"))
    field = editor.listing.details.fields["method"].current
    assert "adsl/trtsdt" in field.edit.completer().model().stringList()
    field.button.click()
    assert window.current().document.key == "adsl/trtsdt"


def test_a_value_no_widget_can_hold_is_yaml_and_validated(window):
    editor = window.open_object("valuelists", "adlb__aval")
    editor.edit_list(
        ("entries",),
        [{**editor.document.data["entries"][0], "where": {"bogus": "x"}}],
    )
    field = editor.listing.details.fields["where"].current
    assert isinstance(field, YamlEditor) and "bogus" in field.edit.toPlainText()
    field.edit.setPlainText("{any: [")
    assert not field.problem.isHidden()
    assert editor.document.data["entries"][0]["where"] == {"bogus": "x"}
    field.edit.setPlainText("{any: [alt-week24]}")
    assert editor.document.data["entries"][0]["where"] == {"any": ["alt-week24"]}
    assert isinstance(editor.listing.details.fields["where"].current, WhereEditor)


def test_unexpected_shapes_and_unknown_keys_survive(window, tree_dir):
    path = tree_dir / "datasets" / "odd.yaml"
    path.write_text("name: ODD\nvariables: none yet\nleaf: somewhere\nextra: 1\n")
    window.open_object("datasets", "odd")
    assert window.current().error_list.count()
    assert not window.current().document.dirty
    (tree_dir / "datasets" / "broken.yaml").write_text("name: [\n")
    window.answers["error"] = [None]
    assert window.open_object("datasets", "broken") is None


def test_linked_codelist_terms_are_read_only(window, tree_dir):
    (tree_dir / "codelists" / "sexl.yaml").write_text("name: SEXL\nlinked_to: SEX\n")
    editor = window.open_object("codelists", "sexl")
    assert editor.listing is None
    assert "Female" in [
        editor.linked_view.item(i).text() for i in range(editor.linked_view.count())
    ]


def test_check_lists_findings_and_opens_the_variable(window, qapp):
    window.run_check()
    _wait(qapp)
    findings = window.checks.result.findings
    assert window.checks.list.topLevelItemCount() == len(findings) > 0
    item = next(
        window.checks.list.topLevelItem(i)
        for i in range(len(findings))
        if "RACE" in window.checks.list.topLevelItem(i).text(2)
    )
    window.checks.list.itemActivated.emit(item, 0)
    editor = window.current()
    assert _names(editor)[editor.listing.current_row()] == "RACE"
    window.checks.severity.setCurrentText("Errors")
    assert window.checks.list.topLevelItemCount() == 0
    editor.listing.model.setData(_cell(editor, 0, "label"), "Changed")
    assert "Out of date" in window.checks.summary.text()


def test_check_reports_a_broken_reference(window, qapp):
    editor = window.open_object("datasets", "adsl")
    editor.listing.model.setData(_cell(editor, 0, "codelist"), "nothing")
    window.answers["save_changes"] = ["save"]
    window.run_check()
    _wait(qapp)
    assert any(f.severity == "error" for f in window.checks.result.findings)


def test_export_and_preview(window, qapp, tmp_path):
    out = tmp_path / "define.xml"
    window.export(out)
    _wait(qapp)
    assert b"<ODM" in out.read_bytes()
    window.preview()
    _wait(qapp)
    (page,) = window.opened
    assert page.name == "define.html" and page.read_bytes()
    window.remove_previews()
    assert not page.exists()


def test_import_shows_the_report_and_opens_the_tree(window, qapp, tmp_path):
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "define-xml/examples/adam.xml"
    window.import_define(source, str(tmp_path), "imported")
    _wait(qapp)
    assert window.asked[-1][0] == "report"
    assert window.root == tmp_path / "imported"
    assert tree.list_items(window.root, "datasets")
    window.answers["error"] = [None]
    window.import_define(source, str(tmp_path), "imported")
    _wait(qapp)
    assert "already exists" in window.asked[-1][1]


def test_create_tree(window, tmp_path):
    from defineyaml_qt import operations

    target = operations.create_tree(str(tmp_path), "new", "My study")
    assert window.open_tree(target)
    with pytest.raises(ValueError, match="study name"):
        operations.create_tree(str(tmp_path), "other", " ")


def test_table_delegates_checkbox_drop_down_and_method_expressions(window):
    editor = window.open_object("datasets", "adsl")
    model = editor.listing.model
    index = _cell(editor, 0, "mandatory")
    before = model.data(index, Qt.ItemDataRole.CheckStateRole)
    flipped = (
        Qt.CheckState.Unchecked
        if before == Qt.CheckState.Checked
        else Qt.CheckState.Checked
    )
    assert model.setData(index, flipped.value, Qt.ItemDataRole.CheckStateRole)
    assert editor.document.dirty
    editor.undo_stack.undo()
    assert not editor.document.dirty
    delegate = editor.listing.view.itemDelegate()
    combo = delegate.createEditor(
        editor.listing.view.viewport(), None, _cell(editor, 0, "type")
    )
    delegate.setEditorData(combo, _cell(editor, 0, "type"))
    delegate.setModelData(combo, model, _cell(editor, 0, "type"))
    assert not editor.document.dirty  # unchanged choice writes nothing
    combo.setCurrentText("integer")
    delegate.setModelData(combo, model, _cell(editor, 0, "type"))
    assert editor.document.data["variables"][0]["type"] == "integer"
    method = window.open_object("methods", "adsl/trtsdt")
    method.listing.add_row()
    assert {} in method.document.data["expressions"]


def test_undo_after_save_dirties_again(window):
    editor = window.open_object("datasets", "adsl")
    editor.listing.model.setData(_cell(editor, 0, "label"), "Changed")
    window.save_current()
    assert not editor.document.dirty
    editor.undo_stack.undo()
    assert editor.document.dirty
    window.save_current()
    assert "Changed" not in editor.document.path.read_text(encoding="utf-8")


def test_a_new_tree_can_get_its_documents(window, tmp_path):
    from defineyaml_qt import operations

    target = operations.create_tree(str(tmp_path), "fresh", "My study")
    assert window.open_tree(target)
    editor = window.open_object("documents", "documents")
    assert not editor.document.dirty
    editor.listing.add_row()
    for name, text in (("name", "sap"), ("href", "sap.pdf"), ("title", "SAP")):
        editor.listing.model.setData(_cell(editor, 0, name), text)
    window.save_current()
    assert "sap.pdf" in (target / "documents.yaml").read_text(encoding="utf-8")


def test_every_interactive_widget_has_an_accessible_name(window):
    editor = window.open_object("datasets", "adsl")
    for field in editor.form.fields.values():
        focus = field.current.focusProxy() if field.current else None
        if focus is not None:
            assert focus.accessibleName(), field.spec.name


def _set_name(editor, name):
    editor.document.set(("name",), name)
    editor.changed.emit()


def test_renaming_never_discards_another_tabs_edits(window, tree_dir):
    dm = window.open_object("datasets", "dm")
    other = window.open_object("codelists", "sex")
    other.document.set(("label",), "Unsaved work")
    _set_name(dm, "DMX")
    window.answers = {"confirm": [True], "error": [None]}
    assert not window.save_editor(dm)
    assert other.document.data["label"] == "Unsaved work"
    assert dm.document.data["name"] == "DMX"  # still pending, still an edit
    assert dm.document.dirty
    window.answers = {"confirm": [True]}
    assert window.save_all()
    assert tree.read_object(tree_dir, "codelists", "sex")["label"] == "Unsaved work"
    assert tree.read_object(tree_dir, "datasets", dm.document.key)["name"] == "DMX"


def test_save_all_with_two_renames(window, tree_dir):
    dm = window.open_object("datasets", "dm")
    sex = window.open_object("codelists", "sex")
    _set_name(dm, "DMX")
    _set_name(sex, "SEXX")
    window.answers = {"confirm": [True, True]}
    assert window.save_all()
    assert not window.dirty_editors()
    assert tree.read_object(tree_dir, "datasets", dm.document.key)["name"] == "DMX"
    assert tree.read_object(tree_dir, "codelists", sex.document.key)["name"] == "SEXX"


def test_a_completion_picked_in_a_reference_field_is_kept(window, qapp):
    editor = window.open_object("datasets", "dm")
    editor.listing.select(0)
    path = ("variables", 0, "codelist")
    field = next(f for f in editor.findChildren(Field) if f.path == path)
    edit = field.current.edit
    want = next(n for n in edit.completer().model().stringList() if len(n) > 2)
    edit.setFocus()
    edit.clear()
    QTest.keyClicks(edit, want[:-1])
    popup = edit.completer().popup()
    QTest.keyClick(popup, Qt.Key.Key_Down)
    QTest.keyClick(popup, Qt.Key.Key_Return)
    qapp.processEvents()
    assert editor.document.data["variables"][0]["codelist"] == want
