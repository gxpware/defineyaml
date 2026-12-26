"""Load the file tree, build the symbol table, resolve references.

Implements CLAUDE.md §3, "The linker pass": load every file, derive or
look up an OID for every object, resolve every `Ref` field against that
table, and hard-fail on a collision or an unresolved reference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from . import oid as oidmod
from . import standard_ref
from .io.yaml_io import LOAD_ERRORS, load_plain
from .models import (
    CodeList,
    CommentDef,
    Dataset,
    DocumentsFile,
    EnumeratedCodeList,
    MethodDef,
    Ref,
    RefByOid,
    ResultDisplay,
    StandardDef,
    StandardsFile,
    StudyFile,
    ValueListDef,
    WhereAny,
    WhereClauseDef,
    derive_linked_terms,
    parse_codelist,
)


class LinkError(Exception):
    """A hard-fail condition from the linker pass: collision or unresolved reference."""


@dataclass
class LoadedTree:
    root: Path
    study: StudyFile
    standards: StandardsFile
    documents: DocumentsFile
    datasets: dict[str, tuple[Path, Dataset]] = field(default_factory=dict)
    codelists: dict[str, tuple[Path, CodeList]] = field(default_factory=dict)
    methods: dict[str, tuple[Path, MethodDef]] = field(default_factory=dict)
    comments: dict[str, tuple[Path, CommentDef]] = field(default_factory=dict)
    valuelists: dict[str, tuple[Path, ValueListDef]] = field(default_factory=dict)
    whereclauses: dict[str, tuple[Path, WhereClauseDef]] = field(default_factory=dict)
    analysis_results: dict[str, tuple[Path, ResultDisplay]] = field(
        default_factory=dict
    )


def _validate(model_validate, data, path: Path):
    """Wrap a pydantic model_validate call so a bad file fails with its path attached,
    as a LinkError the CLI already renders cleanly, instead of a raw ValidationError
    traceback that names the model but not which of possibly dozens of files it came from.
    """
    try:
        return model_validate(data)
    except ValidationError as exc:
        raise LinkError(f"{path}: {exc}") from exc


def _load(path: Path):
    """load_plain(), with an unreadable or malformed file reported as a LinkError naming it."""
    try:
        return load_plain(path)
    except LOAD_ERRORS as exc:
        raise LinkError(f"{path}: {exc}") from exc


def _load_dir(root: Path, subdir: str, parse):
    result: dict[str, tuple[Path, object]] = {}
    directory = root / subdir
    if not directory.is_dir():
        return result
    for path in sorted(directory.rglob("*.yaml")):
        rel = path.relative_to(directory).with_suffix("").as_posix()
        result[rel] = (path, _validate(parse, _load(path), path))
    return result


def _unique(
    by_path: dict[str, tuple[Path, object]], kind: str, name_of
) -> dict[str, tuple[Path, object]]:
    """Re-key files by their object's own name; two files with one name is an error,
    not a silent overwrite."""
    result: dict[str, tuple[Path, object]] = {}
    for path, obj in by_path.values():
        name = name_of(obj)
        if name in result:
            raise LinkError(
                f"duplicate {kind} name {name!r}: defined in {result[name][0]} and {path}"
            )
        result[name] = (path, obj)
    return result


def _ordered_datasets(
    by_name: dict[str, tuple[Path, Dataset]], order: list[str]
) -> dict[str, tuple[Path, Dataset]]:
    """study.yaml's dataset_order: first (each name at most once - a repeat or a name
    that doesn't match any dataset contributes nothing, silently; define lint reports
    the latter as a stale-reference warning, since this loader has no reporting channel
    of its own), then every remaining dataset alphabetically, exactly like today's
    behaviour for a study that has never set dataset_order:.
    """
    ordered: dict[str, tuple[Path, Dataset]] = {}
    for name in order:
        if name in by_name and name not in ordered:
            ordered[name] = by_name[name]
    for name in sorted(by_name):
        if name not in ordered:
            ordered[name] = by_name[name]
    return ordered


def expand_linked_codelists(
    codelists: dict[str, tuple[Path, CodeList]],
) -> dict[str, tuple[Path, CodeList]]:
    """Fill in every `linked_to:` codelist's terms from its source's decodes (XMLYAML.md,
    "Linked codelists"). The source must be an enumerated codelist with decodes that is
    not itself linked - one hop, so there is no chain or cycle to resolve. Names match
    the way every other reference does (slugified). The derived list is re-validated, so
    two source terms sharing a decode fail here as a duplicate code, naming the link.
    """
    by_slug: dict[str, list[tuple[Path, CodeList]]] = {}
    for name, entry in codelists.items():
        try:
            by_slug.setdefault(_norm(name), []).append(entry)
        except ValueError:  # an unsluggable name - build_symbol_table reports it
            continue
    expanded = dict(codelists)
    for name, (path, cl) in codelists.items():
        if not isinstance(cl, EnumeratedCodeList) or cl.linked_to is None:
            continue
        where = f"{path}: linked_to: {cl.linked_to!r}"
        try:
            matches = by_slug.get(_norm(cl.linked_to), [])
        except ValueError:
            matches = []
        if not matches:
            raise LinkError(f"{where} - no codelist with that name")
        if len(matches) > 1:
            files = ", ".join(str(p) for p, _ in matches)
            raise LinkError(f"{where} - ambiguous, several codelists match: {files}")
        source = matches[0][1]
        if source is cl:
            raise LinkError(f"{where} - a codelist can't be linked to itself")
        if not isinstance(source, EnumeratedCodeList):
            raise LinkError(
                f"{where} - the source is an external dictionary, not terms"
            )
        if source.linked_to is not None:
            raise LinkError(
                f"{where} - the source is itself linked (to {source.linked_to!r}); "
                "link to that codelist directly"
            )
        if not source.terms or source.terms[0].decode is None:
            raise LinkError(
                f"{where} - the source has no decodes (EnumeratedItem) to derive values from"
            )
        data = cl.model_dump(exclude_none=True, exclude={"linked_to", "terms"})
        data["terms"] = [
            t.model_dump(exclude_none=True) for t in derive_linked_terms(source)
        ]
        derived = _validate(EnumeratedCodeList.model_validate, data, path)
        derived.linked_to = cl.linked_to
        expanded[name] = (path, derived)
    return expanded


def load_tree(root: Path) -> LoadedTree:
    """Load every file under `root` into its pydantic model, keyed by relative path."""
    study_path = root / "study.yaml"
    study = _validate(StudyFile.model_validate, _load(study_path), study_path)
    standards_path = root / "standards.yaml"
    standards = (
        _validate(StandardsFile.model_validate, _load(standards_path), standards_path)
        if standards_path.exists()
        else StandardsFile(standards=[])
    )
    documents_path = root / "documents.yaml"
    documents = (
        _validate(DocumentsFile.model_validate, _load(documents_path), documents_path)
        if documents_path.exists()
        else DocumentsFile(documents=[])
    )

    datasets_by_path = _load_dir(root, "datasets", Dataset.model_validate)
    datasets = _ordered_datasets(
        _unique(datasets_by_path, "dataset", lambda ds: ds.name),
        study.dataset_order,
    )

    codelists_by_path = _load_dir(root, "codelists", parse_codelist)
    codelists = expand_linked_codelists(
        _unique(codelists_by_path, "codelist", lambda cl: cl.name)
    )

    methods = _load_dir(root, "methods", MethodDef.model_validate)
    comments = _load_dir(root, "comments", CommentDef.model_validate)
    whereclauses = _load_dir(root, "whereclauses", WhereClauseDef.model_validate)
    analysis_results = _load_dir(root, "analysis-results", ResultDisplay.model_validate)

    valuelists_by_path = _load_dir(root, "valuelists", ValueListDef.model_validate)
    valuelists = _unique(
        valuelists_by_path, "valuelist", lambda vl: f"{vl.dataset}/{vl.variable}"
    )

    return LoadedTree(
        root=root,
        study=study,
        standards=standards,
        documents=documents,
        datasets=datasets,
        codelists=codelists,
        methods=methods,
        comments=comments,
        valuelists=valuelists,
        whereclauses=whereclauses,
        analysis_results=analysis_results,
    )


@dataclass
class _Registration:
    kind: str
    key: str
    oid: str
    path: Path


class SymbolTable:
    """kind, key -> final OID, plus the reverse map used for collision detection."""

    def __init__(self) -> None:
        self._by_key: dict[tuple[str, str], _Registration] = {}
        self._by_oid: dict[str, _Registration] = {}
        self._referenced: set[tuple[str, str]] = set()
        # Names several objects share (allowed with different OIDs): no reference.
        self.ambiguous: set[tuple[str, str]] = set()
        # (kind, slug of a longer reference form) -> the key it means (standard_ref.py)
        self.aliases: dict[tuple[str, str], str] = {}
        # ItemDef OID -> the datasets (normalised) with an ItemRef to it
        self._item_datasets: dict[str, set[str]] = {}

    def register(
        self, kind: str, key: str, derived_oid: str, override: str | None, path: Path
    ) -> str:
        final_oid = oidmod.resolve_oid(override, derived_oid)
        existing = self._by_key.get((kind, key))
        if existing is not None:
            raise LinkError(
                f"duplicate {kind} name {key!r}: defined in {existing.path} and {path}"
            )
        collision = self._by_oid.get(final_oid)
        if collision is not None:
            raise LinkError(
                f"OID collision on {final_oid!r}: {collision.kind} {collision.key!r} "
                f"({collision.path}) and {kind} {key!r} ({path})"
            )
        reg = _Registration(kind, key, final_oid, path)
        self._by_key[(kind, key)] = reg
        self._by_oid[final_oid] = reg
        return final_oid

    def lookup(self, kind: str, key: str) -> str | None:
        reg = self._by_key.get((kind, key))
        if reg is None:
            return None
        self._referenced.add((kind, key))
        return reg.oid

    def add_item_ref(self, oid_value: str, dataset: str) -> None:
        self._item_datasets.setdefault(oid_value, set()).add(dataset)

    def item_datasets(self, oid_value: str) -> set[str]:
        """The (normalised) names of the datasets containing an ItemDef: its owner and,
        for one shared with same_as: (split datasets), every other. Empty if unknown.
        """
        reg = self._by_oid.get(oid_value)
        if reg is None or reg.kind != "item":
            return set()
        return {reg.key.split(".")[0]} | self._item_datasets.get(oid_value, set())

    def mark_oid(self, oid_value: str) -> None:
        """A literal {oid: ...} reference uses its target too."""
        reg = self._by_oid.get(oid_value)
        if reg is not None:
            self._referenced.add((reg.kind, reg.key))

    def lookup_own(self, kind: str, key: str) -> str | None:
        """Like lookup(), but for an object retrieving its own registered OID during
        emission (every `_xxx_def` in xml_emit.py does this, to respect an `oid:`
        override without re-deriving it) - not a real cross-reference, so it must NOT
        mark the object as referenced. Using lookup() here would make orphans() always
        return empty: build_odm's own emission loop touches every codelist/method/
        comment/whereclause's own key regardless of whether anything else references it.
        """
        reg = self._by_key.get((kind, key))
        return reg.oid if reg is not None else None

    def orphans(self, kinds: tuple[str, ...]) -> list[tuple[str, str, Path]]:
        return [
            (reg.kind, reg.key, reg.path)
            for (kind, key), reg in self._by_key.items()
            if kind in kinds and (kind, key) not in self._referenced
        ]


def _norm(name: str) -> str:
    return oidmod.slugify(name)


def _norm_path(path_str: str) -> str:
    return oidmod.path_to_slug(path_str)


def standard_name_counts(tree: LoadedTree) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, _ in _iter_standards(tree):
        key = _norm(name)
        counts[key] = counts.get(key, 0) + 1
    return counts


def standard_lookup_key(
    counts: dict[str, int], name: str, publishing_set: str | None, version: str
) -> str:
    """Symbol-table key for a `standard`, shared by registration (build_symbol_table) and
    xml_emit's def:Standards loop: the bare Name while it's unique, else with the
    PublishingSet and Version (two CT versions, or SDTM's and ADaM's CT, share a Name).
    What a `standard:` reference may say is standard_ref.py's job.
    """
    plain = _norm(name)
    if counts.get(plain, 0) == 1:
        return plain
    parts = [plain]
    if publishing_set is not None:
        parts.append(_norm(publishing_set))
    parts.append(_norm(version))
    return ".".join(parts)


def codelist_counts(tree: LoadedTree) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in tree.codelists:
        key = _norm(name)
        counts[key] = counts.get(key, 0) + 1
    return counts


def codelist_lookup_key(counts: dict[str, int], name: str) -> str:
    """Like standard_lookup_key: the slug while only one codelist has it; codelists
    sharing one ("Unit (mg)", "Unit mg") get a key no name reference can produce."""
    slug = _norm(name)
    return slug if counts.get(slug, 0) <= 1 else f"{slug}\0{name}"


def build_symbol_table(tree: LoadedTree) -> SymbolTable:
    table = SymbolTable()

    std_name_counts = standard_name_counts(tree)
    for name, (path, std) in _iter_standards(tree):
        key = standard_lookup_key(
            std_name_counts, name, std.publishing_set, std.version
        )
        table.register("standard", key, oidmod.standard_oid(name), std.oid, path)
    _register_standard_forms(table, tree.standards.standards, std_name_counts)

    for name, (path, doc) in _iter_documents(tree):
        table.register(
            "document", _norm(name), oidmod.leaf_document_oid(name), doc.oid, path
        )

    for name, (path, ds) in tree.datasets.items():
        table.register("dataset", _norm(name), oidmod.itemgroup_oid(name), ds.oid, path)
        if ds.leaf is not None:
            table.register(
                "leaf", _norm(name), oidmod.leaf_dataset_oid(name), ds.leaf.oid, path
            )
        for var in ds.variables:
            if var.same_as is not None:
                # An alias variable has no ItemDef, and so no OID, of its own:
                # it emits a second ItemRef against the same_as target's OID
                # (CLAUDE.md §3, "No OR" - see xml_emit._item_ref_for_variable).
                continue
            table.register(
                "item",
                f"{_norm(name)}.{_norm(var.name)}",
                oidmod.item_oid(name, var.name),
                var.oid,
                path,
            )

    cl_counts = codelist_counts(tree)
    for name, (path, cl) in tree.codelists.items():
        key = codelist_lookup_key(cl_counts, name)
        table.register("codelist", key, oidmod.codelist_oid(name), cl.oid, path)
    table.ambiguous |= {("codelist", k) for k, n in cl_counts.items() if n > 1}

    for relpath, (path, md) in tree.methods.items():
        table.register(
            "method", _norm_path(relpath), oidmod.method_oid(relpath), md.oid, path
        )

    for relpath, (path, com) in tree.comments.items():
        table.register(
            "comment", _norm_path(relpath), oidmod.comment_oid(relpath), com.oid, path
        )

    for relpath, (path, wc) in tree.whereclauses.items():
        table.register(
            "whereclause",
            _norm_path(relpath),
            oidmod.whereclause_named_oid(relpath),
            wc.oid,
            path,
        )

    for key, (path, vl) in tree.valuelists.items():
        table.register(
            "valuelist",
            f"{_norm(vl.dataset)}.{_norm(vl.variable)}",
            oidmod.valuelist_oid(vl.dataset, vl.variable),
            vl.oid,
            path,
        )
        for entry in vl.entries:
            item_key = f"{_norm(vl.dataset)}.{_norm(vl.variable)}.{_norm(entry.name)}"
            if entry.item.same_as is None:  # else: an ItemRef to another's ItemDef
                table.register(
                    "item",
                    item_key,
                    oidmod.item_value_level_oid(vl.dataset, vl.variable, entry.name),
                    entry.item.oid,
                    path,
                )
            if isinstance(entry.where, list) and entry.where:
                _register_inline_where(
                    table,
                    item_key,
                    oidmod.whereclause_inline_oid(vl.dataset, vl.variable, entry.name),
                    path,
                )
            elif isinstance(entry.where, WhereAny):
                # Inline branch n of a where: {any: [...]} (xml_emit uses the same OID).
                for n, branch in enumerate(entry.where.any, start=1):
                    if isinstance(branch, list):
                        _register_inline_where(
                            table,
                            f"{item_key}.{n}",
                            oidmod.whereclause_inline_oid(
                                vl.dataset, vl.variable, f"{entry.name}.{n}"
                            ),
                            path,
                        )

    for relpath, (path, rd) in tree.analysis_results.items():
        table.register(
            "resultdisplay",
            _norm_path(relpath),
            oidmod.result_display_oid(relpath),
            rd.oid,
            path,
        )
        for result in rd.results:
            table.register(
                "analysisresult",
                f"{_norm_path(relpath)}.{_norm(result.name)}",
                oidmod.analysis_result_oid(relpath, result.name),
                result.oid,
                path,
            )

    # Every dataset's ItemRefs to another's ItemDef, now that all are registered.
    for name, (_path, ds) in tree.datasets.items():
        for var in ds.variables:
            if var.same_as is None:
                continue
            if isinstance(var.same_as, RefByOid):
                target = var.same_as.oid
            else:
                key = ".".join(_norm(p) for p in var.same_as.split("."))
                target = table.lookup_own("item", key)
            if target is not None:  # else the emitter reports the unresolved reference
                table.add_item_ref(target, _norm(name))

    return table


def _register_standard_forms(
    table: SymbolTable, standards: list[StandardDef], counts: dict[str, int]
) -> None:
    """Every form a `standard:` reference may take: an alias where it means one entry,
    ambiguous where it means several."""
    for std in standards:
        for form in standard_ref.forms(std):
            found = standard_ref.matching(standards, form)
            slug = _norm(form)
            if len(found) > 1:
                table.ambiguous.add(("standard", slug))
            else:
                (one,) = found
                table.aliases["standard", slug] = standard_lookup_key(
                    counts, one.name, one.publishing_set, one.version
                )


def _register_inline_where(
    table: SymbolTable, key: str, derived_oid: str, path: Path
) -> None:
    table.register("whereclause", key, derived_oid, None, path)
    # nothing looks it up by name: its value list entry is its reference
    table.lookup("whereclause", key)


def _iter_standards(tree: LoadedTree):
    path = tree.root / "standards.yaml"
    for std in tree.standards.standards:
        yield std.name, (path, std)


def _iter_documents(tree: LoadedTree):
    path = tree.root / "documents.yaml"
    for doc in tree.documents.documents:
        yield doc.name, (path, doc)


def resolve_ref(
    table: SymbolTable, kind: str, ref: Ref | None, *, context: str
) -> str | None:
    """Resolve a single-segment or path-form reference field to its OID."""
    if ref is None:
        return None
    if isinstance(ref, RefByOid):
        table.mark_oid(ref.oid)
        return ref.oid
    key = (
        _norm_path(ref) if kind in ("method", "comment", "whereclause") else _norm(ref)
    )
    if (kind, key) in table.ambiguous:
        hint = "{oid: ...}"
        if kind == "standard":
            hint = f"its publishing set and/or version ('CDISC/NCI ADaM'), or {hint}"
        raise LinkError(
            f"ambiguous reference: several {kind}s are called {ref!r} - use "
            f"{hint} ({context})"
        )
    oid_value = table.lookup(kind, table.aliases.get((kind, key), key))
    if oid_value is None:
        raise LinkError(f"unresolved reference: {kind} {ref!r} ({context})")
    return oid_value


def resolve_item_ref(table: SymbolTable, ref: Ref, *, context: str) -> str:
    """Resolve a dotted `DATASET.VARIABLE` or `DATASET.VARIABLE.ENTRY` item reference."""
    if isinstance(ref, RefByOid):
        return ref.oid
    parts = ref.split(".")
    if len(parts) not in (2, 3):
        raise LinkError(
            f"item reference must be DATASET.VARIABLE or DATASET.VARIABLE.ENTRY, got {ref!r} ({context})"
        )
    key = ".".join(_norm(p) for p in parts)
    oid_value = table.lookup("item", key)
    if oid_value is None:
        raise LinkError(f"unresolved reference: item {ref!r} ({context})")
    return oid_value


def resolve_scoped_item_ref(
    table: SymbolTable, dataset_name: str, ref: Ref, *, context: str
) -> str:
    """Resolve a bare variable name against a known dataset (ARM AnalysisDataset.variables)."""
    if isinstance(ref, RefByOid):
        return ref.oid
    key = f"{_norm(dataset_name)}.{_norm(ref)}"
    oid_value = table.lookup("item", key)
    if oid_value is None:
        raise LinkError(f"unresolved reference: item {dataset_name}.{ref} ({context})")
    return oid_value


def resolve_valuelist_ref(
    table: SymbolTable, current_dataset: str, ref: Ref, *, context: str
) -> str:
    """Resolve `valuelist:` - either `VARIABLE` (within the current dataset) or `DATASET.VARIABLE`."""
    if isinstance(ref, RefByOid):
        return ref.oid
    parts = ref.split(".")
    if len(parts) == 1:
        dataset_name, variable_name = current_dataset, parts[0]
    elif len(parts) == 2:
        dataset_name, variable_name = parts
    else:
        raise LinkError(
            f"valuelist reference must be VARIABLE or DATASET.VARIABLE, got {ref!r} ({context})"
        )
    key = f"{_norm(dataset_name)}.{_norm(variable_name)}"
    oid_value = table.lookup("valuelist", key)
    if oid_value is None:
        raise LinkError(f"unresolved reference: valuelist {ref!r} ({context})")
    return oid_value
