"""Every object of the example tree and of both imported CDISC examples: opening it in
the editor and saving leaves the file byte-identical; editing one field through its
widget changes that line only.
"""

import difflib
import shutil

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QAbstractButton

from defineyaml import tree
from defineyaml_qt.document import Document
from defineyaml_qt.editor import ObjectEditor
from defineyaml_qt.forms import Form
from defineyaml_qt.inputs import ConditionsEditor
from defineyaml_qt.refs import RefIndex
from defineyaml_qt.tables import ListEditor
from defineyaml_qt.widgets import LineEditor, MultilineEditor


@pytest.fixture(params=["example", "sdtm", "adam"])
def any_tree(request, tmp_path, tree_dir, imported_trees):
    if request.param == "example":
        return tree_dir
    return shutil.copytree(imported_trees[request.param], tmp_path / request.param)


_NOT_TEXT = ("oid", "length", "significant_digits", "version", "variable")


def _objects(root):
    for kind in tree.KIND_SPECS:
        for item in tree.list_items(root, kind):
            yield kind, item["key"]


def _visit_rows(editor):
    """Show every row's details, so every widget gets every value."""
    if isinstance(editor.listing, ConditionsEditor):
        for row in range(len(editor.listing.table.rows)):
            editor.listing.focus_path((row,))
    elif editor.listing:
        for row in range(editor.listing.model.rowCount()):
            editor.listing.select(row)


def _changed_lines(before: str, after: str) -> list[str]:
    diff = difflib.unified_diff(before.splitlines(), after.splitlines(), n=0)
    return [x for x in diff if x[:1] in "+-" and x[:3] not in ("+++", "---")]


def _type_in_cell(listing: ListEditor) -> None:
    names = [s.name for s in listing.model.specs]
    index = listing.model.index(
        0, names.index("values" if "values" in names else names[0])
    )
    listing.model.setData(index, index.data() + "9")


def _type_in_first_text(form: Form) -> bool:
    """Type one character into a text field or cell, looking into sections and lists."""
    for field in form.fields.values():
        widget = field.current
        if field.spec.name in _NOT_TEXT:
            continue
        if isinstance(widget, LineEditor) and widget.edit.text():
            widget.edit.end(False)
            widget.edit.insert("9")
            widget.edit.textEdited.emit(widget.edit.text())
            return True
        if type(widget) is MultilineEditor and widget.edit.text():
            widget.edit.moveCursor(QTextCursor.MoveOperation.Start)
            widget.edit.insertPlainText("9")
            return True
        if isinstance(widget, ListEditor) and widget.model.rowCount():
            widget.select(0)
            if not widget.details:
                _type_in_cell(widget)
                return True
            if _type_in_first_text(widget.details):
                return True
        if isinstance(widget, Form) and _type_in_first_text(widget):
            return True
    return False


def test_open_and_save_is_byte_identical(qapp, any_tree):
    refs = RefIndex(any_tree)
    count = 0
    for kind, key in _objects(any_tree):
        doc = Document.open(any_tree, kind, key)
        before = doc.path.read_bytes()
        editor = ObjectEditor(doc, refs)
        _visit_rows(editor)
        for header in editor.findChildren(QAbstractButton):
            if header.isCheckable() and header.text():
                header.setChecked(True)  # open every section
        assert not doc.dirty, f"{kind}/{key} changed by being shown: {doc.data}"
        assert editor.undo_stack.count() == 0
        assert doc.errors() == [], f"{kind}/{key}"
        doc.save()
        assert doc.path.read_bytes() == before, f"{kind}/{key}"
        doc.save(force=True)  # even a real write of unchanged data
        assert doc.path.read_bytes() == before, f"{kind}/{key} rewritten"
        editor.deleteLater()
        qapp.processEvents()
        count += 1
    assert count >= 40


def test_editing_one_field_changes_one_line(qapp, any_tree):
    refs = RefIndex(any_tree)
    skipped = []
    for kind, key in _objects(any_tree):
        doc = Document.open(any_tree, kind, key)
        before = doc.path.read_text(encoding="utf-8")
        editor = ObjectEditor(doc, refs)
        forms = [editor.form]
        conditions = isinstance(editor.listing, ConditionsEditor)
        if not conditions and editor.listing and editor.listing.model.rowCount():
            editor.listing.select(editor.listing.model.rowCount() - 1)
            forms.insert(0, editor.listing.details)
        if conditions and editor.listing.table.rows:
            values = editor.listing.table.values.item(0)
            values.setText(values.text() + "9")
        elif not any(map(_type_in_first_text, forms)) and editor.listing:
            _type_in_cell(editor.listing)
        if doc.dirty and not doc.errors():
            doc.save()
            # one contiguous block: the field's line (a long text re-wraps)
            matcher = difflib.SequenceMatcher(
                None,
                before.splitlines(),
                doc.path.read_text(encoding="utf-8").splitlines(),
                False,
            )
            hunks = [op for op in matcher.get_opcodes() if op[0] != "equal"]
            assert len(hunks) == 1, f"{kind}/{key}: {hunks}"
            assert Document.open(any_tree, kind, key).data == doc.data
        else:
            skipped.append(f"{kind}/{key}")
        editor.deleteLater()
        qapp.processEvents()
    assert skipped == []


def test_every_leaf_edit_changes_only_its_line(any_tree):
    """The save path alone, for one value of each distinct field of each object."""

    def leaves(node, path=()):
        if isinstance(node, dict):
            for k, v in node.items():
                yield from leaves(v, (*path, k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                yield from leaves(v, (*path, i))
        elif isinstance(node, str) and "\n" not in node:
            yield path, node

    for kind, key in _objects(any_tree):
        doc = Document.open(any_tree, kind, key)
        before = doc.path.read_bytes()
        seen = set()
        for path, value in leaves(doc.data):
            signature = tuple(p for p in path if isinstance(p, str))
            if signature in seen:
                continue
            seen.add(signature)
            doc.set(path, value + "x")
            if not doc.errors():
                doc.save(force=True)
                lines = _changed_lines(
                    before.decode(), doc.path.read_text(encoding="utf-8")
                )
                assert len(lines) == 2, f"{kind}/{key} {path}: {lines}"
                doc.path.write_bytes(before)
            doc.set(path, value)
