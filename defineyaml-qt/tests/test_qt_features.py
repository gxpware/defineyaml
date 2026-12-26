"""Dict fields, codelist content and links, ordering, copying and
watching the disk."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QTableWidgetItem

from defineyaml import tree
from defineyaml.models.common import DefineBaseModel
from defineyaml_qt.document import Document
from defineyaml_qt.forms import Form
from defineyaml_qt.inputs import MapEditor
from defineyaml_qt.schema import describe
from defineyaml_qt.values import describe_where


class Translated(DefineBaseModel):
    names: dict[str, str] | None = None
    translations: dict[str, dict[str, str]] | None = None


class _Context:
    """The least a Form needs: a document and somewhere for edits to go."""

    def __init__(self, data):
        self.document = Document(None, "x", "x", data, is_new=True)
        self.refs = None

    def edit(self, path, value, spec, merge=True):
        new = self.document.normalized(path, value, spec.default, spec.required)
        self.document.set(path, new)

    def error_text(self, path, *, exact):
        return ""

    def dataset_of(self, path):
        return ""


def _type_row(widget, row, *texts):
    for column, text in enumerate(texts):
        widget.table.setItem(row, column, QTableWidgetItem(text))


def test_dict_fields_get_a_key_language_text_table(qapp):
    assert [s.kind for s in describe(Translated)] == ["map", "map2"]
    context = _Context({})
    form = Form(context, Translated)
    form.refresh()
    flat = form.fields["names"].current
    deep = form.fields["translations"].current
    assert isinstance(flat, MapEditor) and isinstance(deep, MapEditor)
    flat.add_row()
    _type_row(flat, 0, "en", "Name")
    deep.add_row()
    _type_row(deep, 0, "label", "fr", "Sexe")
    deep.add_row()
    _type_row(deep, 1, "label", "de", "Geschlecht")
    assert context.document.data == {
        "names": {"en": "Name"},
        "translations": {"label": {"fr": "Sexe", "de": "Geschlecht"}},
    }
    deep.table.item(1, 2).setText("Sex")
    assert context.document.data["translations"]["label"]["de"] == "Sex"
    deep.table.item(1, 1).setText("fr")  # the same entry twice
    assert not deep.problem.isHidden()
    assert context.document.data["translations"]["label"]["de"] == "Sex"
    deep.table.item(1, 1).setText("de")
    for widget in (flat, deep):
        while widget.table.rowCount():
            widget.remove_row()
    assert context.document.data == {}


def test_switching_a_codelist_to_external_confirms_and_undoes(window, tree_dir):
    editor = window.open_object("codelists", "sex")
    before = dict(editor.document.data)
    window.answers["confirm"] = [False, True]
    editor.kind_box.setCurrentIndex(1)
    editor.kind_box.activated.emit(1)
    assert editor.document.data == before and editor.kind_box.currentIndex() == 0
    editor.kind_box.activated.emit(1)
    assert editor.document.data["external"] == {}
    assert "terms" not in editor.document.data and editor.listing is None
    editor.undo_stack.undo()
    assert editor.document.data == before and not editor.document.dirty
    assert editor.listing is not None


def test_link_and_unlink_a_codelist(window, tree_dir):
    (tree_dir / "codelists" / "sexn.yaml").write_text(
        "name: SEXN\nterms:\n  - {code: Female}\n  - {code: Old}\n"
    )
    editor = window.open_object("codelists", "sexn")
    seen = {}

    def accept(dialog):
        dialog.source.setCurrentIndex(dialog.source.findData("sex"))
        seen["rows"] = dialog.rows.topLevelItemCount()
        seen["summary"] = dialog.summary.text()
        return True

    window.run_dialog = accept
    editor.link_button.click()
    assert seen["rows"] >= 2 and "Old" in seen["summary"]
    data = tree.read_object(tree_dir, "codelists", "sexn")
    assert data == {"name": "SEXN", "linked_to": "SEX"}
    editor = window.editors[("codelists", "sexn")]
    assert editor.listing is None and not editor.unlink_button.isHidden()
    editor.unlink_button.click()
    data = tree.read_object(tree_dir, "codelists", "sexn")
    assert "linked_to" not in data and "Female" in [t["code"] for t in data["terms"]]
    assert editor.listing is not None


def _codes(editor):
    return [t["code"] for t in editor.document.data["terms"]]


def test_terms_sort_and_move_to_the_ends(window):
    editor = window.open_object("codelists", "sex")
    codes = _codes(editor)
    listing = editor.listing
    listing.select(len(codes) - 1)
    listing.to_top()
    assert _codes(editor) == [codes[-1], *codes[:-1]]
    listing.select(0)
    listing.to_bottom()
    assert _codes(editor) == codes
    listing.buttons["sort_code"].click()
    assert _codes(editor) == sorted(codes, key=str.casefold)
    listing.buttons["sort_decode"].click()
    decodes = [t["decode"] for t in editor.document.data["terms"]]
    assert decodes == sorted(decodes, key=str.casefold)


def _dataset_keys(root):
    return [i["key"] for i in tree.list_items(root, "datasets")]


def test_datasets_are_reordered_into_the_study(window, tree_dir):
    window.open_object("study", "study")
    keys = _dataset_keys(tree_dir)
    window.sidebar.tree.move_dataset(keys[-1], 0)
    assert _dataset_keys(tree_dir) == [keys[-1], *keys[:-1]]
    order = tree.read_object(tree_dir, "study", "study")["dataset_order"]
    names = [tree.read_object(tree_dir, "datasets", k)["name"] for k in keys]
    assert order == [names[-1], *names[:-1]]
    study = window.editors[("study", "study")]
    assert study.document.data["dataset_order"] == order and not study.document.dirty
    window.sidebar.select("datasets", keys[-1])
    window.move_dataset(1)
    assert _dataset_keys(tree_dir)[1] == keys[-1]


def test_copy_variables_from_another_dataset(window, tree_dir):
    (tree_dir / "datasets" / "new.yaml").write_text(
        "name: NEW\nlabel: New\nstructure: One record per thing\nvariables: []\n"
    )
    editor = window.open_object("datasets", "new")

    def accept(dialog):
        dialog.source.setCurrentIndex(dialog.source.findData("adsl"))
        dialog.variables.item(0).setCheckState(Qt.CheckState.Checked)
        return True

    window.run_dialog = accept
    editor.listing.buttons["copy_from"].click()
    (copied,) = editor.document.data["variables"]
    assert copied["origin"]["type"] == "Predecessor"
    assert copied["origin"]["source"] == f"ADSL.{copied['name']}"
    assert editor.listing.model.rowCount() == 1
    window.run_dialog = lambda dialog: dialog.result() == QDialog.DialogCode.Accepted
    editor.listing.buttons["copy_from"].click()
    assert editor.listing.model.rowCount() == 1


def test_where_reads_as_a_sentence_in_a_cell():
    condition = {"variable": "A.B", "comparator": "IN", "values": ["1", "2"]}
    assert describe_where({"any": ["x", [condition]]}) == "x  OR  A.B IN 1, 2"


def test_a_change_on_disk_shows_a_banner_and_keeps_edits(window, qapp, tree_dir):
    editor = window.open_object("codelists", "sex")
    other = window.open_object("datasets", "adsl")
    path = other.document.path
    assert str(path) in window.watcher.files()
    other.listing.select(0)
    other.listing.model.setData(other.listing.model.index(0, 1), "Mine")
    path.write_text(path.read_text().replace("Subject-Level", "Somebody's"))
    window.check_disk()
    assert not other.banner.isHidden() and editor.banner.isHidden()
    assert other.document.data["variables"][0]["label"] == "Mine"
    window.answers["confirm"] = [False, True]
    other.banner.reload_button.click()
    assert other.document.data["variables"][0]["label"] == "Mine"
    other.banner.reload_button.click()
    assert other.banner.isHidden() and not other.document.dirty
    assert other.document.data["label"].startswith("Somebody's")
    path.unlink()
    window.check_disk()
    assert not other.banner.isHidden() and other.banner.reload_button.isHidden()


def test_the_watcher_notices_by_itself(window, qapp):
    editor = window.open_object("datasets", "adsl")
    path = editor.document.path
    path.write_text(path.read_text() + "# someone else\n")
    for _ in range(40):
        QTest.qWait(50)
        if not editor.banner.isHidden():
            break
    assert not editor.banner.isHidden()


def test_an_alternative_stays_in_the_form_chosen_for_it(window):
    editor = window.open_object("valuelists", "adlb__aval")
    editor.listing.select(0)
    where = editor.listing.details.fields["where"].current
    where.mode.setCurrentIndex(where.mode.findData(3))
    where.mode.activated.emit(where.mode.currentIndex())
    where.add_branch.click()
    sub = where.sub
    for form in ("Conditions", "Named where clause"):
        sub.mode.setCurrentText(form)
        sub.mode.activated.emit(sub.mode.currentIndex())
        assert sub.mode.currentText() == form
    sub.ref.edit.selectAll()
    QTest.keyClicks(sub.ref.edit, "alt-week4")
    assert sub.mode.currentText() == "Named where clause"
    sub.ref.edit.selectAll()
    QTest.keyClick(sub.ref.edit, Qt.Key.Key_Delete)
    assert sub.mode.currentText() == "Named where clause"


def test_an_unfinished_condition_is_not_reported_once_per_union_branch(tree_dir):
    document = Document.open(tree_dir, "valuelists", "adlb__aval")
    document.set(("entries", 0, "where"), {"any": [[{"comparator": "EQ"}]]})
    found = document.errors()
    assert {path[-1] for path, _ in found} == {"variable", "values"}
    assert len(found) == 2


def test_typing_past_a_default_keeps_the_text(window):
    """ "en" is the default and drops the key; the box must not be emptied for it."""
    editor = window.open_object("study", "study")
    field = editor.form.fields["odm"]
    field.section.open()
    field.refresh()
    edit = field.current.fields["language"].current.edit
    QTest.keyClicks(edit, "en-GB")
    assert edit.text() == "en-GB"
    assert editor.document.data["odm"]["language"] == "en-GB"
