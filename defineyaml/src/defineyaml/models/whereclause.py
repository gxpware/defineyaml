from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .common import DefineBaseModel, Ref

Comparator = Literal["EQ", "NE", "LT", "LE", "GT", "GE", "IN", "NOTIN"]


class RangeCheck(DefineBaseModel):
    variable: Ref
    comparator: Comparator
    values: list[str]

    @model_validator(mode="after")
    def _multi_value_requires_in(self) -> RangeCheck:
        if len(self.values) > 1 and self.comparator not in ("IN", "NOTIN"):
            raise ValueError("multiple values: require an IN or NOTIN comparator")
        return self


class WhereAny(DefineBaseModel):
    """`where: {any: [...]}` - several def:WhereClauseRef on one value-list ItemRef, which
    Define-XML 2.1 reads as a logical OR (§4.5.1, §5.3.9.2.1). Each branch is a named
    where clause reference or an inline list of conditions (AND)."""

    any: list[Ref | list[RangeCheck]] = Field(min_length=1)


class WhereClauseDef(DefineBaseModel):
    conditions: list[RangeCheck]
    comment: Ref | None = None  # required (at build) when conditions span datasets
    oid: str | None = None
