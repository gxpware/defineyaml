from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import Field, model_validator

from .common import Alias, DefineBaseModel, Ref, TranslatableModel, Translations

CodeListDataType = Literal["text", "integer", "float"]

# Codelist-level `extended:` is the old spelling of `is_non_standard:` (renamed
# 2026-11-29: it read like term-level `extended:`, which is def:ExtendedValue). It is
# still accepted on load; `define fmt` and editor saves rewrite it (rename_legacy_keys).
CODELIST_LEGACY_KEYS = {"extended": "is_non_standard"}


def _accept_legacy_keys(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    for old, new in CODELIST_LEGACY_KEYS.items():
        if old in data:
            if new in data:
                raise ValueError(
                    f"{old}: is the old spelling of {new}: - remove one of them"
                )
            data = {(new if k == old else k): v for k, v in data.items()}
    return data


def rename_legacy_keys(node: Any, keys: dict[str, str] = CODELIST_LEGACY_KEYS) -> bool:
    """Rename old keys (`{old: new}`) in place, keeping position and comments
    (a ruamel CommentedMap or a plain dict). True if anything changed."""
    if not isinstance(node, dict):
        return False
    changed = False
    for old, new in keys.items():
        if old not in node or new in node:
            continue
        pos = list(node).index(old)
        ca = getattr(node, "ca", None)
        comment = ca.items.pop(old, None) if ca is not None else None
        value = node.pop(old)
        if hasattr(node, "insert"):
            node.insert(pos, new, value)
        else:
            items = list(node.items())
            items.insert(pos, (new, value))
            node.clear()
            node.update(items)
        if comment is not None:
            # keep an end-of-line comment's gap: the key just got longer
            for tok in comment:
                if hasattr(tok, "column") and tok.column > 0:
                    tok.column += len(new) - len(old)
            ca.items[new] = comment
        changed = True
    return changed


def _check_no_nci_alias(aliases: list[Alias], *, where: str) -> None:
    # nci_code: is the only Alias this tool gives special meaning to and is the sole
    # supported way to write Context="nci:ExtCodeID" - allowing it in aliases: too would
    # be a second, redundant spelling of the same thing, with no rule for which wins if
    # they ever disagreed.
    for a in aliases:
        if a.context == "nci:ExtCodeID":
            raise ValueError(
                f'{where}: use nci_code: for a Context="nci:ExtCodeID" Alias, not aliases:'
            )


class Term(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("decode", "description")

    code: str
    decode: str | None = None
    # -> CodeListItem|EnumeratedItem/@Rank (xs:float in ODM; kept as int when the value is
    # integral, which every real CDISC rank is). "Numeric significance of the item relative
    # to the others" - it does NOT imply display order (that's OrderNumber, derived from
    # terms: position). Optional, but all-or-none across a codelist (lint: no rank twice) -
    # enforced by EnumeratedCodeList._check_decode_uniform.
    rank: int | float | None = None
    nci_code: str | None = None
    # -> CodeListItem|EnumeratedItem/@def:ExtendedValue; this specific term was added by the
    # sponsor to an otherwise-standard, extensible codelist - distinct from the codelist-wide
    # is_non_standard: below, which flags the whole codelist as non-standard. A codelist can carry
    # this on individual terms while itself staying unflagged (confirmed real: the bundled
    # SDTM LBRESU unit codelist has two sponsor-added units, each ExtendedValue="Yes", while
    # the codelist itself has no def:IsNonStandard).
    extended: bool = False
    # -> CodeListItem|EnumeratedItem/Alias*, any Context other than "nci:ExtCodeID" (that one
    # is nci_code: above). Confirmed real on the bundled SDTM submission: e.g. CL.XSTEST's
    # EnumeratedItems each carry a single Context="Sponsor" alias (an internal test-code
    # cross-reference).
    aliases: list[Alias] = Field(default_factory=list)
    # -> CodeListItem|EnumeratedItem/Description (Define-XML 2.1 extension): a longer
    # explanation of the term than its Decode, e.g. what a sponsor-extended value means.
    description: str | None = None
    translations: Translations = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_aliases(self) -> Term:
        _check_no_nci_alias(self.aliases, where="terms[].aliases")
        return self


class ExternalCodeList(DefineBaseModel):
    dictionary: str
    version: str
    href: str | None = None  # -> @href: URL of an external instance of the dictionary
    ref: str | None = None  # -> @ref: reference to a local instance of the dictionary


class EnumeratedCodeList(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("description",)

    name: str
    label: str | None = None  # editor-only display label, never emitted
    type: CodeListDataType = "text"
    description: str | None = None  # -> CodeList/Description (§5.3.13, optional)
    nci_code: str | None = None
    # -> def:IsNonStandard: a sponsor-defined codelist. (Not term-level `extended`.)
    is_non_standard: bool = False
    # DefineYAML extension, never emitted as such: the name of another enumerated
    # codelist whose *decodes* are this codelist's coded values (LBTEST linked_to
    # LBTESTCD). A linked codelist stores no terms: of its own - linker.load_tree derives
    # them (derive_linked_terms), so a paired TESTCD/TEST is edited in one place.
    linked_to: str | None = None
    # Required unless linked_to: is set (_check_terms_or_link); a linked codelist's list
    # is filled in by the linker, never read from its file.
    terms: list[Term] = Field(default_factory=list)
    standard: Ref | None = (
        None  # -> def:StandardOID; which CT version the terms are drawn from
    )
    sas_format_name: str | None = None  # -> CodeList/@SASFormatName, e.g. "$AGEGR1."
    comment: Ref | None = None  # -> def:CommentOID
    # -> CodeList/Alias*, any Context other than "nci:ExtCodeID" (that one is nci_code:
    # above). Confirmed real on the bundled SDTM submission, e.g. CL.XSRESU carries a
    # codelist-level Context="Sponsor" alias alongside its per-term NCI aliases.
    aliases: list[Alias] = Field(default_factory=list)
    translations: Translations = Field(default_factory=dict)
    oid: str | None = None

    legacy_keys: ClassVar[dict[str, str]] = CODELIST_LEGACY_KEYS

    @model_validator(mode="before")
    @classmethod
    def _check_terms_or_link(cls, data):
        if not isinstance(data, dict):
            return data
        data = _accept_legacy_keys(data)
        linked = data.get("linked_to")
        if linked is not None and data.get("terms"):
            raise ValueError(
                "terms: a codelist with linked_to: derives its terms from that codelist's "
                "decodes - remove terms: (or remove linked_to: to unlink)"
            )
        if linked is None and "terms" not in data:
            raise ValueError("terms: required (or linked_to: another codelist)")
        return data

    @model_validator(mode="after")
    def _check_decode_uniform(self) -> EnumeratedCodeList:
        # ODM's CodeList content model is a choice: CodeListItem* (has Decode) XOR
        # EnumeratedItem* (no Decode) XOR ExternalCodeList - never a mix of the first two
        # within one CodeList. A term with no decode: emits as EnumeratedItem (a coded value
        # with no human-readable label - CDISC uses this for lists like age groups or arm
        # names where the code is already self-explanatory); every term must agree.
        has_decode = [t.decode is not None for t in self.terms]
        if len(set(has_decode)) > 1:
            raise ValueError(
                "terms: cannot mix entries with decode: and without it - a CodeList emits "
                "as either CodeListItem (Decode required) or EnumeratedItem (no Decode), "
                "never both"
            )
        # @Rank - Define-XML business rule: "if provided for any CodeListItem it must be
        # present for all".
        ranks = [t.rank for t in self.terms]
        set_ranks = [r for r in ranks if r is not None]
        if set_ranks and len(set_ranks) != len(ranks):
            raise ValueError(
                "terms: rank: must be set on every term or none - Define-XML requires "
                "@Rank on all CodeListItems of a codelist once it's on any"
            )
        # CodedValue is case-sensitive per ODM - "PA" and "Pa" are distinct terms - so
        # compare exactly (whitespace-trimmed only).
        seen: set[str] = set()
        for term in self.terms:
            key = (term.code or "").strip()
            if key and key in seen:
                raise ValueError(
                    f"terms: duplicate code {term.code!r} - two CodeListItems with the "
                    "same CodedValue is invalid Define-XML"
                )
            seen.add(key)
        _check_no_nci_alias(self.aliases, where="aliases")
        return self


def derive_linked_terms(source: EnumeratedCodeList) -> list[Term]:
    """A linked codelist's terms: one EnumeratedItem per source term, in source order, its
    coded value the source term's decode. NCI code, rank and the extended flag carry over
    (a paired CDISC TESTCD/TEST term shares one C-code); description and aliases don't -
    they describe the source's code, not the decode."""
    return [
        Term(code=t.decode, nci_code=t.nci_code, rank=t.rank, extended=t.extended)
        for t in source.terms
        if t.decode is not None
    ]


class ExternalCodeListDef(TranslatableModel):
    translatable: ClassVar[tuple[str, ...]] = ("description",)

    """A CodeList whose content is an ExternalCodeList. Every CodeList-level attribute,
    Description and Alias applies here too (§5.3.13) - only the terms are replaced."""

    name: str
    label: str | None = None  # editor-only, never emitted
    type: CodeListDataType = "text"
    description: str | None = None  # -> CodeList/Description
    external: ExternalCodeList
    nci_code: str | None = None
    is_non_standard: bool = False  # -> def:IsNonStandard
    standard: Ref | None = None  # -> def:StandardOID
    sas_format_name: str | None = None  # -> CodeList/@SASFormatName
    comment: Ref | None = None  # -> def:CommentOID
    aliases: list[Alias] = Field(default_factory=list)  # -> CodeList/Alias*
    translations: Translations = Field(default_factory=dict)
    oid: str | None = None

    legacy_keys: ClassVar[dict[str, str]] = CODELIST_LEGACY_KEYS

    @model_validator(mode="before")
    @classmethod
    def _legacy(cls, data):
        return _accept_legacy_keys(data)

    @model_validator(mode="after")
    def _check_aliases(self) -> ExternalCodeListDef:
        _check_no_nci_alias(self.aliases, where="aliases")
        return self


CodeList = EnumeratedCodeList | ExternalCodeListDef


def parse_codelist(data: dict) -> CodeList:
    """Discriminated on the presence of `external:` - the two shapes can't mix (§7.2)."""
    if "external" in data:
        return ExternalCodeListDef.model_validate(data)
    return EnumeratedCodeList.model_validate(data)
