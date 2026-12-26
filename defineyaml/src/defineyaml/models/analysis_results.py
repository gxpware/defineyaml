from __future__ import annotations

from typing import ClassVar

from pydantic import Field, model_validator

from ..oid import slugify
from .common import (
    DefineBaseModel,
    Ref,
    RefByOid,
    TranslatableModel,
    Translations,
)
from .documents import DocumentRef, single_or_list
from .whereclause import RangeCheck

# ARM's ResultDisplay, Documentation and ProgrammingCode each take def:DocumentRef*
# (arm-ns.xsd, maxOccurs="unbounded"): `document:` is the one-reference shorthand,
# `documents:` the list form. Never both; `document_refs()` gives code one shape.


class ProgrammingCode(DefineBaseModel):
    context: str | None = None
    code: str | None = None
    document: DocumentRef | None = None
    documents: list[DocumentRef] = Field(default_factory=list)

    def document_refs(self) -> list[DocumentRef]:
        return single_or_list(self.document, self.documents, where="programming_code")

    @model_validator(mode="after")
    def _one_form(self) -> ProgrammingCode:
        # arm-ns.xsd: arm:Code 0..1, def:DocumentRef 0..* - a Context alone is valid too
        self.document_refs()
        return self


class Documentation(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("description",)

    description: str
    document: DocumentRef | None = None
    documents: list[DocumentRef] = Field(default_factory=list)

    translations: Translations = Field(default_factory=dict)

    def document_refs(self) -> list[DocumentRef]:
        return single_or_list(self.document, self.documents, where="documentation")

    @model_validator(mode="after")
    def _one_form(self) -> Documentation:
        self.document_refs()
        return self


class AnalysisDataset(DefineBaseModel):
    dataset: Ref
    where: Ref | list[RangeCheck] | None = None
    # ARM §5.3.7.2: 0..* per dataset; "at least one per result" is a lint rule
    variables: list[Ref] = Field(default_factory=list)


class AnalysisResult(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("description",)

    name: str
    description: str
    parameter: Ref | None = None
    reason: str
    purpose: str
    datasets: list[AnalysisDataset]
    join_comment: Ref | None = None
    documentation: Documentation | None = None
    programming_code: ProgrammingCode | None = None
    translations: Translations = Field(default_factory=dict)
    oid: str | None = None

    @model_validator(mode="after")
    def _join_comment_required_for_multi_dataset(self) -> AnalysisResult:
        names = {
            d.dataset.oid if isinstance(d.dataset, RefByOid) else slugify(d.dataset)
            for d in self.datasets
        }
        if len(names) > 1 and not self.join_comment:
            raise ValueError(
                "join_comment is required when a result spans more than one dataset"
            )
        return self


class ResultDisplay(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("title",)

    name: str
    title: str
    # Optional: arm-ns.xsd has def:DocumentRef minOccurs="0" on ResultDisplay. (The ARM
    # prose spec isn't vendored, so whether a submission must have one is unchecked.)
    document: DocumentRef | None = None
    documents: list[DocumentRef] = Field(default_factory=list)
    results: list[AnalysisResult]
    translations: Translations = Field(default_factory=dict)
    oid: str | None = None

    def document_refs(self) -> list[DocumentRef]:
        return single_or_list(self.document, self.documents, where="result display")

    @model_validator(mode="after")
    def _one_form(self) -> ResultDisplay:
        self.document_refs()
        return self
