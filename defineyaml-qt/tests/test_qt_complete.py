"""The editor is complete: every field of every model, reachable from the ten object
kinds, can be set and cleared through its widget, starting from an empty object, and
what was saved is what was typed. Cases are enumerated from the pydantic models, so a
new field is covered (or fails here) without anyone remembering it.
"""

from typing import Any, get_args

import pytest
from pydantic import BaseModel, TypeAdapter
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyleOptionViewItem, QTableWidgetItem

from defineyaml import tree
from defineyaml.models import (
    AnalysisResult,
    Dataset,
    EnumeratedCodeList,
    ExternalCodeListDef,
    MethodDef,
    Origin,
    PageRange,
    RangeCheck,
    RefByOid,
    ResultDisplay,
    ValueListDef,
    Variable,
    WhereAny,
    WhereClauseDef,
)
from defineyaml.models.common import DefineBaseModel, TranslatableModel
from defineyaml.models.study import OdmHeader
from defineyaml_qt.document import MISSING, Document, lookup
from defineyaml_qt.editor import ObjectEditor
from defineyaml_qt.forms import Form
from defineyaml_qt.inputs import (
    ConditionsEditor,
    MapEditor,
    PagesEditor,
    WhereEditor,
)
from defineyaml_qt.refs import RefIndex
from defineyaml_qt.schema import FieldSpec, describe
from defineyaml_qt.tables import ListEditor
from defineyaml_qt.widgets import (
    BoolEditor,
    ChoiceEditor,
    LineEditor,
    MultilineEditor,
    YamlEditor,
)

# Fields whose widget is allowed to be the raw YAML text box. Empty, and to stay so.
YAML_ALLOWED: set[tuple[type, str]] = set()

# Models that are the value of one widget rather than a form of their own; their
# fields are listed so that a new one is noticed (and the widget taught about it).
COMPOSITE = {
    RefByOid: {"oid"},  # "oid:X" typed into any reference field
    PageRange: {"first", "last"},  # the "First to last" form of the pages widget
    WhereAny: {"any"},  # the "Any of" form of the where widget
}

# A rule the model enforces between fields: what has to be there first.
BEFORE: dict[tuple[type, str], dict[str, Any]] = {
    (Origin, "source"): {"type": "Predecessor"},
    (Origin, "description"): {"type": "Derived"},
    (MethodDef, "expressions"): {"description": "How it is derived"},
    (Dataset, "subclasses"): {"class": "OCCURRENCE DATA STRUCTURE"},
}
# Values a rule demands (several values need IN).
SAMPLES = {(RangeCheck, "comparator"): "IN", (OdmHeader, "language"): "lt"}
SECOND = {(OdmHeader, "language"): "en-GB"}  # what "change it" types
# Required by a validator, not by the field's type: there is no "without it".
REQUIRED_BY_RULE = {(EnumeratedCodeList, "terms")}


def _kinds() -> list[tuple[str, type[BaseModel]]]:
    out = []
    for kind in tree.KIND_SPECS:
        if kind == "codelists":
            out += [(kind, EnumeratedCodeList), (kind, ExternalCodeListDef)]
        else:
            out.append((kind, tree.model_class(kind, {})))
    return out


def _nested_models(annotation: Any):
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
    for arg in get_args(annotation):
        yield from _nested_models(arg)


def _reachable() -> set[type[BaseModel]]:
    seen: set = set()
    todo = [model for _, model in _kinds()]
    while todo:
        model = todo.pop()
        if model not in seen:
            seen.add(model)
            for info in model.model_fields.values():
                todo += _nested_models(info.annotation)
    return seen


def _paths() -> dict[type[BaseModel], tuple[str, type, list]]:
    """model -> (kind, root model, [(owner, field spec)] leading to it)."""
    found = {model: (kind, model, []) for kind, model in _kinds()}
    todo = list(found)
    while todo:
        model = todo.pop(0)
        kind, root, chain = found[model]
        for spec in describe(model):
            child = spec.model
            if model is WhereClauseDef and spec.name == "conditions":
                child = RangeCheck
            if child and child not in found:
                found[child] = (kind, root, [*chain, (model, spec)])
                todo.append(child)
    return found


PATHS = _paths()
# A translation needs a text to translate (each model says which are).
for _model in PATHS:
    if issubclass(_model, TranslatableModel):
        _name = _model.translatable[0]
        BEFORE[(_model, "translations")] = {
            **BEFORE.get((_model, _name), {}),
            _name: "plain",
        }
CASES = [(model, spec) for model in PATHS for spec in describe(model)]


def test_every_reachable_model_is_covered():
    for model in _reachable() - set(PATHS):
        assert model in COMPOSITE, f"{model.__name__} has no widgets"
    for model, fields in COMPOSITE.items():
        assert set(model.model_fields) == fields, model.__name__
    assert issubclass(Variable, DefineBaseModel) and len(PATHS) > 20


def _field(model: type, name: str) -> FieldSpec:
    return next(s for s in describe(model) if s.name == name)


def _takes_oid(model: type[BaseModel], name: str) -> bool:
    info = model.model_fields.get(name)
    return bool(info) and RefByOid in set(_nested_models(info.annotation))


def _sample(spec: FieldSpec) -> Any:
    """A value to type, as the YAML should read it."""
    if spec.kind == "enum":
        return next(c for c in spec.choices if c != spec.default)
    if spec.kind == "text" and spec.choices:
        return spec.choices[-1]
    return {
        "text": "x1",
        "int": 7,
        "number": 1.5,
        "multiline": "first line\nsecond line",
        "code": "data a;\n  set b;\nrun;",
        "bool": True,
        "ref": "Some Name",
        "strlist": ["a", "b"],
        "reflist": ["A", {"oid": "B.1"}],
        "pages": [4, 5],
        "where": "Some Clause",
        "map": {"label": "Libellé"},
        "map2": {(spec.choices or ("label",))[0]: {"fr": "Libellé"}},
    }.get(spec.kind)


def _ref_text(value: Any) -> str:
    return f"oid:{value['oid']}" if isinstance(value, dict) else str(value)


class Driver:
    """Works the widgets of one new object, and nothing but the widgets."""

    def __init__(self, qapp, root, kind: str, model: type[BaseModel]):
        self.qapp, self.root, self.kind, self.model = qapp, root, kind, model
        document = Document(root, kind, kind, {}, is_new=True)
        self.editor = ObjectEditor(document, RefIndex(root))
        if model is ExternalCodeListDef:
            self.editor.kind_box.activated.emit(1)
            self.editor.switch_kind(True)  # the window's part of the signal

    # -- finding the widgets ---------------------------------------------------------
    def node(self, chain: list):
        """The Form, ListEditor (table-only rows) or ConditionsEditor at `chain`,
        adding the rows on the way, and the data path it edits."""
        node, path = self.editor.form, ()
        for depth, (owner, spec) in enumerate(chain):
            path = (*path, spec.name)
            main = self.editor.listing
            if depth == 0 and main and main.path == (spec.name,):
                if isinstance(main, ConditionsEditor):
                    if not main.table.rows:
                        main.table.add.click()
                    return main, (*path, 0)
                node = main
            else:
                field = node.fields[spec.name]
                field.section.open()
                field.refresh()
                node = field.current
            if isinstance(node, ListEditor):
                if not node.model.rowCount():
                    node.buttons["add"].click()
                node.select(0)
                path = (*path, 0)
                node = node.details or node
            assert isinstance(node, (Form, ListEditor)), (owner, spec.name, node)
        return node, path

    def prepare(self, chain: list, model: type, name: str) -> set[str]:
        """What has to be set before `name` may be; returns the fields set."""
        for other, value in BEFORE.get((model, name), {}).items():
            self.set(chain, model, _field(model, other), value)
        return set(BEFORE.get((model, name), {}))

    def fill_required(self, chain: list, model: type, skip: str = "") -> None:
        done = self.prepare(chain, model, skip)
        for spec in describe(model):
            needed = spec.required or (model, spec.name) in REQUIRED_BY_RULE
            if spec.name != skip and spec.name not in done and needed:
                if (model, spec.name) == (EnumeratedCodeList, "terms") and (
                    skip == "linked_to"
                ):
                    continue
                self.create(chain, model, spec)

    def create(self, chain: list, model: type, spec: FieldSpec, value=None) -> Any:
        """Set `spec` of the object at `chain`; returns the expected YAML value."""
        if value is None:
            value = SAMPLES.get((model, spec.name), _sample(spec))
            if spec.kind == "reflist" and not _takes_oid(model, spec.name):
                value = ["A", "B"]
        if model is WhereClauseDef and spec.name == "conditions":
            self.fill_required([*chain, (model, spec)], RangeCheck)
            return MISSING
        if spec.kind in ("object", "one_or_many", "list"):
            child = [*chain, (model, spec)]
            self.node(child)
            self.fill_required(child, spec.model)
            fields = describe(spec.model)
            if not any(s.required for s in fields):  # something, so that it exists
                self.create(child, spec.model, fields[0])
            return MISSING
        self.set(chain, model, spec, value)
        return value

    # -- working them -----------------------------------------------------------------
    def set(self, chain, model, spec, value) -> None:
        node, _ = self.node(chain)
        if isinstance(node, ConditionsEditor):
            self.condition(node.table, spec.name, value)
        elif isinstance(node, ListEditor):
            self.cell(node, spec, value)
        else:
            field = node.fields[spec.name]
            field.refresh()
            widget = field.current
            if (model, spec.name) not in YAML_ALLOWED:
                assert not isinstance(widget, YamlEditor), f"{model.__name__}"
            self.widget(widget, spec, value)
            field.refresh()
            if (model, spec.name) not in YAML_ALLOWED:
                assert not isinstance(field.current, YamlEditor), "fell back to YAML"
        self.qapp.processEvents()

    def widget(self, widget, spec, value) -> None:
        if isinstance(widget, WhereEditor):
            self.where(widget, value)
        elif isinstance(widget, PagesEditor):
            self.pages(widget, value)
        elif isinstance(widget, MapEditor):
            self.map(widget, value)
        elif isinstance(widget, BoolEditor):
            if widget.check.isChecked() != bool(value):
                widget.check.click()
        elif isinstance(widget, ChoiceEditor):
            text = "" if value is None else str(value)
            if widget.combo.isEditable():
                widget.combo.setEditText(text)
            else:
                index = widget.combo.findText(text)
                assert index >= 0, text
                widget.combo.setCurrentIndex(index)
                widget.combo.activated.emit(index)
        elif isinstance(widget, MultilineEditor):
            lines = value if isinstance(value, list) else [value or ""]
            widget.edit.selectAll()
            widget.edit.insertPlainText("\n".join(map(_ref_text, lines)))
        else:
            assert isinstance(widget, LineEditor), widget
            self.type(widget.edit, "" if value is None else _ref_text(value))

    def type(self, edit, text: str) -> None:
        edit.selectAll()
        if text:
            QTest.keyClicks(edit, text)
        else:
            QTest.keyClick(edit, Qt.Key.Key_Delete)

    def pages(self, widget: PagesEditor, value) -> None:
        mode = 0
        if isinstance(value, dict):
            mode = 3
        elif value:
            mode = 1 if isinstance(value[0], int) else 2
        widget.mode.setCurrentIndex(mode)
        widget.mode.activated.emit(mode)
        if mode == 3:
            self.type(widget.first, str(value["first"]))
            self.type(widget.last, str(value["last"]))
        elif mode:
            self.type(widget.list, ", ".join(map(str, value)))

    def where(self, widget: WhereEditor, value) -> None:
        mode = 0
        if isinstance(value, str) or (isinstance(value, dict) and "oid" in value):
            mode = 1
        elif isinstance(value, list) and widget.spec.name != "any":
            mode = 2
        elif value:
            mode = 3
        index = widget.mode.findData(mode)
        assert index >= 0, (widget.spec, mode)
        widget.mode.setCurrentIndex(index)
        widget.mode.activated.emit(index)
        if mode == 1:
            self.type(widget.ref.edit, _ref_text(value))
        elif mode == 2:
            for row, condition in enumerate(value):
                widget.conditions.add.click()
                for key, item in condition.items():
                    self.condition(widget.conditions, key, item, row)
        elif mode == 3:
            branches = value["any"] if isinstance(value, dict) else value
            while widget.branches.count():
                widget.drop_branch.click()
            for branch in branches:
                widget.add_branch.click()
                self.where(widget.sub, branch)

    def condition(self, table, name: str, value, row: int = 0) -> None:
        table.table.setCurrentCell(row, 0)
        if name == "values":
            while table.values.count():
                table.values.setCurrentRow(0)
                table.remove_value()
            for item in value or []:
                table.value.setEditText(item)
                table.add_button.click()
            return
        column = 0 if name == "variable" else 1
        index = table.table.model().index(row, column)
        delegate = table.table.itemDelegate()
        parent = table.table.viewport()
        editor = delegate.createEditor(parent, QStyleOptionViewItem(), index)
        delegate.setEditorData(editor, index)
        text = "" if value is None else _ref_text(value)
        editor.setCurrentText(text) if column else editor.setText(text)
        delegate.setModelData(editor, table.table.model(), index)
        editor.deleteLater()

    def cell(self, listing: ListEditor, spec: FieldSpec, value) -> None:
        column = [s.name for s in listing.model.specs].index(spec.name)
        index = listing.model.index(0, column)
        if spec.kind == "bool":
            state = Qt.CheckState.Checked if value else Qt.CheckState.Unchecked
            listing.model.setData(index, state, Qt.ItemDataRole.CheckStateRole)
            return
        delegate = listing.view.itemDelegate()
        parent = listing.view.viewport()
        editor = delegate.createEditor(parent, QStyleOptionViewItem(), index)
        delegate.setEditorData(editor, index)
        text = "" if value is None else _ref_text(value)
        if hasattr(editor, "setCurrentText"):
            editor.setCurrentText(text)
        else:
            editor.setText(text)
        delegate.setModelData(editor, listing.model, index)
        editor.deleteLater()

    def clear(self, chain, model, spec) -> None:
        node, path = self.node(chain)
        main = self.editor.listing
        if main and main.path == (*path, spec.name):  # the object's main list
            main.select(0)
            main.buttons["delete"].click()
            return
        if spec.kind in ("object", "one_or_many", "list"):
            field = node.fields[spec.name]
            field.section.open()
            field.refresh()
            if spec.kind == "list":
                field.current.select(0)
                field.current.buttons["delete"].click()
            else:
                field.remove_button.click()
            return
        if isinstance(node, Form) and isinstance(
            node.fields[spec.name].current, MapEditor
        ):
            widget = node.fields[spec.name].current
            while widget.table.rowCount():
                widget.remove_row()
            return
        empty = {"bool": False, "strlist": [], "reflist": []}.get(spec.kind)
        self.set(chain, model, spec, empty)

    def map(self, widget: MapEditor, value: dict) -> None:
        rows = [
            (key, lang, text) if widget.deep else (key, text)
            for key, inner in value.items()
            for lang, text in (inner.items() if widget.deep else [(None, inner)])
        ]
        for row, cells in enumerate(rows):
            widget.add_row()
            for column, text in enumerate(cells):
                widget.table.setItem(row, column, QTableWidgetItem(text))

    # -- the file ------------------------------------------------------------------------
    def saved(self, path: tuple) -> Any:
        document = self.editor.document
        assert document.errors() == [], document.data
        document.save(force=True)
        return lookup(tree.read_object(self.root, self.kind, self.kind), path)


@pytest.fixture
def empty_root(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    return root


def _driver(qapp, root, model):
    kind, root_model, chain = PATHS[model]
    return Driver(qapp, root, kind, root_model), chain


@pytest.mark.parametrize(
    ("model", "spec"), CASES, ids=[f"{m.__name__}.{s.name}" for m, s in CASES]
)
def test_field_can_be_created_changed_and_removed(qapp, empty_root, model, spec):
    driver, chain = _driver(qapp, empty_root, model)
    for depth, (owner, step) in enumerate(chain):  # the objects on the way
        driver.fill_required(chain[:depth], owner, step.name)
    driver.node(chain)
    driver.fill_required(chain, model, spec.name)

    expected = driver.create(chain, model, spec)
    _, path = driver.node(chain)
    path = (*path, spec.name)
    saved = driver.saved(path)
    if expected is MISSING:
        assert saved is not MISSING and saved, path
    else:
        assert saved == expected, path

    # change it
    if spec.kind in ("text", "multiline", "code", "int", "ref") and not spec.choices:
        second = {"int": 9, "multiline": "other", "code": "quit;"}.get(spec.kind, "y2")
        second = SECOND.get((model, spec.name), second)
        driver.set(chain, model, spec, second)
        assert driver.saved(path) == second
    referring = spec.kind in ("ref", "where") and spec.name != "any"
    if referring and _takes_oid(model, spec.name):
        driver.set(chain, model, spec, {"oid": "X.1"})
        assert driver.saved(path) == {"oid": "X.1"}

    if spec.required or (model, spec.name) in REQUIRED_BY_RULE:
        return
    driver.clear(chain, model, spec)
    if (model, spec.name) == (EnumeratedCodeList, "linked_to"):
        terms = next(s for s in describe(model) if s.name == "terms")
        driver.editor.reset()  # the view of a linked list has no term table
        driver.create(chain, model, terms)
    assert driver.saved(path) is MISSING, f"{path} is still there"


CONDITION = {"variable": "DS.VAR", "comparator": "IN", "values": ["a, b", "c"]}
WHERE = [
    "Named Clause",
    {"oid": "WC.1"},
    [CONDITION],
    [CONDITION, {"variable": {"oid": "IT.X"}, "comparator": "EQ", "values": ["1"]}],
    {"any": ["Named Clause", [CONDITION]]},
]


@pytest.mark.parametrize("value", WHERE, ids=str)
def test_every_form_of_where(qapp, empty_root, value):
    """Named, by OID, inline and `any:` - on the field that takes all of them."""
    entries = next(s for s in describe(ValueListDef) if s.name == "entries")
    model = entries.model
    driver, chain = _driver(qapp, empty_root, model)
    driver.fill_required([], ValueListDef, "entries")
    driver.fill_required(chain, model)
    spec = next(s for s in describe(model) if s.name == "where")
    driver.set(chain, model, spec, value)
    assert driver.saved(("entries", 0, "where")) == value
    TypeAdapter(model.model_fields["where"].annotation).validate_python(value)
    driver.set(chain, model, spec, None)
    assert driver.saved(("entries", 0, "where")) is MISSING


@pytest.mark.parametrize(
    "value",
    [[4, 5], ["section2.1", "appendix a"], {"first": 4, "last": 9}],
    ids=str,
)
def test_every_form_of_pages(qapp, empty_root, value):
    origin = PATHS[Origin]
    driver, chain = Driver(qapp, empty_root, origin[0], origin[1]), origin[2]
    for depth, (owner, step) in enumerate(chain):
        driver.fill_required(chain[:depth], owner, step.name)
    driver.fill_required(chain, Origin)
    spec = next(s for s in describe(Origin) if s.name == "pages")
    driver.set(chain, Origin, spec, value)
    _, path = driver.node(chain)
    assert driver.saved((*path, "pages")) == value


def test_two_origins(qapp, empty_root):
    driver, chain = _driver(qapp, empty_root, Origin)
    driver.fill_required([], Dataset, "variables")
    driver.fill_required(chain[:1], Variable)
    driver.fill_required(chain, Origin)
    form, _ = driver.node(chain[:1])
    form.fields["origin"].another_button.click()
    listing = form.fields["origin"].current
    assert isinstance(listing, ListEditor) and listing.model.rowCount() == 2
    listing.select(1)
    listing.details.fields["type"].refresh()
    spec = next(s for s in describe(Origin) if s.name == "type")
    driver.widget(listing.details.fields["type"].current, spec, "Collected")
    assert len(driver.saved(("variables", 0, "origin"))) == 2


def test_several_page_refs_and_results(qapp, empty_root):
    driver, chain = _driver(qapp, empty_root, AnalysisResult)
    driver.fill_required([], ResultDisplay, "results")
    driver.fill_required(chain, AnalysisResult)
    driver.editor.listing.add_row()
    assert len(driver.editor.document.data["results"]) == 2
