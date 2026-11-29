from __future__ import annotations

from .common import DefineBaseModel, Ref
from .dataset import Variable
from .whereclause import RangeCheck, WhereAny


class ValueListEntry(DefineBaseModel):
    name: str
    where: Ref | list[RangeCheck] | WhereAny
    comment: Ref | None = None
    item: Variable


class ValueListDef(DefineBaseModel):
    dataset: str
    variable: str
    description: str | None = None  # -> def:ValueListDef/Description (§5.3.9.1)
    entries: list[ValueListEntry]
    oid: str | None = None
