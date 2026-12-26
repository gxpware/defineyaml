"""define.xml -> file tree (CLAUDE.md build order step 1).

Walks the subset of ODM 1.3.2 / Define-XML 2.1 / ARM 1.0 this tool models
and writes the corresponding `define/` file tree. Anything in the source
XML this tool does not model - an attribute or child element outside the
known set for that object kind - is reported to the console as
"not implemented" and dropped, rather than silently lost. A `TranslatedText` that
would be lost is different: CLAUDE.md §7.4 requires that to hard-fail (real data
loss, not a modelling gap), unless `force_lang_en` is set.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

from . import oid as oidmod
from . import standard_ref
from .ct import is_sas_name
from .fmt import format_data, parser_for
from .io import yaml_io
from .models import PageRange, inferred_page_type
from .xml_emit import (  # noqa: F401  (namespace helpers)
    ARM_NS,
    DEF_NS,
    ODM_NS,
    XLINK_NS,
    XML_LANG,
    XSI_NS,
    _a,
    _d,
    _o,
    _x,
)


class ImportError_(Exception):
    """Hard-fail condition on import, e.g. a TranslatedText that would be lost (CLAUDE.md §7.4)."""


def _report(kind: str, xpath: str, name: str) -> None:
    print(f"not implemented: {kind} {name!r} at {xpath}")


def _check_unknown(
    el: etree._Element, known_attrs: set[str], known_children: set[str], xpath: str
) -> None:
    for name in el.attrib:
        if name not in known_attrs:
            _report("attribute", xpath, name)
    for child in el:
        if not isinstance(child.tag, str):
            continue
        if child.tag not in known_children:
            _report("element", xpath, etree.QName(child.tag).localname)


@dataclass
class TranslatedTextViolation:
    xpath: str
    detail: str


@dataclass
class ImportContext:
    force_lang_en: bool
    language: str = "en"  # the tree's, see _tree_language
    violations: list[TranslatedTextViolation] = field(default_factory=list)

    def text_of(
        self,
        parent: etree._Element,
        tag: str,
        *,
        xpath: str,
        entry: dict | None = None,
        key: str = "description",
    ) -> str | None:
        """The text in the tree's language of parent's `tag` child; the other languages
        go to entry["translations"][key] (dropped if no entry is given)."""
        container = parent.find(tag)
        if container is None:
            return None
        texts = container.findall(_o("TranslatedText"))
        if not texts:
            return None
        by_lang: dict[str, etree._Element] = {}
        for t in texts:
            lang = _lang(t)
            if lang.lower() not in by_lang:
                by_lang[lang.lower()] = t
            elif self.force_lang_en:
                _report(
                    "TranslatedText",
                    xpath,
                    f"multiple {lang} TranslatedText (using the first, --force-lang-en)",
                )
            else:
                self.violations.append(
                    TranslatedTextViolation(
                        xpath, f"more than one {lang} TranslatedText per parent"
                    )
                )
        main = by_lang.pop(self.language.lower(), None)
        if main is None and self.language == "en":
            # "en-GB" etc. is English too
            stand_in = next((k for k in by_lang if _is_english(k)), None)
            if stand_in is not None:
                main = by_lang.pop(stand_in)
                _report(
                    "TranslatedText",
                    xpath,
                    f"xml:lang={_lang(main)!r} (imported as English; build writes 'en')",
                )
        if main is None:
            langs = ", ".join(f"xml:lang={_lang(t)!r}" for t in by_lang.values())
            if not self.force_lang_en:
                self.violations.append(
                    TranslatedTextViolation(xpath, f"{langs} without {self.language!r}")
                )
                return None
            _report(
                "TranslatedText",
                xpath,
                f"{langs} without {self.language!r} (first one imported as it, the "
                "rest discarded, --force-lang-en)",
            )
            return texts[0].text
        others = {_lang(t): t.text or "" for t in by_lang.values()}
        if others and entry is not None:
            if main.text:
                entry.setdefault("translations", {})[key] = others
            else:
                _report(
                    "TranslatedText",
                    xpath,
                    f"{', '.join(others)} dropped: the {self.language!r} text is empty",
                )
        return main.text


def _lang(text: etree._Element) -> str:
    return text.get(XML_LANG) or "en"


def _is_english(lang: str) -> bool:
    return lang.lower().split("-")[0] == "en"


def _tree_language(root: etree._Element) -> str:
    """`en` if every text has it (or is untagged); else a tag every text has, English
    ones first; else `en` again, and the texts without it are dealt with one by one."""
    parents: dict[etree._Element, dict[str, str]] = {}
    for text in root.iter(_o("TranslatedText")):
        lang = _lang(text)
        parents.setdefault(text.getparent(), {}).setdefault(lang.lower(), lang)
    tags = list(parents.values())
    if all("en" in t for t in tags):
        return "en"
    common = [k for k in tags[0] if all(k in t for t in tags)]
    if not common:
        return "en"
    return tags[0][min(common, key=lambda k: not _is_english(k))]


class _Keys:
    """Unique, safe keys (file names, or document and result names) for one kind.
    Two objects wanting one key get `-2`, `-3`, ... (their oid: keeps them apart).
    Unique ignoring case (macOS, Windows), and also by `identity`, what a reference
    to the key would resolve by.
    """

    def __init__(self, identity: Callable[[str], str] | None = None) -> None:
        self._identity = identity
        self._used: set[str] = set()

    def claim(self, text: str) -> str:
        base = key = oidmod.file_key(text)
        n = 1
        while True:
            forms = {key}
            if self._identity is not None:
                forms.add(f"\0{self._identity(key)}")
            if not forms & self._used:
                break
            n += 1
            key = f"{base}-{n}"
        self._used |= forms
        return key


def _in_order(elements: list[etree._Element]) -> list[etree._Element]:
    """By OrderNumber; document order if any lacks it (Rank is not a display order)."""
    if all(e.get("OrderNumber") for e in elements):
        return sorted(elements, key=lambda e: float(e.get("OrderNumber")))
    return elements


def _slug_tail(oid_value: str) -> str:
    """A filesystem-friendly name derived from an OID with no natural human name."""
    tail = oid_value.split(".", 1)[1] if "." in oid_value else oid_value
    return tail.lower().replace(".", "-")


@dataclass
class ReverseIndex:
    """OID -> (kind, human-readable reference string) for objects with a recoverable name."""

    by_oid: dict[str, tuple[str, str]] = field(default_factory=dict)

    def add(self, oid_value: str, kind: str, ref: str) -> None:
        self.by_oid[oid_value] = (kind, ref)

    def ref_or_oid(self, oid_value: str | None) -> str | dict[str, str] | None:
        if oid_value is None:
            return None
        found = self.by_oid.get(oid_value)
        if found is None:
            return {"oid": oid_value}
        return found[1]


def import_define_xml(
    xml_path: Path, destination: Path, *, force_lang_en: bool = False
) -> None:
    doc = etree.parse(str(xml_path))
    root = doc.getroot()
    if root.tag != _o("ODM"):
        raise ImportError_(
            f"not a define.xml: root element is {root.tag!r}, expected ODM"
        )

    ctx = ImportContext(force_lang_en=force_lang_en, language=_tree_language(root))
    index = ReverseIndex()

    study_el = root.find(_o("Study"))
    if study_el is None:
        raise ImportError_("no <Study> element found")
    gv_el = study_el.find(_o("GlobalVariables"))
    mdv_el = study_el.find(_o("MetaDataVersion"))
    if mdv_el is None:
        raise ImportError_("no <MetaDataVersion> element found")

    _check_unknown(
        root,
        {
            "FileOID",
            "ODMVersion",
            "FileType",
            "CreationDateTime",
            "AsOfDateTime",
            "Originator",
            "SourceSystem",
            "SourceSystemVersion",
            _d("Context"),
            f"{{{XSI_NS}}}schemaLocation",
        },
        {_o("Study")},
        "/ODM",
    )

    # The PI is a preceding sibling of <ODM>, but not necessarily the nearest one: the
    # CDISC SDTM example has a comment block in between.
    stylesheet_href = next(
        (
            node.get("href")
            for node in root.itersiblings(preceding=True)
            if getattr(node, "target", None) == "xml-stylesheet"
        ),
        None,
    )
    study_data = {
        "odm": {
            "file_oid": root.get("FileOID"),
            **(
                {"creation_datetime": root.get("CreationDateTime")}
                if root.get("CreationDateTime")
                else {}
            ),
            **(
                {"as_of_datetime": root.get("AsOfDateTime")}
                if root.get("AsOfDateTime")
                else {}
            ),
            **(
                {"originator": root.get("Originator")} if root.get("Originator") else {}
            ),
            **(
                {"source_system": root.get("SourceSystem")}
                if root.get("SourceSystem")
                else {}
            ),
            **(
                {"source_system_version": root.get("SourceSystemVersion")}
                if root.get("SourceSystemVersion")
                else {}
            ),
            **({"stylesheet": stylesheet_href} if stylesheet_href else {}),
            # def:Context is required; "Submission" is the model default, so only
            # the other value ("Other") is written.
            **(
                {"context": root.get(_d("Context"))}
                if root.get(_d("Context")) not in (None, "Submission")
                else {}
            ),
            **(
                {"schema_location": root.get(f"{{{XSI_NS}}}schemaLocation")}
                if root.get(f"{{{XSI_NS}}}schemaLocation")
                else {}
            ),
            **({"language": ctx.language} if ctx.language != "en" else {}),
        },
        "study": {"oid": study_el.get("OID"), "protocol_name": ""},
        "metadata_version": {
            "oid": mdv_el.get("OID"),
            "name": mdv_el.get("Name"),
            "define_version": mdv_el.get(_d("DefineVersion"), "2.1.0"),
        },
    }
    if mdv_el.get("Description"):
        study_data["metadata_version"]["description"] = mdv_el.get("Description")
    _check_unknown(
        mdv_el,
        {"OID", "Name", "Description", _d("DefineVersion"), _d("CommentOID")},
        {
            _d("Standards"),
            _d("AnnotatedCRF"),
            _d("SupplementalDoc"),
            _d("ValueListDef"),
            _d("WhereClauseDef"),
            _o("ItemGroupDef"),
            _o("ItemDef"),
            _o("CodeList"),
            _o("MethodDef"),
            _d("CommentDef"),
            _d("leaf"),
            _a("AnalysisResultDisplays"),
        },
        "/ODM/Study/MetaDataVersion",
    )

    if gv_el is not None:
        study_data["study"]["name"] = gv_el.findtext(_o("StudyName")) or ""
        desc = gv_el.findtext(_o("StudyDescription"))
        if desc:
            study_data["study"]["description"] = desc
        study_data["study"]["protocol_name"] = gv_el.findtext(_o("ProtocolName")) or ""
        _check_unknown(
            gv_el,
            set(),
            {_o("StudyName"), _o("StudyDescription"), _o("ProtocolName")},
            "/ODM/Study/GlobalVariables",
        )
    _check_unknown(
        study_el, {"OID"}, {_o("GlobalVariables"), _o("MetaDataVersion")}, "/ODM/Study"
    )

    # Item OIDs -> "DATASET.VARIABLE" registered up front, since WhereClauseDef and
    # AnalysisResult (processed before the ItemGroupDef loop below, to mirror document
    # order) reference variables by OID and need the dotted form already resolvable.
    item_defs_by_oid = {el.get("OID"): el for el in mdv_el.findall(_o("ItemDef"))}
    for ig_el in mdv_el.findall(_o("ItemGroupDef")):
        ds_name = ig_el.get("Name")
        for ir_el in ig_el.findall(_o("ItemRef")):
            item_oid_value = ir_el.get("ItemOID")
            item_el = item_defs_by_oid.get(item_oid_value)
            if item_el is not None and item_oid_value not in index.by_oid:
                index.add(item_oid_value, "item", f"{ds_name}.{item_el.get('Name')}")

    # def:leaf* (top-level = documents; dataset leafs are nested in their ItemGroupDef, handled
    # below). Processed ahead of def:CommentDef (which can reference one via def:DocumentRef) and
    # def:Standards (def:CommentOID) so those references resolve to a clean name rather than
    # falling back to {oid: ...} for lack of an index entry - this only reads the raw element
    # tree, so it doesn't need any other loop to have run first.
    dataset_leaf_ids = {
        ig_el.find(_d("leaf")).get("ID")
        for ig_el in mdv_el.findall(_o("ItemGroupDef"))
        if ig_el.find(_d("leaf")) is not None
    }
    documents_data: list[dict] = []
    document_names = _Keys(_slugify)
    for leaf_el in mdv_el.findall(_d("leaf")):
        leaf_id = leaf_el.get("ID")
        if leaf_id in dataset_leaf_ids:
            continue
        xpath = f"/.../leaf[@ID={leaf_id!r}]"
        title = leaf_el.findtext(_d("title")) or ""
        href = leaf_el.get(_x("href"))
        name = document_names.claim(_slug_tail(leaf_id))
        documents_data.append(
            {"name": name, "href": href, "title": title, "oid": leaf_id}
        )
        index.add(leaf_id, "document", name)
        _check_unknown(leaf_el, {"ID", _x("href")}, {_d("title")}, xpath)

    # def:CommentDef* - no Name in Define-XML; always filed and overridden by OID. Processed
    # ahead of def:Standards (which can reference one via def:CommentOID) so that reference
    # resolves to a clean name rather than falling back to {oid: ...} for lack of an index entry.
    comments_data: dict[str, dict] = {}
    comment_keys = _Keys(_path_to_slug)
    for com_el in mdv_el.findall(_d("CommentDef")):
        oid_value = com_el.get("OID")
        xpath = f"/.../CommentDef[@OID={oid_value!r}]"
        key = comment_keys.claim(_slug_tail(oid_value))
        entry: dict = {"description": "", "oid": oid_value}
        entry["description"] = (
            ctx.text_of(com_el, _o("Description"), xpath=xpath, entry=entry) or ""
        )
        doc_ref_els = com_el.findall(_d("DocumentRef"))
        if doc_ref_els:
            entry["documents"] = [
                _import_document_ref(doc_ref_el, index) for doc_ref_el in doc_ref_els
            ]
        comments_data[key] = entry
        index.add(oid_value, "comment", key)
        _check_unknown(com_el, {"OID"}, {_o("Description"), _d("DocumentRef")}, xpath)
    if mdv_el.get(_d("CommentOID")):
        study_data["metadata_version"]["comment"] = index.ref_or_oid(
            mdv_el.get(_d("CommentOID"))
        )

    # def:Standards
    standards_data: list[dict] = []
    standards_el = mdv_el.find(_d("Standards"))
    if standards_el is not None:
        std_els = standards_el.findall(_d("Standard"))
        for std_el in std_els:
            entry: dict = {
                "name": std_el.get("Name"),
                "type": std_el.get("Type"),
                "version": std_el.get("Version"),
                "status": std_el.get("Status", "Final"),
            }
            if std_el.get("PublishingSet"):
                entry["publishing_set"] = std_el.get("PublishingSet")
            comment_oid_value = std_el.get(_d("CommentOID"))
            if comment_oid_value:
                entry["comment"] = index.ref_or_oid(comment_oid_value)
            derived = f"STD.{_slugify(entry['name'])}"
            actual = std_el.get("OID")
            if actual != derived:
                entry["oid"] = actual
            _check_unknown(
                std_el,
                {
                    "OID",
                    "Name",
                    "Type",
                    "PublishingSet",
                    "Version",
                    "Status",
                    _d("CommentOID"),
                },
                set(),
                f"/.../Standards/Standard[@OID={actual!r}]",
            )
            standards_data.append(entry)
        # Two may share a Name (one CT version per model): a reference then adds the
        # publishing set and/or version, or falls back to {oid: ...}.
        for std_el, entry in zip(std_els, standards_data, strict=True):
            ref = standard_ref.shortest(standards_data, entry)
            if ref is not None:
                index.add(std_el.get("OID"), "standard", ref)
        _check_unknown(standards_el, set(), {_d("Standard")}, "/.../Standards")

    def _document_refs(container_el: etree._Element, xpath: str) -> list:
        refs = []
        for i, doc_ref_el in enumerate(container_el.findall(_d("DocumentRef"))):
            doc_ref = _import_document_ref(doc_ref_el, index)
            if doc_ref_el.find(_d("PDFPageRef")) is not None:
                _report(
                    "element",
                    f"{xpath}/DocumentRef[{i}]",
                    "PDFPageRef (not modelled in a document reference list)",
                )
            refs.append(doc_ref["ref"])
        return refs

    # def:AnnotatedCRF / def:SupplementalDoc - each just a list of def:DocumentRef.
    annotated_crf_data: list = []
    acrf_el = mdv_el.find(_d("AnnotatedCRF"))
    if acrf_el is not None:
        annotated_crf_data = _document_refs(acrf_el, "/.../AnnotatedCRF")
        _check_unknown(acrf_el, set(), {_d("DocumentRef")}, "/.../AnnotatedCRF")
    supplemental_docs_data: list = []
    supp_el = mdv_el.find(_d("SupplementalDoc"))
    if supp_el is not None:
        supplemental_docs_data = _document_refs(supp_el, "/.../SupplementalDoc")
        _check_unknown(supp_el, set(), {_d("DocumentRef")}, "/.../SupplementalDoc")

    # def:WhereClauseDef* - no Name either; same treatment.
    whereclauses_data: dict[str, dict] = {}
    whereclause_keys = _Keys(_path_to_slug)
    for wc_el in mdv_el.findall(_d("WhereClauseDef")):
        oid_value = wc_el.get("OID")
        xpath = f"/.../WhereClauseDef[@OID={oid_value!r}]"
        conditions = []
        for rc_el in wc_el.findall(_o("RangeCheck")):
            item_oid_value = rc_el.get(_d("ItemOID"))
            conditions.append(
                {
                    "variable": index.ref_or_oid(item_oid_value),
                    "comparator": rc_el.get("Comparator"),
                    "values": [cv.text or "" for cv in rc_el.findall(_o("CheckValue"))],
                }
            )
            if rc_el.get("SoftHard") == "Hard":
                # No meaning in Define-XML (§5.3.10.1) and not modelled; build writes Soft.
                _report(
                    "attribute",
                    xpath + "/RangeCheck",
                    "SoftHard='Hard' (rebuilt as Soft)",
                )
            _check_unknown(
                rc_el,
                {"Comparator", "SoftHard", _d("ItemOID")},
                {_o("CheckValue")},
                xpath + "/RangeCheck",
            )
        key = whereclause_keys.claim(_slug_tail(oid_value))
        entry = {"conditions": conditions, "oid": oid_value}
        comment_oid_value = wc_el.get(_d("CommentOID"))
        if comment_oid_value:
            entry["comment"] = index.ref_or_oid(comment_oid_value)
        whereclauses_data[key] = entry
        index.add(oid_value, "whereclause", key)
        _check_unknown(wc_el, {"OID", _d("CommentOID")}, {_o("RangeCheck")}, xpath)

    # CodeList*
    codelists_data: dict[str, dict] = {}
    codelist_keys = _Keys()
    cl_names = [el.get("Name") for el in mdv_el.findall(_o("CodeList"))]
    cl_slugs = [_slugify(n) for n in cl_names]
    _report_repeated_names("CodeList", cl_names)
    for cl_el in mdv_el.findall(_o("CodeList")):
        oid_value = cl_el.get("OID")
        name = cl_el.get("Name")
        xpath = f"/.../CodeList[@OID={oid_value!r}]"
        entry: dict = {"name": name, "type": cl_el.get("DataType")}
        cl_desc = ctx.text_of(cl_el, _o("Description"), xpath=xpath, entry=entry)
        if cl_desc:
            entry["description"] = cl_desc
        ext_el = cl_el.find(_o("ExternalCodeList"))
        if ext_el is not None:
            external: dict = {
                "dictionary": ext_el.get("Dictionary"),
                "version": ext_el.get("Version"),
            }
            for attr in ("href", "ref"):
                if ext_el.get(attr):
                    external[attr] = ext_el.get(attr)
            entry["external"] = external
            _check_unknown(
                ext_el,
                {"Dictionary", "Version", "href", "ref"},
                set(),
                xpath + "/ExternalCodeList",
            )
        else:
            # CodeListItem (has Decode) and EnumeratedItem (no Decode - a coded value with no
            # human-readable label, e.g. age-group or treatment-arm codelists) are mutually
            # exclusive per CodeList in the schema, but a source file uses only one kind, so
            # collecting both element types and sorting together is safe.
            item_els = cl_el.findall(_o("CodeListItem")) + cl_el.findall(
                _o("EnumeratedItem")
            )
            terms = []
            for item_el in _in_order(item_els):
                is_enumerated = item_el.tag == _o("EnumeratedItem")
                term: dict = {"code": item_el.get("CodedValue")}
                if not is_enumerated:
                    decode_text = ctx.text_of(
                        item_el,
                        _o("Decode"),
                        xpath=xpath,
                        entry=term,
                        key="decode",
                    )
                    term["decode"] = decode_text or ""
                nci_code, sponsor_aliases = _import_aliases(item_el)
                if nci_code:
                    term["nci_code"] = nci_code
                if sponsor_aliases:
                    term["aliases"] = sponsor_aliases
                if len(item_el.findall(_o("Description"))) > 1:
                    _report(
                        "element",
                        f"{xpath}/{item_el.get('CodedValue')!r}",
                        "Description (only the first of a term's is modelled)",
                    )
                term_desc = ctx.text_of(
                    item_el, _o("Description"), xpath=xpath, entry=term
                )
                if term_desc:
                    term["description"] = term_desc
                if item_el.get(_d("ExtendedValue")) == "Yes":
                    term["extended"] = True
                rank_raw = item_el.get("Rank")
                if rank_raw not in (None, ""):
                    try:
                        rank_val = float(rank_raw)
                        term["rank"] = (
                            int(rank_val) if rank_val.is_integer() else rank_val
                        )
                    except ValueError:
                        pass
                terms.append(term)
                known_attrs = {"CodedValue", "OrderNumber", "Rank", _d("ExtendedValue")}
                known_children = (
                    {_o("Alias"), _o("Description")}
                    if is_enumerated
                    else {_o("Decode"), _o("Alias"), _o("Description")}
                )
                item_xpath = (
                    xpath
                    + f"/{'EnumeratedItem' if is_enumerated else 'CodeListItem'}[@CodedValue={item_el.get('CodedValue')!r}]"
                )
                _check_unknown(item_el, known_attrs, known_children, item_xpath)
            entry["terms"] = terms
        # CodeList-level attributes and Alias apply to every kind, external included.
        if cl_el.get(_d("IsNonStandard")) == "Yes":
            entry["is_non_standard"] = True
        if cl_el.get("SASFormatName"):
            entry["sas_format_name"] = cl_el.get("SASFormatName")
        cl_std_oid_value = cl_el.get(_d("StandardOID"))
        if cl_std_oid_value:
            entry["standard"] = index.ref_or_oid(cl_std_oid_value)
        cl_comment_oid_value = cl_el.get(_d("CommentOID"))
        if cl_comment_oid_value:
            entry["comment"] = index.ref_or_oid(cl_comment_oid_value)
        cl_nci_code, cl_sponsor_aliases = _import_aliases(cl_el)
        if cl_nci_code:
            entry["nci_code"] = cl_nci_code
        if cl_sponsor_aliases:
            entry["aliases"] = cl_sponsor_aliases
        derived = f"CL.{_slugify(name)}"
        if oid_value != derived:
            entry["oid"] = oid_value
        # A name two codelists share can't say which: references use {oid: ...}.
        if cl_slugs.count(_slugify(name)) == 1:
            index.add(oid_value, "codelist", name.lower())
        codelists_data[codelist_keys.claim(name)] = entry
        known_children = (
            {_o("ExternalCodeList"), _o("Alias")}
            if ext_el is not None
            else {_o("CodeListItem"), _o("EnumeratedItem"), _o("Alias")}
        )
        _check_unknown(
            cl_el,
            {
                "OID",
                "Name",
                "DataType",
                "SASFormatName",
                _d("StandardOID"),
                _d("IsNonStandard"),
                _d("CommentOID"),
            },
            known_children | {_o("Description")},
            xpath,
        )

    # MethodDef*
    methods_data: dict[str, dict] = {}
    method_keys = _Keys(_path_to_slug)
    expression_contexts: list[str] = []
    for md_el in mdv_el.findall(_o("MethodDef")):
        oid_value = md_el.get("OID")
        xpath = f"/.../MethodDef[@OID={oid_value!r}]"
        entry: dict = {
            "name": md_el.get("Name"),
            "type": md_el.get("Type", "Computation"),
        }
        desc = ctx.text_of(md_el, _o("Description"), xpath=xpath, entry=entry)
        if desc:
            entry["description"] = desc
        expressions = []
        for fe_el in md_el.findall(_o("FormalExpression")):
            expressions.append(
                {"context": fe_el.get("Context"), "code": fe_el.text or ""}
            )
            if fe_el.get("Context") not in expression_contexts:
                expression_contexts.append(fe_el.get("Context"))
        if expressions:
            entry["expressions"] = expressions
        method_doc_refs = md_el.findall(_d("DocumentRef"))
        if method_doc_refs:
            entry["documents"] = [
                _import_document_ref(dr_el, index) for dr_el in method_doc_refs
            ]
        key = method_keys.claim(_slug_tail(oid_value))
        derived = f"MT.{_path_to_slug(key)}"
        if oid_value != derived:
            entry["oid"] = oid_value
        index.add(oid_value, "method", key)
        methods_data[key] = entry
        _check_unknown(
            md_el,
            {"OID", "Name", "Type"},
            {_o("Description"), _o("FormalExpression"), _d("DocumentRef")},
            xpath,
        )

    # ItemGroupDef* + ItemDef* -> datasets/<name>.yaml
    #
    # An ItemOID can be reused across ItemGroupDefs, not just within one - SDTM define.xml
    # files commonly share a single ItemDef for STUDYID (or DOMAIN) across every domain,
    # rather than giving each dataset its own. item_oid_owner_dataset tracks, globally, which
    # dataset first got the real ItemDef/Variable for a given ItemOID; every later ItemRef
    # against it - same dataset or a different one - becomes a same_as alias instead of a
    # second Variable claiming the same imported oid: override (which would collide at build
    # time, since two objects can't share one OID).
    datasets_data: dict[str, dict] = {}
    item_oid_owner_dataset: dict[str, str] = {}
    dataset_keys = _Keys()
    _report_repeated_names(
        "ItemGroupDef", [el.get("Name") for el in mdv_el.findall(_o("ItemGroupDef"))]
    )
    for ig_el in mdv_el.findall(_o("ItemGroupDef")):
        oid_value = ig_el.get("OID")
        name = ig_el.get("Name")
        xpath = f"/.../ItemGroupDef[@OID={oid_value!r}]"
        derived = f"IG.{_slugify(name)}"
        entry: dict = {
            "name": name,
            "label": "",
            "structure": ig_el.get(_d("Structure"), ""),
            "purpose": ig_el.get("Purpose", "Analysis"),
            "repeating": ig_el.get("Repeating") == "Yes",
            "is_reference_data": ig_el.get("IsReferenceData") == "Yes",
        }
        entry["label"] = (
            ctx.text_of(ig_el, _o("Description"), xpath=xpath, entry=entry, key="label")
            or ""
        )
        if ig_el.get("Domain"):
            entry["domain"] = ig_el.get("Domain")
        sas_name = ig_el.get("SASDatasetName")
        if sas_name and (sas_name != name or not is_sas_name(sas_name)):
            entry["sas_dataset_name"] = sas_name
        if ig_el.get(_d("IsNonStandard")) == "Yes":
            entry["is_non_standard"] = True
        if ig_el.get(_d("HasNoData")) == "Yes":
            entry["has_no_data"] = True
        cls_el = ig_el.find(_d("Class"))
        if cls_el is not None:  # absent for a non-standard ADaM dataset (§5.3.11.2)
            entry["class"] = cls_el.get("Name")
            _check_unknown(cls_el, {"Name"}, {_d("SubClass")}, xpath + "/Class")
            subclasses = []
            for sub_el in cls_el.findall(_d("SubClass")):
                sub_entry: dict = {"name": sub_el.get("Name")}
                if sub_el.get("ParentClass"):
                    sub_entry["parent_class"] = sub_el.get("ParentClass")
                subclasses.append(sub_entry)
                _check_unknown(
                    sub_el, {"Name", "ParentClass"}, set(), f"{xpath}/Class/SubClass"
                )
            if subclasses:
                entry["subclasses"] = subclasses
        std_oid_value = ig_el.get(_d("StandardOID"))
        if std_oid_value:
            entry["standard"] = index.ref_or_oid(std_oid_value)
        ig_comment_oid_value = ig_el.get(_d("CommentOID"))
        if ig_comment_oid_value:
            entry["comment"] = index.ref_or_oid(ig_comment_oid_value)
        leaf_el = ig_el.find(_d("leaf"))
        location = ig_el.get(_d("ArchiveLocationID"))
        leaf_id = leaf_el.get("ID") if leaf_el is not None else None
        if location != leaf_id:
            _report(
                "attribute",
                xpath,
                f"def:ArchiveLocationID={location!r} (build writes this dataset's own "
                f"def:leaf ID: {leaf_id!r})",
            )
        if leaf_el is not None:
            href = leaf_el.get(_x("href"))
            title = leaf_el.findtext(_d("title")) or ""
            leaf_entry: dict = {"href": href}
            if title and title != Path(href).name:
                leaf_entry["title"] = title
            if leaf_id != oidmod.leaf_dataset_oid(name):
                leaf_entry["oid"] = leaf_id
            entry["leaf"] = leaf_entry
            _check_unknown(leaf_el, {"ID", _x("href")}, {_d("title")}, xpath + "/leaf")
        if oid_value != derived:
            entry["oid"] = oid_value
        index.add(oid_value, "dataset", name.lower())

        item_refs = _in_order(ig_el.findall(_o("ItemRef")))
        keys: list[tuple[int, str]] = []
        variables: list[dict] = []
        listed: set[str] = set()
        for ir_el in item_refs:
            item_oid_value = ir_el.get("ItemOID")
            var_xpath = f"{xpath}/ItemRef[@ItemOID={item_oid_value!r}]"
            _check_unknown(
                ir_el,
                {
                    "ItemOID",
                    "OrderNumber",
                    "Mandatory",
                    "KeySequence",
                    "MethodOID",
                    "Role",
                    "RoleCodeListOID",
                    _d("IsNonStandard"),
                    _d("HasNoData"),
                },
                set(),  # a WhereClauseRef belongs in a value list only
                var_xpath,
            )
            if item_oid_value in listed:
                _report(
                    "element",
                    var_xpath,
                    "a second ItemRef to one ItemDef in a dataset (XSD: unique) - "
                    "not imported",
                )
                continue
            listed.add(item_oid_value)
            if item_oid_value in item_oid_owner_dataset:
                target_def = item_defs_by_oid.get(item_oid_value)
                # The same ItemDef reused from another dataset (e.g. STUDYID shared
                # across every SDTM domain): an alias under the same name and label.
                alias_name = (
                    target_def.get("Name") if target_def is not None else "ALIAS"
                )
                alias_label = (
                    ctx.text_of(target_def, _o("Description"), xpath=var_xpath)
                    or alias_name
                    if target_def is not None
                    else alias_name
                )
                var_entry = _import_alias_variable(
                    alias_name,
                    alias_label,
                    ir_el,
                    index,
                    item_oid_value,
                    context=var_xpath,
                )
                variables.append(var_entry)
                if ir_el.get("KeySequence"):
                    keys.append((int(ir_el.get("KeySequence")), var_entry["name"]))
                continue
            item_oid_owner_dataset[item_oid_value] = name
            item_el = item_defs_by_oid.get(item_oid_value)
            if item_el is None:
                _report(
                    "element",
                    var_xpath,
                    f"ItemRef with no matching ItemDef OID={item_oid_value!r}",
                )
                continue
            var_entry = _import_variable(
                item_el,
                ir_el,
                index,
                ctx,
                xpath=f"/.../ItemDef[@OID={item_oid_value!r}]",
            )
            var_oid = var_entry.pop("__oid__")
            if var_oid != oidmod.item_oid(name, var_entry["name"]):
                var_entry["oid"] = var_oid
            variables.append(var_entry)
            if ir_el.get("KeySequence"):
                keys.append((int(ir_el.get("KeySequence")), var_entry["name"]))
        entry["variables"] = variables
        if keys:
            entry["keys"] = [n for _, n in sorted(keys)]
        alias_els = ig_el.findall(_o("Alias"))
        if alias_els:
            entry["aliases"] = [
                {"context": a.get("Context"), "name": a.get("Name")} for a in alias_els
            ]
        datasets_data[dataset_keys.claim(name)] = entry
        _check_unknown(
            ig_el,
            {
                "OID",
                "Name",
                "SASDatasetName",
                "Domain",
                "Repeating",
                "IsReferenceData",
                "Purpose",
                _d("StandardOID"),
                _d("Structure"),
                _d("ArchiveLocationID"),
                _d("IsNonStandard"),
                _d("HasNoData"),
                _d("CommentOID"),
            },
            {_o("Description"), _o("ItemRef"), _o("Alias"), _d("Class"), _d("leaf")},
            xpath,
        )

    # ItemGroupDef document order, captured for fidelity - study.yaml's dataset_order:
    # only needs writing when it says something datasets/*.yaml's own alphabetical
    # file-loading order wouldn't already give a rebuild for free.
    dataset_name_order = [entry["name"] for entry in datasets_data.values()]
    if dataset_name_order != sorted(dataset_name_order):
        study_data["dataset_order"] = dataset_name_order

    # A ValueListDef has no OID of its own on the referencing side - the owning
    # dataset/variable is recovered via whichever ItemDef points at it with
    # def:ValueListRef, not by matching variable names (which need not be unique
    # across datasets).
    valuelist_owner: dict[str, tuple[str, str]] = {}
    for item_oid_value, item_el in item_defs_by_oid.items():
        vl_ref_el = item_el.find(_d("ValueListRef"))
        if vl_ref_el is None:
            continue
        found = index.by_oid.get(item_oid_value)
        if found is not None and found[0] == "item" and "." in found[1]:
            ds_name, var_name = found[1].split(".", 1)
            valuelist_owner[vl_ref_el.get("ValueListOID")] = (ds_name, var_name)

    # def:ValueListDef* -> valuelists/<dataset>__<variable>.yaml
    valuelists_data: dict[str, dict] = {}
    valuelist_keys = _Keys()
    value_items: set[str] = set()  # ItemDefs a value list owns
    for vl_el in mdv_el.findall(_d("ValueListDef")):
        oid_value = vl_el.get("OID")
        xpath = f"/.../ValueListDef[@OID={oid_value!r}]"
        item_refs = _in_order(vl_el.findall(_o("ItemRef")))
        if not item_refs:
            _report("element", xpath, "ValueListDef with no ItemRef")
            continue
        owner = valuelist_owner.get(oid_value)
        if owner is not None:
            dataset_name, variable_name = owner
        else:
            first_item_el = item_defs_by_oid.get(item_refs[0].get("ItemOID"))
            variable_name = (
                first_item_el.get("Name") if first_item_el is not None else "UNKNOWN"
            )
            dataset_name = None
            _report(
                "element",
                xpath,
                "no ItemDef references this ValueListDef via def:ValueListRef; guessing dataset",
            )
        entries = []
        listed = set()
        for i, ir_el in enumerate(item_refs, start=1):
            var_xpath = f"{xpath}/ItemRef[{i}]"
            _check_unknown(
                ir_el,
                {
                    "ItemOID",
                    "OrderNumber",
                    "Mandatory",
                    "KeySequence",
                    "MethodOID",
                    "Role",
                    "RoleCodeListOID",
                    _d("IsNonStandard"),
                    _d("HasNoData"),
                },
                {_d("WhereClauseRef")},
                var_xpath,
            )
            item_oid_value = ir_el.get("ItemOID")
            item_el = item_defs_by_oid.get(item_oid_value)
            if item_el is None:
                _report(
                    "element",
                    var_xpath,
                    f"ItemRef with no matching ItemDef OID={item_oid_value!r}",
                )
                continue
            if item_oid_value in listed:
                _report(
                    "element",
                    var_xpath,
                    "a second ItemRef to one ItemDef in a value list - not imported",
                )
                continue
            listed.add(item_oid_value)
            if (
                item_oid_value in item_oid_owner_dataset
                or item_oid_value in value_items
            ):  # defined elsewhere: same_as, not a second ItemDef
                label = ctx.text_of(item_el, _o("Description"), xpath=var_xpath)
                var_entry = _import_alias_variable(
                    item_el.get("Name"),
                    label or item_el.get("Name"),
                    ir_el,
                    index,
                    item_oid_value,
                    context=var_xpath,
                )
                var_entry["type"] = item_el.get("DataType")
            else:
                value_items.add(item_oid_value)
                var_entry = _import_variable(
                    item_el,
                    ir_el,
                    index,
                    ctx,
                    xpath=f"/.../ItemDef[@OID={item_oid_value!r}]",
                )
            if ir_el.get("KeySequence"):
                var_entry["key_sequence"] = int(ir_el.get("KeySequence"))
            entry_name = f"ENTRY{i}"
            wc_refs = [
                index.ref_or_oid(w.get("WhereClauseOID"))
                for w in ir_el.findall(_d("WhereClauseRef"))
            ]
            # Several def:WhereClauseRef = logical OR (§5.3.9.2.1) -> where: {any: [...]}.
            where_ref = wc_refs[0] if len(wc_refs) == 1 else {"any": wc_refs}
            var_entry_oid = var_entry.pop("__oid__", None)
            item_data = {k: v for k, v in var_entry.items()}
            if var_entry_oid:
                item_data["oid"] = var_entry_oid
            entries.append(
                {
                    "name": entry_name,
                    **({"where": where_ref} if wc_refs else {}),
                    "item": item_data,
                }
            )
        key = f"{(dataset_name or 'unknown').lower()}__{variable_name.lower()}"
        vl_entry: dict = {
            "dataset": dataset_name or "UNKNOWN",
            "variable": variable_name,
        }
        vl_desc = ctx.text_of(vl_el, _o("Description"), xpath=xpath, entry=vl_entry)
        if vl_desc:
            vl_entry["description"] = vl_desc
        vl_entry["entries"] = entries
        derived = f"VL.{_slugify(vl_entry['dataset'])}.{_slugify(variable_name)}"
        if oid_value != derived:
            vl_entry["oid"] = oid_value
        valuelists_data[valuelist_keys.claim(key)] = vl_entry
        _check_unknown(vl_el, {"OID"}, {_o("ItemRef"), _o("Description")}, xpath)

    for item_oid_value in item_defs_by_oid:
        if (
            item_oid_value not in item_oid_owner_dataset
            and item_oid_value not in value_items
        ):
            _report(
                "element",
                f"/.../ItemDef[@OID={item_oid_value!r}]",
                "ItemDef that no ItemRef references - not imported",
            )

    # arm:AnalysisResultDisplays -> analysis-results/<name>.yaml
    analysis_results_data: dict[str, dict] = {}
    displays_el = mdv_el.find(_a("AnalysisResultDisplays"))
    display_keys = _Keys(_path_to_slug)
    dataset_names = {
        el.get("OID"): el.get("Name") for el in mdv_el.findall(_o("ItemGroupDef"))
    }

    def _variable_of(item_oid_value: str, ig_oid_value: str) -> str | dict:
        """A bare name only for the dataset's own variable; a value-level item, or one
        shared from another dataset, stays a literal OID."""
        owner = item_oid_owner_dataset.get(item_oid_value)
        if owner is not None and owner == dataset_names.get(ig_oid_value):
            return item_defs_by_oid[item_oid_value].get("Name")
        return {"oid": item_oid_value}

    if displays_el is not None:
        for rd_el in displays_el.findall(_a("ResultDisplay")):
            oid_value = rd_el.get("OID")
            xpath = f"/.../ResultDisplay[@OID={oid_value!r}]"
            key = display_keys.claim(_slug_tail(oid_value))
            rd_entry: dict = {
                "name": rd_el.get("Name"),
                "title": "",
            }
            rd_entry["title"] = (
                ctx.text_of(
                    rd_el,
                    _o("Description"),
                    xpath=xpath,
                    entry=rd_entry,
                    key="title",
                )
                or ""
            )
            rd_entry.update(_document_ref_fields(rd_el, index))
            derived = f"RD.{_path_to_slug(key)}"
            if oid_value != derived:
                rd_entry["oid"] = oid_value
            results = []
            result_names = _Keys(_slugify)
            for ar_el in rd_el.findall(_a("AnalysisResult")):
                result = _import_analysis_result(ar_el, index, ctx, _variable_of)
                result["name"] = result_names.claim(result["name"]).upper()
                results.append(result)
            rd_entry["results"] = results
            analysis_results_data[key] = rd_entry
            _check_unknown(
                rd_el,
                {"OID", "Name"},
                {_o("Description"), _d("DocumentRef"), _a("AnalysisResult")},
                xpath,
            )
        _check_unknown(
            displays_el, set(), {_a("ResultDisplay")}, "/.../AnalysisResultDisplays"
        )

    if ctx.violations and not force_lang_en:
        print(
            f"error: {len(ctx.violations)} untranslated or duplicate TranslatedText element(s) found:"
        )
        for v in ctx.violations:
            print(f"  {v.xpath}: {v.detail}")
        raise ImportError_(
            f"{len(ctx.violations)} TranslatedText element(s) would be silently discarded; "
            "re-run with --force-lang-en to import anyway and drop them"
        )

    if destination.exists():
        removed = sum(1 for _ in destination.iterdir())
        shutil.rmtree(destination)
        if removed:
            print(
                f"cleared {removed} existing entr{'y' if removed == 1 else 'ies'} from {destination}"
            )
    destination.mkdir(parents=True)

    _write(destination, "study.yaml", study_data)
    if standards_data:
        _write(destination, "standards.yaml", {"standards": standards_data})
    if documents_data or annotated_crf_data or supplemental_docs_data:
        documents_file: dict = {"documents": documents_data}
        if annotated_crf_data:
            documents_file["annotated_crf"] = annotated_crf_data
        if supplemental_docs_data:
            documents_file["supplemental_docs"] = supplemental_docs_data
        _write(destination, "documents.yaml", documents_file)
    for name, entry in datasets_data.items():
        _write(destination, f"datasets/{name}.yaml", entry)
    for name, entry in codelists_data.items():
        _write(destination, f"codelists/{name}.yaml", entry)
    for relpath, entry in methods_data.items():
        _write(destination, f"methods/{relpath}.yaml", entry)
    for relpath, entry in comments_data.items():
        _write(destination, f"comments/{relpath}.yaml", entry)
    for relpath, entry in whereclauses_data.items():
        _write(destination, f"whereclauses/{relpath}.yaml", entry)
    for key, entry in valuelists_data.items():
        _write(destination, f"valuelists/{key}.yaml", entry)
    for relpath, entry in analysis_results_data.items():
        _write(destination, f"analysis-results/{relpath}.yaml", entry)

    if expression_contexts:
        study_data["expression_contexts"] = expression_contexts
        _write(destination, "study.yaml", study_data)


def _write(destination: Path, relpath: str, data: dict) -> None:
    """Write one file already canonical, so the first `define fmt` after an import isn't
    a whole-tree diff. A file that fails model validation - real source-data defects
    do - is written as built.
    """
    path = destination / relpath
    if not path.resolve().is_relative_to(destination.resolve()):
        raise ImportError_(f"refusing to write outside {destination}: {relpath!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = format_data(data, parser_for(Path(relpath)))
    yaml_io.write_text(path, text)


_slugify = oidmod.slugify
_path_to_slug = oidmod.path_to_slug


def _report_repeated_names(tag: str, names: list[str]) -> None:
    for name in sorted({n for n in names if names.count(n) > 1}):
        print(
            f"warning: {names.count(name)} {tag}s are named {name!r} - all are "
            "imported, but define build needs unique names: rename them"
        )


def _import_page_ref(page_el: etree._Element) -> dict | None:
    """One def:PDFPageRef: PageRefs, or FirstPage with LastPage. What neither shape
    holds is reported; None if nothing is left to point at."""
    first, last = page_el.get("FirstPage"), page_el.get("LastPage")
    refs = page_el.get("PageRefs", "").split()
    result: dict = {}
    xpath = "/.../PDFPageRef"
    if first and last:
        result["pages"] = {"first": int(first), "last": int(last)}
        if refs:
            _report("attribute", xpath, f"PageRefs={' '.join(refs)!r} beside a range")
        shape = PageRange(**result["pages"])
    elif refs:
        # Real page numbers are list[int]; bookmark names (and "007", "3-5", which an
        # int would rewrite) stay strings.
        numbers = all(r.isascii() and r.isdigit() and str(int(r)) == r for r in refs)
        shape = result["pages"] = [int(r) for r in refs] if numbers else refs
        for attr, value in (("FirstPage", first), ("LastPage", last)):
            if value:
                _report("attribute", xpath, f"{attr}={value!r} without the other")
    else:
        lost = ", ".join(f"{k}={v!r}" for k, v in page_el.attrib.items())
        _report(
            "element",
            xpath,
            f"PDFPageRef with neither PageRefs nor FirstPage+LastPage ({lost})",
        )
        return None
    if page_el.get("Title"):
        result["title"] = page_el.get("Title")
    page_type = page_el.get("Type")
    if page_type and page_type != inferred_page_type(shape):
        result["type"] = page_type
    _check_unknown(
        page_el,
        {"PageRefs", "FirstPage", "LastPage", "Type", "Title"},
        set(),
        xpath,
    )
    return result


def _import_document_ref(doc_ref_el: etree._Element, index: ReverseIndex) -> dict:
    """One def:DocumentRef: `pages:`/`title:` for one def:PDFPageRef, `page_refs:` for
    several (maxOccurs="unbounded")."""
    leaf_id = doc_ref_el.get("leafID")
    result: dict = {"ref": index.ref_or_oid(leaf_id)}
    page_refs = [
        ref
        for p in doc_ref_el.findall(_d("PDFPageRef"))
        if (ref := _import_page_ref(p)) is not None
    ]
    if len(page_refs) == 1:
        result.update(page_refs[0])
    elif page_refs:
        result["page_refs"] = page_refs
    _check_unknown(doc_ref_el, {"leafID"}, {_d("PDFPageRef")}, "/.../DocumentRef")
    return result


def _document_ref_fields(parent_el: etree._Element, index: ReverseIndex) -> dict:
    """`document:` for one def:DocumentRef child, `documents:` for several."""
    refs = [
        _import_document_ref(d, index) for d in parent_el.findall(_d("DocumentRef"))
    ]
    if len(refs) == 1:
        return {"document": refs[0]}
    return {"documents": refs} if refs else {}


def _import_aliases(el: etree._Element) -> tuple[str | None, list[dict]]:
    """Alias children: the Context="nci:ExtCodeID" one as nci_code, the rest as aliases."""
    nci_code = None
    aliases = []
    for alias_el in el.findall(_o("Alias")):
        if alias_el.get("Context") == "nci:ExtCodeID" and nci_code is None:
            nci_code = alias_el.get("Name")
        else:
            aliases.append(
                {"context": alias_el.get("Context"), "name": alias_el.get("Name")}
            )
    return nci_code, aliases


def _import_variable(
    item_el: etree._Element,
    ir_el: etree._Element,
    index: ReverseIndex,
    ctx: ImportContext,
    *,
    xpath: str,
) -> dict:
    name = item_el.get("Name")
    entry: dict = {
        "name": name,
        "label": "",
        "type": item_el.get("DataType"),
    }
    entry["label"] = (
        ctx.text_of(item_el, _o("Description"), xpath=xpath, entry=entry, key="label")
        or ""
    )
    sas_field_name = item_el.get("SASFieldName")
    if sas_field_name and (sas_field_name != name or not is_sas_name(sas_field_name)):
        entry["sas_field_name"] = sas_field_name
    if item_el.get("Length"):
        entry["length"] = int(item_el.get("Length"))
    if item_el.get("SignificantDigits"):
        entry["significant_digits"] = int(item_el.get("SignificantDigits"))
    if item_el.get(_d("DisplayFormat")):
        entry["display_format"] = item_el.get(_d("DisplayFormat"))
    entry["mandatory"] = ir_el.get("Mandatory") == "Yes"
    _import_item_ref_role(entry, ir_el, index)
    if ir_el.get(_d("IsNonStandard")) == "Yes":
        entry["is_non_standard"] = True
    if ir_el.get(_d("HasNoData")) == "Yes":
        entry["has_no_data"] = True
    cl_ref_el = item_el.find(_o("CodeListRef"))
    if cl_ref_el is not None:
        entry["codelist"] = index.ref_or_oid(cl_ref_el.get("CodeListOID"))
        _check_unknown(cl_ref_el, {"CodeListOID"}, set(), xpath + "/CodeListRef")
    method_oid_value = ir_el.get("MethodOID")
    if method_oid_value:
        entry["method"] = index.ref_or_oid(method_oid_value)
    comment_oid_value = item_el.get(_d("CommentOID"))
    if comment_oid_value:
        entry["comment"] = index.ref_or_oid(comment_oid_value)
    vl_ref_el = item_el.find(_d("ValueListRef"))
    if vl_ref_el is not None:
        entry["valuelist"] = index.ref_or_oid(vl_ref_el.get("ValueListOID"))
        _check_unknown(vl_ref_el, {"ValueListOID"}, set(), xpath + "/ValueListRef")
    item_aliases = [
        {"context": a.get("Context"), "name": a.get("Name")}
        for a in item_el.findall(_o("Alias"))
    ]
    if item_aliases:
        entry["aliases"] = item_aliases
    origin_els = item_el.findall(_d("Origin"))
    origins = [
        _import_origin(o, index, ctx, xpath=f"{xpath}/Origin[{n}]")
        for n, o in enumerate(origin_els, start=1)
    ]
    if len(origins) == 1:
        entry["origin"] = origins[0]
    elif origins:
        entry["origin"] = origins
    _check_unknown(
        item_el,
        {
            "OID",
            "Name",
            "SASFieldName",
            "DataType",
            "Length",
            "SignificantDigits",
            _d("DisplayFormat"),
            _d("CommentOID"),
        },
        {
            _o("Description"),
            _o("CodeListRef"),
            _o("Alias"),
            _d("Origin"),
            _d("ValueListRef"),
        },
        xpath,
    )
    entry["__oid__"] = item_el.get("OID")
    return entry


def _import_alias_variable(
    name: str,
    label: str,
    ir_el: etree._Element,
    index: ReverseIndex,
    item_oid_value: str,
    *,
    context: str,
) -> dict:
    entry: dict = {
        "name": name,
        "label": label,
        "type": "text",
        "mandatory": ir_el.get("Mandatory") == "Yes",
        "same_as": index.ref_or_oid(item_oid_value),
    }
    _import_item_ref_role(entry, ir_el, index)
    if ir_el.get(_d("IsNonStandard")) == "Yes":
        entry["is_non_standard"] = True
    if ir_el.get(_d("HasNoData")) == "Yes":
        entry["has_no_data"] = True
    method_oid_value = ir_el.get("MethodOID")
    if method_oid_value:
        entry["method"] = index.ref_or_oid(method_oid_value)
    return entry


def _import_item_ref_role(
    entry: dict, ir_el: etree._Element, index: ReverseIndex
) -> None:
    if ir_el.get("Role"):
        entry["role"] = ir_el.get("Role")
    if ir_el.get("RoleCodeListOID"):
        entry["role_codelist"] = index.ref_or_oid(ir_el.get("RoleCodeListOID"))


def _import_origin(
    origin_el: etree._Element, index: ReverseIndex, ctx: ImportContext, *, xpath: str
) -> dict:
    origin_type = origin_el.get("Type")
    entry: dict = {"type": origin_type}
    text_field = "source" if origin_type == "Predecessor" else "description"
    desc_text = ctx.text_of(
        origin_el, _o("Description"), xpath=xpath, entry=entry, key=text_field
    )
    if desc_text:
        entry[text_field] = desc_text
    if origin_el.get("Source"):
        entry["data_source"] = origin_el.get("Source")
    doc_refs = [
        _import_document_ref(d, index) for d in origin_el.findall(_d("DocumentRef"))
    ]
    if len(doc_refs) == 1 and "page_refs" not in doc_refs[0]:
        # The one-reference shorthand: document:/pages:/pages_title:.
        entry["document"] = doc_refs[0]["ref"]
        if "pages" in doc_refs[0]:
            entry["pages"] = doc_refs[0]["pages"]
        if "title" in doc_refs[0]:
            entry["pages_title"] = doc_refs[0]["title"]
        if "type" in doc_refs[0]:
            entry["pages_type"] = doc_refs[0]["type"]
    elif doc_refs:
        entry["documents"] = doc_refs
    _check_unknown(
        origin_el, {"Type", "Source"}, {_o("Description"), _d("DocumentRef")}, xpath
    )
    return entry


def _import_analysis_result(
    ar_el: etree._Element,
    index: ReverseIndex,
    ctx: ImportContext,
    variable_of: Callable[[str, str], str | dict],
) -> dict:
    oid_value = ar_el.get("OID")
    xpath = f"/.../AnalysisResult[@OID={oid_value!r}]"
    entry: dict = {
        "name": _slug_tail(oid_value).upper(),
        "description": "",
        "reason": ar_el.get("AnalysisReason"),
        "purpose": ar_el.get("AnalysisPurpose"),
    }
    entry["description"] = (
        ctx.text_of(ar_el, _o("Description"), xpath=xpath, entry=entry) or ""
    )
    if ar_el.get("ParameterOID"):
        entry["parameter"] = index.ref_or_oid(ar_el.get("ParameterOID"))
    datasets_el = ar_el.find(_a("AnalysisDatasets"))
    datasets: list[dict] = []
    if datasets_el is not None:
        join_comment_oid = datasets_el.get(_d("CommentOID"))
        if join_comment_oid:
            entry["join_comment"] = index.ref_or_oid(join_comment_oid)
        for ad_el in datasets_el.findall(_a("AnalysisDataset")):
            ig_oid_value = ad_el.get("ItemGroupOID")
            ad_xpath = f"{xpath}/AnalysisDataset[@ItemGroupOID={ig_oid_value!r}]"
            ds_entry: dict = {"dataset": index.ref_or_oid(ig_oid_value)}
            wc_ref_el = ad_el.find(_d("WhereClauseRef"))
            if wc_ref_el is not None:
                ds_entry["where"] = index.ref_or_oid(wc_ref_el.get("WhereClauseOID"))
            variables = []
            for av_el in ad_el.findall(_a("AnalysisVariable")):
                variables.append(variable_of(av_el.get("ItemOID"), ig_oid_value))
            if variables:
                ds_entry["variables"] = variables
            datasets.append(ds_entry)
            _check_unknown(
                ad_el,
                {"ItemGroupOID"},
                {_d("WhereClauseRef"), _a("AnalysisVariable")},
                ad_xpath,
            )
        _check_unknown(
            datasets_el,
            {_d("CommentOID")},
            {_a("AnalysisDataset")},
            xpath + "/AnalysisDatasets",
        )
    entry["datasets"] = datasets
    doc_el = ar_el.find(_a("Documentation"))
    if doc_el is not None:
        doc_entry: dict = {"description": ""}
        doc_entry["description"] = (
            ctx.text_of(
                doc_el,
                _o("Description"),
                xpath=xpath + "/Documentation",
                entry=doc_entry,
            )
            or ""
        )
        doc_entry.update(_document_ref_fields(doc_el, index))
        entry["documentation"] = doc_entry
        _check_unknown(
            doc_el,
            set(),
            {_o("Description"), _d("DocumentRef")},
            xpath + "/Documentation",
        )
    pc_el = ar_el.find(_a("ProgrammingCode"))
    if pc_el is not None:
        pc_entry: dict = {}
        if pc_el.get("Context"):
            pc_entry["context"] = pc_el.get("Context")
        code_el = pc_el.find(_a("Code"))
        if code_el is not None:
            pc_entry["code"] = code_el.text or ""
        pc_entry.update(_document_ref_fields(pc_el, index))
        entry["programming_code"] = pc_entry
        _check_unknown(
            pc_el,
            {"Context"},
            {_a("Code"), _d("DocumentRef")},
            xpath + "/ProgrammingCode",
        )
    # AnalysisResult's derived OID includes the parent ResultDisplay's path (AR.<PATH>.<ENTRY>);
    # `name:` here is synthesised from the OID tail rather than a real CDISC Name (there isn't
    # one), so it is not worth recomputing the derivation just to possibly skip a redundant
    # override - always set it, like the other value-level / no-natural-name imports.
    entry["oid"] = oid_value
    _check_unknown(
        ar_el,
        {"OID", "ParameterOID", "AnalysisReason", "AnalysisPurpose"},
        {
            _o("Description"),
            _a("AnalysisDatasets"),
            _a("Documentation"),
            _a("ProgrammingCode"),
        },
        xpath,
    )
    return entry
