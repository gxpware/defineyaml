from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, model_validator

from ..ct import ODM_METHOD_TYPES
from .common import DefineBaseModel, TranslatableModel, Translations
from .documents import DocumentRef


class Expression(DefineBaseModel):
    context: str
    code: str


class MethodDef(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("description",)

    name: str
    # ODM MethodType; Define-XML 2.1 §5.3.14 allows only Computation/Imputation (lint).
    type: Literal[ODM_METHOD_TYPES] = "Computation"
    description: str | None = None
    expressions: list[Expression] = Field(default_factory=list)
    # -> def:DocumentRef* (with an optional def:PDFPageRef each) - a method citing the
    # documentation it's specified in, e.g. an ADRG page. Same DocumentRef model, and same
    # maxOccurs="unbounded", as CommentDef.documents; the XSD puts it last in MethodDef's
    # child sequence (Description, FormalExpression*, Alias*, def:DocumentRef*).
    documents: list[DocumentRef] = Field(default_factory=list)
    translations: Translations = Field(default_factory=dict)
    oid: str | None = None

    @model_validator(mode="after")
    def _check_expressions(self) -> MethodDef:
        if self.expressions and not self.description:
            raise ValueError(
                "expressions: requires description: - a receiving system that "
                "cannot interpret the expression falls back to the description"
            )
        # A repeated context is not an error: neither the XSD nor the Define-XML 2.1 spec
        # forbids it, and the CDISC SDTM example has one (MT.BMISN). Lint warns.
        return self
