from __future__ import annotations

from typing import ClassVar

from pydantic import Field

from .common import DefineBaseModel, Ref, TranslatableModel, Translations
from .dataset import Variable
from .whereclause import RangeCheck, WhereAny


class ValueItem(Variable):
    """A value-level variable: a Variable, plus what a dataset states in `keys:`."""

    key_sequence: int | None = Field(default=None, ge=1)  # -> ItemRef/@KeySequence


class ValueListEntry(DefineBaseModel):
    name: str
    # Every value needs one (§5.3.9.2.1, lint), but an imported ItemRef may have none.
    where: Ref | list[RangeCheck] | WhereAny | None = None
    comment: Ref | None = None
    item: ValueItem


class ValueListDef(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("description",)

    dataset: str
    variable: str
    description: str | None = None  # -> def:ValueListDef/Description (§5.3.9.1)
    entries: list[ValueListEntry]
    translations: Translations = Field(default_factory=dict)
    oid: str | None = None
