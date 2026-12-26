"""The standards browser and making objects from a standard. The CSVs are the web tests'
fixtures; NCI EVS is faked, and any other use of the network fails the test.
"""

import importlib.util
import io
import json
import shutil
import subprocess
import urllib.error
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from defineyaml import tree
from defineyaml_editor.cdisc import csv_db, nci_evs
from defineyaml_editor.versioning import save_settings
from defineyaml_qt import operations
from defineyaml_qt.forms import Field
from defineyaml_qt.standards_dialogs import (
    AddVariablesDialog,
    NewCodelistDialog,
    NewDatasetDialog,
    StandardFileDialog,
)
from defineyaml_qt.theme import theme

SHARED_TESTS = Path(__file__).resolve().parents[2] / "defineyaml-editor" / "tests"
_spec = importlib.util.spec_from_file_location(
    "evs_fake", SHARED_TESTS / "test_nci_evs.py"
)
evs_fake = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evs_fake)

IG, CT, ADAM = "SDTMIG", "SDTMCT", "ADaMIG"
CT_FILE = "terminology/sdtm/SDTM_CT_2026-03-27.csv"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch, tmp_path):
    def refused(*_args, **_kwargs):
        raise AssertionError("the network was used")

    monkeypatch.setattr(nci_evs.urllib.request, "urlopen", refused)
    monkeypatch.setattr(nci_evs, "CACHE_DIR", tmp_path / "evs")
    yield
    QThreadPool.globalInstance().waitForDone()
    csv_db.close_all()


@pytest.fixture
def evs(monkeypatch):
    """NCI EVS as the web tests fake it; `calls` lists the URLs asked for."""
    calls = []

    def urlopen(request, timeout=None):
        url = request.full_url
        calls.append(url)
        if "folder=" in url:
            body = json.dumps(evs_fake._ARCHIVE_LISTING).encode()
        else:
            body = evs_fake._SAMPLE_ODM
        return io.BytesIO(body)

    monkeypatch.setattr(nci_evs.urllib.request, "urlopen", urlopen)
    return calls


def _standards(root: Path, folder) -> None:
    tree.save_object(
        root,
        "standards",
        "standards",
        {
            "standards_folder": str(folder),
            "standards": [
                {
                    "name": IG,
                    "type": "IG",
                    "version": "3.4",
                    "standards_file": "data_tabulation/SDTMIG_v3.4.csv",
                },
                {
                    "name": CT,
                    "type": "CT",
                    "version": "2026-03-27",
                    "standards_file": CT_FILE,
                },
                {
                    "name": ADAM,
                    "type": "IG",
                    "version": "1.3",
                    "standards_file": "data_analysis/ADaMIG_v1.3.csv",
                },
            ],
        },
    )


@pytest.fixture
def std(window, tmp_path):
    """The window on a tree with no datasets or codelists and a standards folder."""
    folder = Path(
        shutil.copytree(SHARED_TESTS / "fixtures" / "cl-dsb", tmp_path / "csv")
    )
    for sub in ("datasets", "codelists"):
        for path in (window.root / sub).glob("*.yaml"):
            path.unlink()
    _standards(window.root, folder)
    window.tree_changed()
    window.std_folder = folder
    return window


def _dataset(root: Path, *variables: dict) -> None:
    rows = [{"label": v["name"], "type": "text", **v} for v in variables]
    data = {"name": "DM", "label": "Demographics", "structure": "x", "variables": rows}
    tree.save_object(root, "datasets", "dm", data)


def settle(qapp) -> None:
    for _ in range(3):
        QThreadPool.globalInstance().waitForDone()
        qapp.processEvents()


def answer(window, fill):
    """The next dialogs are filled by `fill` and accepted."""

    def run(dialog):
        fill(dialog)
        assert dialog.ok.isEnabled(), dialog.problem.text()
        return True

    window.run_dialog = run


def pick(combo, data) -> None:
    index = combo.findData(data)
    assert index >= 0, data
    combo.setCurrentIndex(index)


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout


def versioned(window) -> Path:
    root = window.root
    save_settings(root, {"auto_commit": True})
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "start")
    assert window.open_tree(root)
    return root


def committed(window, qapp, subject: str) -> None:
    settle(qapp)
    assert subject in git(window.root, "log", "-1", "--format=%s")
    assert not git(window.root, "status", "--porcelain", "--untracked-files=all")


# -- the browser ----------------------------------------------------------------


def test_actions_need_a_tree(std):
    menu = next(a.menu() for a in std.menuBar().actions() if a.text() == "&Standards")
    assert all(a.isEnabled() for a in menu.actions())
    std.open_standards()
    assert std.standards_window.isVisible()
    std.close_tree()
    assert std.standards_window is None
    assert not any(a.isEnabled() for a in menu.actions())


def test_ct_uses_the_network_only_on_request(std, qapp, evs):
    root = versioned(std)
    std.open_standards()
    ct = std.standards_window.ct
    settle(qapp)
    assert not evs
    assert "List releases" in ct.status.text()
    ct.standard.setCurrentIndex(ct.standard.findText("ADaM"))  # the fake lists ADaM
    ct.standard.activated.emit(ct.standard.currentIndex())
    assert not ct.download_button.isEnabled()

    ct.list_button.click()
    settle(qapp)
    assert evs and ct.release.count() == 2
    assert ct.release.currentData() == "2026-03-27"
    assert ct.download_button.isEnabled() and not ct.save_button.isEnabled()

    ct.download_button.click()
    settle(qapp)
    assert ct.model.rowCount() == 2 and "on disk" in ct.release.currentText()
    ct.filter.setText("ny")  # the exact value comes first
    ct.filter.returnPressed.emit()
    settle(qapp)
    assert ct.terms.rowCount() == 2
    assert "No Yes Response" in ct.heading.text()
    ct.term_filter.setText("yes")
    assert ct.term_proxy.rowCount() == 1
    ct.term_view.selectRow(0)
    assert "Code: Y" in ct.detail.toPlainText()

    asked = len(evs)
    ct.save_button.click()
    saved = std.std_folder / "terminology/adam/ADaM_CT_2026-03-27.csv"
    assert "RACE," in saved.read_text() and "Saved" in ct.status.text()
    assert len(evs) == asked
    assert git(root, "status", "--porcelain") == ""


def test_a_network_error_is_shown(std, qapp, monkeypatch):
    def down(*_args, **_kwargs):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(nci_evs.urllib.request, "urlopen", down)
    std.open_standards()
    ct = std.standards_window.ct
    ct.list_releases()
    settle(qapp)
    assert "no route to host" in ct.status.text() and ct.list_button.isEnabled()


def test_folder_tab_lists_filters_searches_and_opens(std, qapp):
    std.open_standards()
    tab = std.standards_window.folder
    assert tab.status.text() == str(std.std_folder)
    groups = [tab.files.topLevelItem(i).text(0) for i in range(3)]
    assert groups == ["data_analysis", "data_tabulation", "terminology/sdtm"]
    tab.file_filter.setText("adam")
    assert tab.files.topLevelItem(1).isHidden()
    tab.files.setCurrentItem(tab.files.topLevelItem(0).child(0))
    settle(qapp)
    total = tab.model.rowCount()
    assert total and "Variable Name" in tab.model.headers
    tab.row_filter.setText("usubjid")
    tab.filter_rows()
    assert 0 < tab.proxy.rowCount() < total
    tab.view.selectRow(0)
    assert "USUBJID" in tab.detail.toPlainText()

    tab.search.setText("AGEU")
    tab.run_search()
    settle(qapp)
    assert tab.model.headers == ["File", "Row"] and tab.model.rowCount()
    tab.view.activated.emit(tab.proxy.index(0, 0))
    settle(qapp)
    assert tab.path.endswith(".csv") and tab.row_filter.text() == "AGEU"
    assert 0 < tab.proxy.rowCount() < tab.model.rowCount()
    tab.open_raw()
    assert std.opened == [std.std_folder / tab.path]


def test_folder_tab_sets_and_creates_the_folder(std, qapp, tmp_path):
    _standards(std.root, tmp_path / "new")
    versioned(std)
    std.open_standards()
    tab = std.standards_window.folder
    assert not tab.create_button.isHidden() and "does not exist" in tab.status.text()
    tab.create_button.click()
    assert (tmp_path / "new").is_dir() and tab.create_button.isHidden()
    tab.use_folder(str(std.std_folder))  # the first action may still be committing
    settle(qapp)
    assert tab.files.topLevelItemCount() == 3
    assert tree.read_object(std.root, "standards", "standards")[
        "standards_folder"
    ] == str(std.std_folder)
    committed(std, qapp, "standards folder")


def test_an_empty_folder_has_no_joke_for_the_manager(std, tmp_path):
    (tmp_path / "empty").mkdir()
    _standards(std.root, tmp_path / "empty")
    before = theme.name
    theme.use("manager")
    std.open_standards()
    text = std.standards_window.folder.heading.text()
    theme.use(before)
    assert text == "No CSV files in this folder yet."


# -- making objects -------------------------------------------------------------


def test_new_dataset_from_a_standard(std, qapp):
    versioned(std)

    def fill(dialog):
        assert isinstance(dialog, NewDatasetDialog)
        assert not dialog.ok.isEnabled()
        pick(dialog.standard, IG)
        pick(dialog.unit, "AE")
        assert dialog.name.text() == "AE" and dialog.variables.rowCount()

    answer(std, fill)
    std.dataset_from_standard()
    data = tree.read_object(std.root, "datasets", "ae")
    assert data["domain"] == "AE" and data["purpose"] == "Tabulation"
    assert data["standard"] == IG and data["variables"]
    assert std.current().document.key == "ae"
    committed(std, qapp, "Create dataset AE from SDTMIG")


def test_new_codelists_renamed_trimmed_and_linked(std, qapp):
    versioned(std)
    dialog_terms = {}

    def fill(dialog):
        assert isinstance(dialog, NewCodelistDialog)
        settle(qapp)
        value = dialog.values.index
        for name in ("SEX", "NY"):
            dialog.model.check([value(name)], True)
        dialog.chosen_list.setCurrentRow(list(dialog.picked).index("SEX"))
        dialog.name.setText("SEX_DM")
        dialog.name.textEdited.emit("SEX_DM")
        dialog.terms.check([0], False)
        assert "kept" in dialog.kept.text()
        dialog_terms["SEX"] = dialog.picked["SEX"]["terms"]

    answer(std, fill)
    std.codelists_from_standard()
    sex = tree.read_object(std.root, "codelists", "sex_dm")
    ny = tree.read_object(std.root, "codelists", "ny")
    assert sex["name"] == "SEX_DM" and sex["standard"] == CT
    assert len(sex["terms"]) == len(dialog_terms["SEX"]) - 1 and ny["terms"]
    committed(std, qapp, "Create codelists from SDTMCT")


def test_a_paired_codelist_is_offered_linked(std, qapp):
    def fill(dialog):
        settle(qapp)
        for name in ("SEX", "NY"):
            dialog.model.check([dialog.values.index(name)], True)
        dialog.chosen_list.setCurrentRow(1)
        second = dialog.current
        dialog.name.setText("SEXCD")
        dialog.name.textEdited.emit("SEXCD")
        dialog.chosen_list.setCurrentRow(0)
        first = dialog.picked[dialog.current]
        first["name"] = "SEX"
        dialog._show_link()
        assert not dialog.link.isHidden() and "SEXCD" in dialog.link.text()
        assert not dialog.term_view.isEnabled()
        items = {i["value"]: i for i in dialog.items()}
        assert items[dialog.current]["link_to"] == "SEXCD" and second != dialog.current

    std.run_dialog = lambda dialog: fill(dialog) or False
    std.codelists_from_standard()


def test_no_terms_kept_is_refused(std, qapp):
    dialog = NewCodelistDialog(std.root, std)
    settle(qapp)
    dialog.model.check([dialog.values.index("SEX")], True)
    dialog.none_button.click()
    dialog.accept()
    assert "No terms kept" in dialog.problem.text() and dialog.result() == 0


def test_enter_in_a_filter_creates_nothing(std, qapp):
    dialog = NewCodelistDialog(std.root, std)
    settle(qapp)
    dialog.show()
    dialog.model.check([dialog.values.index("SEX")], True)
    QTest.keyClick(dialog.search, Qt.Key.Key_Return)
    assert dialog.isVisible() and not dialog.ok.isDefault()


def test_missing_codelists(std, qapp):
    _dataset(
        std.root, {"name": "SEX", "codelist": "sex"}, {"name": "X", "codelist": "no"}
    )
    versioned(std)

    def run(dialog):
        settle(qapp)
        assert "1 referenced" in dialog.missing_button.text()
        assert dialog.unresolved.text().endswith(": no")
        dialog.missing_button.click()
        return dialog.result() == 1

    std.run_dialog = run
    std.codelists_from_standard()
    assert tree.read_object(std.root, "codelists", "sex")["name"] == "SEX"
    committed(std, qapp, "Add missing codelists")


def test_add_variables_is_an_edit_to_review(std, qapp):
    _dataset(std.root, {"name": "STUDYID"})
    std.tree_changed()
    editor = std.open_object("datasets", "dm")

    def fill(dialog):
        assert isinstance(dialog, AddVariablesDialog)
        settle(qapp)
        pick(dialog.standard, IG)
        pick(dialog.unit, "DM")
        shown = dialog.proxy.rowCount()
        dialog.search.setText("subject identifier for the study")
        assert 0 < dialog.proxy.rowCount() < shown
        dialog.search.clear()
        here = next(i for i, r in enumerate(dialog.rows) if r["name"] == "STUDYID")
        assert (
            dialog.model.flags(dialog.model.index(here, 0)) == Qt.ItemFlag.NoItemFlags
        )
        next(
            b
            for b in dialog.findChildren(QPushButton)
            if b.text() == "Select all shown"
        ).click()
        assert here not in dialog.model.checked

    answer(std, fill)
    button = next(
        b for b in editor.findChildren(QPushButton) if b.text() == "From standards..."
    )
    button.click()
    names = [v["name"] for v in editor.document.data["variables"]]
    assert names[0] == "STUDYID" and "USUBJID" in names
    assert len(names) == len(set(names)) and editor.document.dirty
    assert len(tree.read_object(std.root, "datasets", "dm")["variables"]) == 1
    editor.undo_stack.undo()
    assert len(editor.document.data["variables"]) == 1


def test_standards_file_tab_creates_the_folder_and_adds_a_file(std, qapp, tmp_path):
    _standards(std.root, tmp_path / "later")
    versioned(std)
    editor = std.open_object("standards", "standards")
    panel = editor.folder_panel
    assert panel.create_button.isVisible() and not panel.add_button.isEnabled()
    panel.create_button.click()
    assert (tmp_path / "later").is_dir() and not panel.create_button.isVisible()
    shutil.copytree(std.std_folder, tmp_path / "later", dirs_exist_ok=True)
    editor.refresh()
    assert "3 CSV" in panel.status.text()

    def fill(dialog):
        assert isinstance(dialog, StandardFileDialog)
        dialog.file.setCurrentIndex(dialog.file.findText(CT_FILE))

    answer(std, fill)
    panel.add_button.click()
    added = editor.document.data["standards"][-1]
    assert added["type"] == "CT" and added["standards_file"] == CT_FILE
    assert added["version"] == "2026-03-27" and editor.document.dirty
    assert not editor.document.errors()


def test_small_equivalents_of_the_web_javascript():
    row = {"name": "TRTxxP", "label": "", "type": "text", "mandatory": False}
    assert "sas_field_name" not in operations.variable_from_standard(row)
    assert operations.paired_source("lbtest", ["X", "LBTESTCD"]) == "LBTESTCD"
    assert operations.paired_source("", ["CD"]) == ""


# -- what the standards say while editing -----------------------------------------


def _codelist(root: Path, *terms: dict, name: str = "SEX", **more) -> None:
    data = {"name": name, "type": "text", "terms": list(terms), **more}
    tree.save_object(root, "codelists", name.lower(), data)


def hinted(window, qapp, kind: str, key: str):
    """The object's tab once the standards have been read."""
    window.tree_changed()
    editor = window.open_object(kind, key)
    settle(qapp)
    return editor


def set_cell(editor, row: int, name: str, text: str) -> None:
    model = editor.listing.model
    column = [s.name for s in model.specs].index(name)
    assert model.setData(model.index(row, column), text, Qt.ItemDataRole.EditRole)


def names_of(editor, *path) -> list[str]:
    field = next(f for f in editor.findChildren(Field) if f.path == path)
    return field.current.edit.completer().model().stringList()


def test_variable_suggestions_details_and_codelist_warning(std, qapp):
    _codelist(std.root, {"code": "F"}, name="OTHER")
    _codelist(std.root, {"code": "F"}, name="SEX_DM", nci_code="C66731")
    _dataset(std.root, {"name": "SEX", "codelist": "OTHER"}, {"name": "NOTINIG"})
    editor = hinted(std, qapp, "datasets", "dm")
    editor.listing.select(0)

    assert names_of(editor, "variables", 0, "codelist")[0] == "sex"
    assert "SEX_DM" in names_of(editor, "variables", 0, "codelist")
    assert "Record Qualifier" in names_of(editor, "variables", 0, "role")
    assert "SDTMIG / DM" in editor.listing.note_text.text()
    section = editor.listing.standard
    assert not section.isHidden() and "SDTMIG / DM" in section.header.text()
    assert "Sex of the subject." in editor.listing.standard_text.text()

    path = ("variables", 0, "codelist")
    message = editor.caution_text(path)
    assert "Standard expects codelist sex (C66731)" in message
    assert "has no NCI Code" in message and "This tree has SEX_DM" in message
    model = editor.listing.model
    column = [s.name for s in model.specs].index("codelist")
    assert model.index(0, column).data(Qt.ItemDataRole.ToolTipRole) == message
    field = next(f for f in editor.findChildren(Field) if f.path == path)
    assert field.caution.text() == message and not field.caution.isHidden()

    set_cell(editor, 0, "codelist", "SEX_DM")  # renamed, but the same C-code
    assert editor.caution_text(path) == ""

    editor.undo_stack.undo()
    editor.listing.select(1)
    assert editor.listing.standard.isHidden()


def test_hints_never_mark_an_object_as_edited(std, qapp):
    # disagrees with the CT: F has no NCI code, X is not marked Extended
    _codelist(std.root, {"code": "F"}, {"code": "X"})
    _dataset(std.root, {"name": "SEX"})
    std.set_autosave(True)
    before = (std.root / "codelists/sex.yaml").read_bytes()
    editor = hinted(std, qapp, "codelists", "sex")
    dataset = hinted(std, qapp, "datasets", "dm")
    for each in (editor, dataset):
        assert not each.document.dirty and each.undo_stack.count() == 0
    assert (std.root / "codelists/sex.yaml").read_bytes() == before

    listing = editor.listing
    assert "Standard CT: SDTMCT / SEX" in listing.note_text.text()
    assert listing.note_button.text() == "Align 2 value(s) with the CT"
    listing.note_button.click()
    terms = editor.document.data["terms"]
    assert terms == [
        {"code": "F", "nci_code": "C16576"},
        {"code": "X", "extended": True},
    ]
    assert editor.undo_stack.count() == 1 and listing.note_button.isHidden()
    editor.undo_stack.undo()
    assert not editor.document.dirty


def test_a_term_is_filled_from_the_ct_in_one_undo_step(std, qapp):
    _codelist(std.root, {"code": "F", "decode": "Female", "nci_code": "C16576"})
    editor = hinted(std, qapp, "codelists", "sex")
    editor.listing.add_row()
    steps = editor.undo_stack.index()
    terms = lambda: editor.document.data["terms"]

    set_cell(editor, 1, "code", "M")
    assert terms()[1] == {"code": "M", "decode": "Male", "nci_code": "C20197"}
    assert editor.undo_stack.index() == steps + 1
    editor.undo_stack.undo()
    assert terms()[1] == {}
    editor.undo_stack.redo()
    assert terms()[1]["decode"] == "Male"

    set_cell(editor, 1, "code", "ZZ")  # not CT: Extended, no NCI code
    assert terms()[1] == {"code": "ZZ", "decode": "Male", "extended": True}
    model = editor.listing.model
    nci = [s.name for s in model.specs].index("nci_code")
    assert not model.flags(model.index(1, nci)) & Qt.ItemFlag.ItemIsEditable
    assert model.flags(model.index(0, nci)) & Qt.ItemFlag.ItemIsEditable

    set_cell(editor, 1, "decode", "unknown")  # decodes match loosely
    assert terms()[1] == {"code": "U", "decode": "unknown", "nci_code": "C17998"}

    set_cell(editor, 1, "code", "F")  # a duplicate: left as typed, and an error
    assert terms()[1]["code"] == "F" and terms()[1]["decode"] == "unknown"
    assert editor.document.errors()
    set_cell(editor, 1, "decode", "Female")  # nor does a decode make one
    assert terms()[0]["code"] == "F"


def test_typing_and_completing_in_the_details_form_fills_once_done(std, qapp):
    _codelist(std.root, {"code": "F", "decode": "Female"})
    editor = hinted(std, qapp, "codelists", "sex")
    editor.listing.add_row()
    field = next(
        f for f in editor.findChildren(Field) if f.path == ("terms", 1, "code")
    )
    edit = field.current.edit
    assert names_of(editor, "terms", 1, "code") == ["F", "INTERSEX", "M", "U"]
    edit.setFocus()
    QTest.keyClicks(edit, "I")  # the popup offers INTERSEX
    assert editor.document.data["terms"][1] == {"code": "I"}
    popup = edit.completer().popup()
    assert popup.isVisible()
    QTest.keyClick(popup, Qt.Key.Key_Down)
    QTest.keyClick(popup, Qt.Key.Key_Return)
    qapp.processEvents()
    term = editor.document.data["terms"][1]
    assert term["code"] == "INTERSEX" and term["nci_code"] == "C45908"


def test_a_coded_list_gets_no_decode_and_paste_fills(std, qapp):
    _codelist(std.root, {"code": "F"})
    editor = hinted(std, qapp, "codelists", "sex")
    editor.listing.add_row()
    set_cell(editor, 1, "code", "M")
    assert editor.document.data["terms"][1] == {"code": "M", "nci_code": "C20197"}
    editor.listing.select(1, 0)
    steps = editor.undo_stack.index()
    editor.listing.paste("U\nZZ")
    assert editor.document.data["terms"][1:] == [
        {"code": "U", "nci_code": "C17998"},
        {"code": "ZZ", "extended": True},
    ]
    assert editor.undo_stack.index() == steps + 1

    by_row, clear = editor.listing.buttons["rank"].menu().actions()
    by_row.trigger()
    assert [t["rank"] for t in editor.document.data["terms"]] == [1, 2, 3]
    clear.trigger()
    assert not any("rank" in t for t in editor.document.data["terms"])


def test_the_dictionary_menu_comes_from_the_ct(std, qapp):
    data = {"name": "AEDICT", "external": {"dictionary": "Mine", "version": "1"}}
    tree.save_object(std.root, "codelists", "aedict", data)
    editor = hinted(std, qapp, "codelists", "aedict")
    field = next(
        f for f in editor.findChildren(Field) if f.path == ("external", "dictionary")
    )
    combo = field.current.combo
    items = [combo.itemText(i) for i in range(combo.count())]
    assert "CTCAE" in items and combo.currentText() == "Mine"
    assert not editor.document.dirty


def test_hints_are_read_again_when_the_files_change(std, qapp):
    _dataset(std.root, {"name": "SEX"})
    editor = hinted(std, qapp, "datasets", "dm")
    assert editor.standard_sources(0)
    path = std.std_folder / "data_tabulation/SDTMIG_v3.4.csv"
    path.write_text(path.read_text().replace("Sex of the subject.", "Rewritten."))
    editor.refresh()
    settle(qapp)
    assert editor.standard_sources(0)[0]["description"] == "Rewritten."
    (std.root / "standards.yaml").write_text("standards: []\n")
    editor.refresh()
    settle(qapp)
    assert not editor.standard_sources(0)
    assert not editor.document.dirty
