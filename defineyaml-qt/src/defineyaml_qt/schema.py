"""Field descriptions generated from the core pydantic models, plus the few
presentation overrides (labels, column order, hidden and multiline fields). No GUI.
"""

from __future__ import annotations

import types
from dataclasses import dataclass, field
from functools import cache
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel
from pydantic_core import PydanticUndefined

from defineyaml import ct
from defineyaml.models import (
    AnalysisDataset,
    AnalysisResult,
    DocumentsFile,
    EnumeratedCodeList,
    MethodDef,
    RangeCheck,
    RefByOid,
    ResultDisplay,
    StandardDef,
    StandardsFile,
    Term,
    ValueItem,
    ValueListDef,
    Variable,
    WhereAny,
    WhereClauseDef,
)
from defineyaml.models.codelist import ExternalCodeList
from defineyaml.models.common import TranslatableModel
from defineyaml.models.dataset import Dataset

from .document import MISSING


@dataclass(frozen=True)
class FieldSpec:
    name: str  # the key as YAML spells it
    label: str
    # text multiline code int number bool enum ref where pages strlist reflist
    # object list one_or_many map (dict of texts) map2 (dict of dicts) yaml
    kind: str
    required: bool = False
    default: Any = MISSING
    choices: tuple[str, ...] = ()
    model: type[BaseModel] | None = None  # object / list / one_or_many
    target: str = ""  # what a ref or reflist names
    help: str = ""
    hidden: bool = False  # off by default as a table column
    advanced: bool = field(default=False)


# The field that holds an object's main list, edited as a table beside the form.
MAIN_LIST: dict[type[BaseModel], str] = {
    Dataset: "variables",
    EnumeratedCodeList: "terms",
    ResultDisplay: "results",
    ValueListDef: "entries",
    StandardsFile: "standards",
    DocumentsFile: "documents",
    MethodDef: "expressions",
    WhereClauseDef: "conditions",
}

# Column / form order where it differs from the model's (static/app/specs.js).
_ORDER: dict[type[BaseModel], tuple[str, ...]] = {
    Variable: [
        "name",
        "label",
        "type",
        "length",
        "codelist",
        "origin",
        "mandatory",
        "role",
        "role_codelist",
        "method",
        "comment",
        "valuelist",
        "display_format",
        "significant_digits",
        "sas_field_name",
        "same_as",
        "aliases",
        "is_non_standard",
        "has_no_data",
        "oid",
    ],
    StandardDef: [
        "name",
        "type",
        "version",
        "publishing_set",
        "status",
        "comment",
        "oid",
        "standards_file",
    ],
}
_ORDER[ValueItem] = (*_ORDER[Variable], "key_sequence")

_HIDDEN: dict[type[BaseModel], frozenset[str]] = {
    Variable: frozenset(
        [
            "role_codelist",
            "sas_field_name",
            "same_as",
            "aliases",
            "is_non_standard",
            "has_no_data",
            "oid",
        ]
    ),
    Term: frozenset(["aliases", "rank"]),
}
_HIDDEN[ValueItem] = _HIDDEN[Variable]

_LABELS = {
    "cls": "Class",
    "oid": "OID override",
    "nci_code": "NCI code",
    "odm": "ODM header",
    "file_oid": "File OID",
    "sas_field_name": "SAS field name",
    "sas_dataset_name": "SAS dataset name",
    "sas_format_name": "SAS format name",
    "is_non_standard": "Non-standard",
    "has_no_data": "No data",
    "is_reference_data": "Reference data",
    "same_as": "Same as",
    "extended": "Extended value",
    "standards_file": "Local CSV",
    "annotated_crf": "Annotated CRF",
    "valuelist": "Value list",
    "any": "Any of",
    "schema_location": "Schema location",
}

_HELP = {
    "label": "Variable labels are capped at 40 characters in xpt v5.",
    "oid": "Only to keep an OID that differs from the derived one.",
    "keys": "Key variables in order, one per line.",
    "sas_field_name": "Defaults to Name if left blank.",
    "same_as": "DATASET.VARIABLE this variable shares its definition with.",
    "data_source": "Who provided the value (def:Origin/@Source).",
    "source": "Predecessor origin only: the DATASET.VARIABLE it is copied from.",
    "language": "The language of every plain text in the tree (xml:lang). Others go in "
    "Translations. FDA submissions are English.",
    "schema_location": "xsi:schemaLocation of the ODM element: namespace and location.",
    "translations": "The same text in other languages, one per language tag (lt, en-GB).",
    "pages": "Page numbers, PDF bookmarks (named destinations) or a range.",
}

_MULTILINE = {
    "description",
    "structure",
}

_REF_TARGETS = {
    "codelist": "codelists",
    "role_codelist": "codelists",
    "linked_to": "codelists",
    "method": "methods",
    "comment": "comments",
    "join_comment": "comments",
    "standard": "standards",
    "document": "documents",
    "ref": "documents",
    "where": "whereclauses",
    "same_as": "items",
    "parameter": "items",
    "variable": "items",
    "dataset": "datasets",
    "valuelist": "valuelists",
    "annotated_crf": "documents",
    "supplemental_docs": "documents",
    "dataset_order": "datasets",
    "variables": "variables",
}


def _suggestions(model: type[BaseModel], name: str) -> tuple[str, ...]:
    """Extensible terminology offered in an editable drop-down."""
    if model is Dataset and name == "cls":
        return tuple(ct.ITEM_GROUP_CLASSES)
    if model is AnalysisResult and name == "reason":
        return tuple(ct.ANALYSIS_REASON_CT)
    if model is AnalysisResult and name == "purpose":
        return tuple(ct.ANALYSIS_PURPOSE_CT)
    if model is StandardDef and name == "name":
        return tuple(ct.STANDARD_NAMES)
    if model is StandardDef and name == "publishing_set":
        return tuple(ct.STANDARD_PUBLISHING_SETS)
    if model is ExternalCodeList and name == "dictionary":
        return ("MedDRA",)  # the menu is filled from CT C66788 (editor.suggestions)
    return ()


def _strip_optional(annotation: Any) -> tuple[Any, ...]:
    if get_origin(annotation) in (Union, types.UnionType):
        return tuple(a for a in get_args(annotation) if a is not type(None))
    return (annotation,)


def _is_model(tp: Any) -> bool:
    return isinstance(tp, type) and issubclass(tp, BaseModel)


def _unwrap(annotation: Any) -> Any:
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return annotation


def _dict_kind(annotation: Any) -> str:
    """ "map" for dict[str, text], "map2" for dict[str, dict[str, text]]."""
    args = get_args(annotation)
    if len(args) != 2:
        return "yaml"
    value = _unwrap(args[1])
    if get_origin(value) is dict:
        return "map2" if _dict_kind(value) == "map" else "yaml"
    return "map" if _strip_optional(value)[0] is str else "yaml"


def _classify(model: type[BaseModel], name: str, annotation: Any) -> dict:
    args = _strip_optional(annotation)
    target = _REF_TARGETS.get(name, "")
    if set(args) == {str, RefByOid}:
        return {"kind": "ref", "target": target}
    if len(args) > 1:
        if name == "pages":
            return {"kind": "pages"}
        if name == "where":
            alternatives = ("any",) if WhereAny in args else ()
            return {"kind": "where", "target": target, "choices": alternatives}
        models = [a for a in args if _is_model(a)]
        if len(args) == 2 and len(models) == 1:
            other = next(a for a in args if a is not models[0])
            if get_origin(other) is list and get_args(other) == (models[0],):
                return {"kind": "one_or_many", "model": models[0]}
        if set(args) == {int, float}:
            return {"kind": "number"}
        return {"kind": "yaml"}
    tp = _unwrap(args[0])
    if get_origin(tp) is dict:
        return {"kind": _dict_kind(tp)}
    if _is_model(tp):
        return {"kind": "object", "model": tp}
    if get_origin(tp) is list:
        (item,) = get_args(tp)
        if name == "any":
            return {"kind": "where"}
        if _is_model(item):
            return {"kind": "list", "model": item}
        if set(_strip_optional(item)) == {str, RefByOid}:
            return {"kind": "reflist", "target": target}
        if item is str:
            return {"kind": "reflist" if target else "strlist", "target": target}
        return {"kind": "yaml"}
    if get_origin(tp) is Literal:
        return {"kind": "enum", "choices": tuple(get_args(tp))}
    if tp is bool:
        return {"kind": "bool"}
    if tp is int:
        return {"kind": "int"}
    if tp is str:
        # str fields that name another object
        if name == "linked_to" or (model is ValueListDef and name == "dataset"):
            return {"kind": "ref", "target": target}
        if name == "code":
            return {"kind": "code"}
        long = name in _MULTILINE or (model is ResultDisplay and name == "title")
        return {"kind": "multiline" if long else "text"}
    return {"kind": "yaml"}


@cache
def describe(model: type[BaseModel]) -> tuple[FieldSpec, ...]:
    """The fields of one model, in presentation order."""
    specs = []
    for name, info in model.model_fields.items():
        key = info.alias or name
        kind = _classify(model, name, info.annotation)
        if model in (Term, RangeCheck) and name == "code":
            kind = {"kind": "text"}  # a coded value, not program code
        if model is Dataset and name == "keys":
            kind = {"kind": "strlist", "target": ""}
        if model is AnalysisDataset and name == "variables":
            kind = {"kind": "reflist", "target": "variables"}
        choices = kind.pop("choices", ()) or _suggestions(model, name)
        if issubclass(model, TranslatableModel) and name == "translations":
            choices = model.translatable
        default = info.get_default(call_default_factory=True)
        specs.append(
            FieldSpec(
                name=key,
                label=_LABELS.get(name, name.replace("_", " ").capitalize()),
                required=info.is_required(),
                default=MISSING if default is PydanticUndefined else default,
                choices=choices,
                help=_HELP.get(name, ""),
                hidden=name in _HIDDEN.get(model, ())
                or kind["kind"] in ("map", "map2"),
                advanced=name == "oid",
                **kind,
            )
        )
    order = _ORDER.get(model)
    if order:
        specs.sort(key=lambda s: order.index(s.name) if s.name in order else len(order))
    return tuple(specs)
