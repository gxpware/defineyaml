from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .common import DefineBaseModel, Ref


class PageRange(DefineBaseModel):
    first: int
    last: int


# def:PDFPageRef/@PageRefs is schema-typed as free text ("List of PDF pages separated by
# a space"), not necessarily numeric: def:PDFPageRef/@Type distinguishes a PhysicalRef
# (an actual page number - list[int] here) from a NamedDestination (a PDF bookmark name,
# e.g. "section2.1" - list[str]). @FirstPage/@LastPage, by contrast, are schema-typed as
# odm:integer with no such alternative, so PageRange stays numeric-only either way. Which
# of list[int]/list[str] applies isn't stored: YAML itself already tells them apart -
# `pages: [4, 5]` parses as ints, `pages: [section2.1]` can only parse as strings - so
# xml_emit infers Type the same way on the way back out (CLAUDE.md's usual preference for
# deriving over storing, applied here to a case that isn't even ambiguous to infer).
Pages = list[int] | list[str] | PageRange
# def:PDFPageRef/@Type. Written in YAML only when it isn't the one inferred above.
PageType = Literal["PhysicalRef", "NamedDestination"]


def inferred_page_type(pages: Pages) -> PageType:
    if isinstance(pages, PageRange) or all(isinstance(p, int) for p in pages):
        return "PhysicalRef"
    return "NamedDestination"


class PageRef(DefineBaseModel):
    """One def:PDFPageRef - an entry of `page_refs:`, for a document reference that cites
    more than one page set (e.g. a PhysicalRef and a NamedDestination, or two ranges)."""

    pages: Pages
    title: str | None = None  # -> def:PDFPageRef/@Title
    type: PageType | None = None  # -> @Type; inferred from pages: if absent


class DocumentRef(DefineBaseModel):
    ref: Ref
    pages: Pages | None = None
    title: str | None = (
        None  # -> def:PDFPageRef/@Title; a human label, meaningful mainly for a NamedDestination
    )
    type: PageType | None = None  # -> def:PDFPageRef/@Type; inferred if absent
    # -> def:PDFPageRef* (maxOccurs="unbounded"). `pages:`/`title:` is the one-PDFPageRef
    # shorthand; `page_refs:` is for two or more. Never both.
    page_refs: list[PageRef] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_page_form(self) -> DocumentRef:
        single = (self.pages, self.title, self.type)
        if self.page_refs and any(v is not None for v in single):
            raise ValueError(
                "use either pages:/title: (one page reference) or page_refs: (several), not both"
            )
        return self

    def all_page_refs(self) -> list[PageRef]:
        """Every def:PDFPageRef of this reference, whichever form it was written in."""
        if self.page_refs:
            return self.page_refs
        if self.pages is not None:
            return [PageRef(pages=self.pages, title=self.title, type=self.type)]
        return []


def single_or_list(
    single: DocumentRef | None, many: list[DocumentRef], *, where: str
) -> list[DocumentRef]:
    """Combine a `document:` shorthand and a `documents:` list (never both) into one list."""
    if single is not None and many:
        raise ValueError(
            f"{where}: use either document: (one reference) or documents: (several), not both"
        )
    return [single] if single is not None else list(many)


class Document(DefineBaseModel):
    name: str
    href: str
    title: str
    oid: str | None = None
