from __future__ import annotations

from pydantic import Field, model_validator

from .common import DefineBaseModel, Ref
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
    def _exactly_one_source(self) -> ProgrammingCode:
        has_docs = bool(self.document_refs())
        if bool(self.code) == has_docs:
            raise ValueError(
                "programming_code needs exactly one of code: or document:/documents:"
            )
        return self


class Documentation(DefineBaseModel):
    description: str
    document: DocumentRef | None = None
    documents: list[DocumentRef] = Field(default_factory=list)

    def document_refs(self) -> list[DocumentRef]:
        return single_or_list(self.document, self.documents, where="documentation")

    @model_validator(mode="after")
    def _one_form(self) -> Documentation:
        self.document_refs()
        return self


class AnalysisDataset(DefineBaseModel):
    dataset: Ref
    where: Ref | list[RangeCheck] | None = None
    variables: list[Ref]


class AnalysisResult(DefineBaseModel):
    name: str
    description: str
    parameter: Ref | None = None
    reason: str
    purpose: str
    datasets: list[AnalysisDataset]
    join_comment: Ref | None = None
    documentation: Documentation | None = None
    programming_code: ProgrammingCode | None = None
    oid: str | None = None

    @model_validator(mode="after")
    def _join_comment_required_for_multi_dataset(self) -> AnalysisResult:
        if len(self.datasets) > 1 and not self.join_comment:
            raise ValueError(
                "join_comment is required when a result spans more than one dataset"
            )
        return self


class ResultDisplay(DefineBaseModel):
    name: str
    title: str
    # Optional: arm-ns.xsd has def:DocumentRef minOccurs="0" on ResultDisplay. (The ARM
    # prose spec isn't vendored, so whether a submission must have one is unchecked.)
    document: DocumentRef | None = None
    documents: list[DocumentRef] = Field(default_factory=list)
    results: list[AnalysisResult]
    oid: str | None = None

    def document_refs(self) -> list[DocumentRef]:
        return single_or_list(self.document, self.documents, where="result display")

    @model_validator(mode="after")
    def _one_form(self) -> ResultDisplay:
        self.document_refs()
        return self
