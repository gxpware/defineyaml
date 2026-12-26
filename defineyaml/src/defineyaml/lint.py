"""`define lint` (CLAUDE.md build order step 4): everything Define-XML's XSD and this
tool's own pydantic models don't already catch - cross-reference integrity, orphaned
objects, and the project's own documented conventions (CLAUDE.md §3/§6/§7.5).

Deliberately tolerant, the same posture as defineyaml_editor/usages.py: one file with a schema error
is reported on its own, and every other check still runs against whatever *did* load -
unlike `define build`'s linker pass, which hard-fails the whole run on the first problem
(correctly so; a build should never silently emit a partial define.xml). A linter's job is
finding as much as it can in one pass, not stopping at the first thing wrong.

Severities:
  - "error": would also fail `define build` (a duplicate slug, an unresolved reference,
    a file that doesn't validate against its model).
  - "warning": schema-valid but worth a human's attention - a convention drifted from,
    an unreferenced object, a likely oversight.
  - "info": CLAUDE.md §3's `{oid: ...}`/`oid:` escape hatches, surfaced "for visibility,
    not restriction" - not a defect, just something worth a human confirming is
    intentional (round-tripping a define.xml this tool didn't generate) rather than
    something that crept in by accident.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from . import ct, lint_ig, standard_ref
from . import oid as oidmod
from . import tree as treemod
from .linker import LinkError, build_symbol_table, load_tree
from .models import EnumeratedCodeList, WhereAny
from .models.codelist import derive_linked_terms
from .models.common import RefByOid
from .xml_emit import build_odm

_COLLECTION_KINDS = (
    "datasets",
    "codelists",
    "methods",
    "comments",
    "whereclauses",
    "valuelists",
    "analysis_results",
)
_ALL_KINDS = ("study", "standards", "documents", *_COLLECTION_KINDS)

# kinds excluded from the duplicate-name/slug-collision scan: CLAUDE.md §3 explicitly
# allows two def:Standard entries to share a bare Name (different CT vintages or IG
# versions) - the real ambiguity there is caught by standard_lookup_key's qualified key
# at xref-integrity time, not by a same-kind-same-slug scan like this one.
_NAME_SCAN_EXCLUDED = ("study", "standards", "documents")


@dataclass
class LintFinding:
    severity: str  # "error" | "warning" | "info"
    rule: str
    message: str
    path: str | None = None

    def __str__(self) -> str:
        loc = f" ({self.path})" if self.path else ""
        return f"{self.severity}: [{self.rule}] {self.message}{loc}"


LoadedObjects = dict[tuple[str, str], tuple[BaseModel, Path]]


def run_lint(root: Path) -> list[LintFinding]:
    findings: list[LintFinding] = []
    objects = _load_tolerant(root, findings)
    built_oids = _check_xref_and_orphans(root, findings)
    _check_duplicate_names_and_slug_collisions(objects, findings)
    _check_analysis_ct(objects, findings)
    _check_expression_contexts(objects, findings)
    _check_undocumented_methods(objects, findings)
    _check_valuelist_where_shape(objects, findings)
    _check_oid_visibility(objects, findings, built_oids)
    _check_dataset_order(objects, findings)
    _check_spec_rules(objects, findings)
    return findings


def _path_for(root: Path, kind: str, key: str) -> Path:
    spec = treemod.KIND_SPECS[kind]
    return (
        root / spec.filename if spec.singleton else root / spec.subdir / f"{key}.yaml"
    )


def _load_tolerant(root: Path, findings: list[LintFinding]) -> LoadedObjects:
    """Every object that validates against its own model, keyed by (kind, key) - one
    validation failure is reported and skipped, not fatal to the objects around it.
    """
    objects: LoadedObjects = {}
    for kind in _ALL_KINDS:
        for item in treemod.list_items(root, kind):
            key = item["key"]
            path = _path_for(root, kind, key)
            try:
                data = treemod.read_object(root, kind, key)
                model = treemod.validate(kind, data)
            except ValidationError as exc:
                findings.append(LintFinding("error", "schema", str(exc), str(path)))
                continue
            # Deliberately broad: lint reports any one broken file and keeps going.
            except Exception as exc:  # noqa: BLE001
                findings.append(
                    LintFinding("error", "schema", f"failed to load: {exc}", str(path))
                )
                continue
            objects[(kind, key)] = (model, path)
    return objects


def _check_xref_and_orphans(root: Path, findings: list[LintFinding]) -> set[str] | None:
    """Reuses the real build pipeline (linker + xml_emit) rather than re-implementing
    reference resolution - lint and build can never disagree about what resolves. The
    tradeoff: like `build` itself, this stops at the first LinkError (a duplicate name,
    an unresolved reference, an OID collision) rather than collecting every one - a
    genuinely different, harder problem (register()/resolve_ref() raise immediately by
    design) left to a future pass. Everything else this module checks is independent of
    this succeeding, so one unresolved reference doesn't blank out the rest of the report.

    Returns every OID (and def:leaf ID) the built document defines - what a literal
    {oid: ...} reference can point at - or None if the build failed.
    """
    try:
        tree = load_tree(root)
        table = build_symbol_table(tree)
        odm = build_odm(tree, table)
    # ValueError: xml_emit's own refusal (ARM variable names under a literal dataset OID).
    except (LinkError, ValueError) as exc:
        findings.append(LintFinding("error", "xref", str(exc)))
        return None
    _check_as_of(odm, findings)
    # def:WhereClauseDef orphans this also catches ARM's use of one (an
    # arm:AnalysisDataset's where: resolves through the same table.lookup("whereclause",
    # ...) call as a value list entry's does, marking it referenced either way) - so
    # "named where clauses unused across ARM + value lists" falls out of this for free,
    # not as a separate scan.
    for kind, key, path in table.orphans(
        ("codelist", "method", "comment", "whereclause")
    ):
        findings.append(
            LintFinding(
                "warning", "orphan", f"{kind} {key!r} is never referenced", str(path)
            )
        )
    return {el.get(attr) for el in odm.iter() for attr in ("OID", "ID")} - {None}


def _check_as_of(odm, findings: list[LintFinding]) -> None:
    """ODM §3.1. On the built document: CreationDateTime may be filled in by the build."""
    as_of, created = odm.get("AsOfDateTime"), odm.get("CreationDateTime")
    try:
        later = datetime.fromisoformat(as_of) > datetime.fromisoformat(created)
    except (
        TypeError,
        ValueError,
    ):  # one is absent, not a datetime, or has no time zone
        return
    if later:
        findings.append(
            LintFinding(
                "error",
                "as-of-datetime",
                f"odm.as_of_datetime {as_of} is later than the creation date {created} "
                "(ODM §3.1)",
                "study.yaml",
            )
        )


def _slug_for(kind: str, key: str, data: dict) -> str | None:
    """Mirrors linker.py's own key derivation (name-based for most kinds, path-based for
    the "no Name in Define-XML" kinds, dataset+variable for value lists) - the same
    normalisation a real build would apply when registering this object in the symbol
    table. Written independently of defineyaml_editor/usages.py's identical _identity_slug rather
    than importing it, since that one is that module's own private helper.
    """
    if kind in ("methods", "comments", "whereclauses", "analysis_results"):
        return oidmod.path_to_slug(key)
    if kind == "valuelists":
        dataset, variable = data.get("dataset"), data.get("variable")
        return (
            f"{oidmod.slugify(dataset)}.{oidmod.slugify(variable)}"
            if dataset and variable
            else None
        )
    name = data.get("name")
    return oidmod.slugify(name) if name else None


def _check_duplicate_names_and_slug_collisions(
    objects: LoadedObjects, findings: list[LintFinding]
) -> None:
    """Two independent checks sharing one slug computation:
    - same kind, same slug -> "error": build_symbol_table's register() would hard-fail
      on this too (CLAUDE.md's "a collision is a naming problem the humans should fix"),
      surfaced here before a full build is needed to discover it, and every such
      collision is listed in one pass rather than just the first.
    - same slug, different kinds -> "warning": not a build failure (OIDs are
      kind-prefixed, so IG.ADSL and MT.ADSL can't collide), but a name reused across
      kinds reads as confusing in a report or a review, worth a human's attention.
    """
    by_kind_slug: dict[str, dict[str, list[tuple[str, Path]]]] = {}
    by_slug: dict[str, list[tuple[str, str, Path]]] = {}
    codelists_by_name: dict[str, str] = {}  # exact name -> the OID it was filed under
    for (kind, key), (model, path) in objects.items():
        if kind in _NAME_SCAN_EXCLUDED:
            continue
        slug = _slug_for(kind, key, model.model_dump())
        if slug is None:
            continue
        if kind == "codelists":  # names may share a slug if the OIDs differ
            oid_value = model.oid or oidmod.codelist_oid(model.name)
            bucket = codelists_by_name.setdefault(model.name, oid_value)
            by_kind_slug.setdefault(kind, {}).setdefault(bucket, []).append((key, path))
            by_slug.setdefault(slug, []).append((kind, key, path))
            continue
        by_kind_slug.setdefault(kind, {}).setdefault(slug, []).append((key, path))
        by_slug.setdefault(slug, []).append((kind, key, path))

    for kind, slugs in by_kind_slug.items():
        for slug, entries in slugs.items():
            if len(entries) > 1:
                where = ", ".join(str(p) for _, p in entries)
                findings.append(
                    LintFinding(
                        "error",
                        "slug-collision",
                        f"{len(entries)} {kind} objects derive the same OID slug {slug!r}: {where}",
                    )
                )

    for slug, entries in by_slug.items():
        kinds_involved = {k for k, _, _ in entries}
        if len(kinds_involved) > 1:
            where = ", ".join(f"{k} {key!r} ({path})" for k, key, path in entries)
            findings.append(
                LintFinding(
                    "warning",
                    "duplicate-name",
                    f"name {slug!r} is used by more than one object kind: {where}",
                )
            )


def _check_analysis_ct(objects: LoadedObjects, findings: list[LintFinding]) -> None:
    """arm:AnalysisResult's AnalysisReason/AnalysisPurpose are XSD-extensible unions
    (CLAUDE.md §8, "Resolved") - a sponsor value is schema-valid, so this is a warning
    flagging it for a second look, not a hard error.
    """
    for (kind, key), (model, path) in objects.items():
        if kind != "analysis_results":
            continue
        for result in model.results:
            if result.reason not in ct.ANALYSIS_REASON_CT:
                findings.append(
                    LintFinding(
                        "warning",
                        "analysis-ct",
                        f"result {result.name!r}: reason {result.reason!r} is not in the CDISC 2.1 controlled list - confirm this sponsor extension is intentional",
                        str(path),
                    )
                )
            if result.purpose not in ct.ANALYSIS_PURPOSE_CT:
                findings.append(
                    LintFinding(
                        "warning",
                        "analysis-ct",
                        f"result {result.name!r}: purpose {result.purpose!r} is not in the CDISC 2.1 controlled list - confirm this sponsor extension is intentional",
                        str(path),
                    )
                )


def _check_expression_contexts(
    objects: LoadedObjects, findings: list[LintFinding]
) -> None:
    """CLAUDE.md §7.5: 'Declare the permitted set once in study.yaml... and lint every
    context: against it' - applies to both MethodDef.expressions[].context and
    arm:ProgrammingCode's context (AnalysisResult.programming_code.context), the two
    FormalExpression-shaped fields in the model. Opt-in: a study.yaml that hasn't
    declared expression_contexts: at all is a project that hasn't adopted the
    convention yet, not one violating it, so this is silent rather than flagging every
    context ever written.
    """
    study_entry = objects.get(("study", "study"))
    if study_entry is None:
        return
    study_model, _ = study_entry
    allowed = set(study_model.expression_contexts)
    if not allowed:
        return
    for (kind, key), (model, path) in objects.items():
        if kind == "methods":
            for expr in model.expressions:
                if expr.context not in allowed:
                    findings.append(
                        LintFinding(
                            "warning",
                            "expression-context",
                            f"context {expr.context!r} is not declared in study.yaml's expression_contexts:",
                            str(path),
                        )
                    )
        if kind == "analysis_results":
            for result in model.results:
                pc = result.programming_code
                if (
                    pc is not None
                    and pc.context is not None
                    and pc.context not in allowed
                ):
                    findings.append(
                        LintFinding(
                            "warning",
                            "expression-context",
                            f"result {result.name!r}: programming_code context {pc.context!r} is not declared in study.yaml's expression_contexts:",
                            str(path),
                        )
                    )


def _check_undocumented_methods(
    objects: LoadedObjects, findings: list[LintFinding]
) -> None:
    """MethodDef "Must contain the child Description" (§5.3.14). The model only requires
    description: beside expressions:, so a method without either still loads.
    """
    for (kind, key), (model, path) in objects.items():
        if kind != "methods":
            continue
        if not (model.description or "").strip():
            findings.append(
                LintFinding(
                    "error",
                    "undocumented-method",
                    f"method {key!r} has no description: - MethodDef must contain one (§5.3.14)",
                    str(path),
                )
            )


def _where_shape(where) -> str:
    if hasattr(where, "any"):  # where: {any: [...]} - each branch has its own shape
        return "any"
    return "inline" if isinstance(where, list) else "named"


def _check_valuelist_where_shape(
    objects: LoadedObjects, findings: list[LintFinding]
) -> None:
    """Not a Define-XML rule - a project-consistency smell. A value list's entries each
    pick their where: independently (a named reference, string/{oid: ...}, or an inline
    condition list), and either is always valid, but a value list that mixes the two
    styles across its own entries reads as if it grew ad hoc rather than by one
    consistent authoring convention, which is worth a second look.
    """
    for (kind, key), (model, path) in objects.items():
        if kind != "valuelists":
            continue
        shapes = {_where_shape(e.where) for e in model.entries if e.where} - {"any"}
        if len(shapes) > 1:
            findings.append(
                LintFinding(
                    "warning",
                    "valuelist-where-shape",
                    f"value list {key!r} mixes named where: references and inline condition lists across its entries",
                    str(path),
                )
            )


def _check_oid_visibility(
    objects: LoadedObjects,
    findings: list[LintFinding],
    built_oids: set[str] | None,
) -> None:
    """CLAUDE.md §3: both the `oid:` override and the `{oid: ...}` reference-side escape
    hatch exist for round-tripping a define.xml this tool didn't generate - legitimate,
    but 'define lint reports overrides so they stay visible rather than accumulating
    silently.' This walks every loaded object's full field tree (not just the fields
    this module happens to know about), so a new model growing an oid: or a Ref-typed
    field is covered automatically, without lint needing to be told about it.

    A literal reference to an OID the built document doesn't define is an error: it
    emits a dangling Def/Ref (§3.5). With no build (built_oids None) none can be judged.
    """
    for (kind, key), (model, path) in objects.items():
        _walk_for_oid_visibility(model, f"{kind}/{key}", path, findings, built_oids)


def _walk_for_oid_visibility(
    obj,
    location: str,
    path: Path,
    findings: list[LintFinding],
    built_oids: set[str] | None,
) -> None:
    if isinstance(obj, RefByOid):
        if built_oids is not None and obj.oid not in built_oids:
            findings.append(
                LintFinding(
                    "error",
                    "unresolved-oid-ref",
                    f"{location} references {{oid: {obj.oid}}}, which no object in the tree defines",
                    str(path),
                )
            )
            return
        findings.append(
            LintFinding(
                "info",
                "literal-oid-ref",
                f"{location} references {{oid: {obj.oid}}} directly, bypassing the symbol table - confirm this is round-tripping an OID this tool didn't derive, not something that could be a normal name reference",
                str(path),
            )
        )
        return
    if isinstance(obj, BaseModel):
        for field_name, field_info in obj.__class__.model_fields.items():
            value = getattr(obj, field_name)
            if (
                field_name == "oid"
                and value is not None
                and not field_info.is_required()
            ):
                findings.append(
                    LintFinding(
                        "info",
                        "oid-override",
                        f"{location}.oid = {value!r} is an explicit OID override - confirm it's intentional (round-tripping an existing define.xml's OIDs), not left over from an import",
                        str(path),
                    )
                )
            _walk_for_oid_visibility(
                value, f"{location}.{field_name}", path, findings, built_oids
            )
        return
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            _walk_for_oid_visibility(
                item, f"{location}[{i}]", path, findings, built_oids
            )
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk_for_oid_visibility(v, f"{location}.{k}", path, findings, built_oids)


def _check_dataset_order(objects: LoadedObjects, findings: list[LintFinding]) -> None:
    """study.yaml's dataset_order: names datasets by Dataset.name:, not by file key -
    a rename that doesn't update dataset_order: (or a plain typo) leaves a stale entry
    that _ordered_datasets() (linker.py) silently drops rather than erroring on, since
    the loader has no reporting channel of its own. This is where that gets surfaced.
    """
    study_entry = objects.get(("study", "study"))
    if study_entry is None:
        return
    study_model, path = study_entry
    if not study_model.dataset_order:
        return
    real_names = {
        model.name
        for (kind, _key), (model, _path) in objects.items()
        if kind == "datasets"
    }
    for name in study_model.dataset_order:
        if name not in real_names:
            findings.append(
                LintFinding(
                    "error",
                    "dataset-order",
                    f"dataset_order: names {name!r}, which doesn't match any dataset's name: - a stale entry from a rename, or a typo",
                    str(path),
                )
            )


# ---------------------------------------------------------------------------
# Define-XML 2.1 business rules (spec PDF section numbers). The XSD accepts every
# violation below, or (the XSD-value ones) lint would otherwise accept what the XSD
# rejects. Severity: "error" where the spec says must/shall/required, "warning" where
# it says should, or the rule applies only when odm.context is Submission (§4.9).
# Sources per rule: define-xml/DEFINEXML.md §3.
# ---------------------------------------------------------------------------


@dataclass
class _Ctx:
    submission: bool
    standards: list  # StandardDef
    acrf: set[str]  # slugs/OIDs of documents.yaml annotated_crf entries
    datasets: dict[str, object]  # dataset name (slug) -> Dataset
    valuelists: list  # ValueListDef
    items: dict[str, object]  # DS.VAR[.ENTRY] slug, or ItemDef OID -> Variable
    whereclauses: dict[str, object]  # path slug, or OID -> WhereClauseDef
    codelists: dict[str, object]  # name slug, or OID -> codelist
    findings: list[LintFinding]

    def add(self, severity: str, rule: str, message: str, path: Path) -> None:
        self.findings.append(LintFinding(severity, rule, message, str(path)))


def _std_family(name: str) -> str | None:
    upper = name.upper()
    for prefix, family in (("SDTMIG", "SDTM"), ("SENDIG", "SEND"), ("ADAMIG", "ADAM")):
        if upper.startswith(prefix):
            return family
    return None


def _resolve_standard(ctx: _Ctx, ref):
    """The StandardDef a standard: reference names, or None (unresolvable is xref's job)."""
    if ref is None:
        return None
    if isinstance(ref, RefByOid):
        found = [
            s
            for s in ctx.standards
            if ref.oid == (s.oid or oidmod.standard_oid(s.name))
        ]
    else:
        found = standard_ref.matching(ctx.standards, ref)
    return found[0] if len(found) == 1 else None


def _dataset_family(ctx: _Ctx, ds) -> str | None:
    """SDTM / SEND / ADAM for a dataset: from its IG standard: (None for another IG,
    e.g. BIMO), else from purpose: (an Analysis dataset is ADaM; a Tabulation one is
    SEND only if the tree has SENDIG and no SDTMIG), else None."""
    std = _resolve_standard(ctx, ds.standard)
    if std is not None and std.type == "IG":
        return _std_family(std.name)
    if ds.purpose == "Analysis":
        return "ADAM"
    families = {_std_family(s.name) for s in ctx.standards} - {None}
    if "SEND" in families and "SDTM" not in families:
        return "SEND"
    if "SDTM" in families:
        return "SDTM"
    return None


def _slug(name: str) -> str:
    """oid.slugify, but "" for a name with nothing sluggable instead of a ValueError."""
    try:
        return oidmod.slugify(name)
    except ValueError:
        return ""


def _item_key(ref: str) -> str:
    return ".".join(_slug(part) for part in ref.split("."))


def _index_items(objects: LoadedObjects) -> dict[str, object]:
    """Every ItemDef of the tree, by DS.VAR[.ENTRY] slug and by its OID."""
    items: dict[str, object] = {}
    for (kind, _key), (model, _path) in objects.items():
        if kind == "datasets":
            for var in model.variables:
                if var.same_as is not None:
                    continue
                key = _item_key(f"{model.name}.{var.name}")
                items[key] = items[var.oid or f"IT.{key}"] = var
        elif kind == "valuelists":
            for entry in model.entries:
                if entry.item.same_as is not None:
                    continue
                key = _item_key(f"{model.dataset}.{model.variable}.{entry.name}")
                items[key] = items[entry.item.oid or f"IT.{key}"] = entry.item
    return items


def _index_whereclauses(objects: LoadedObjects) -> dict[str, object]:
    index: dict[str, object] = {}
    for (kind, key), (model, _path) in objects.items():
        if kind == "whereclauses":
            slug = oidmod.path_to_slug(key)
            index[slug] = index[model.oid or f"WC.{slug}"] = model
    return index


def _index_codelists(objects: LoadedObjects) -> dict[str, object]:
    index: dict[str, object] = {}
    for (kind, _key), (model, _path) in objects.items():
        if kind == "codelists":
            slug = _slug(model.name)
            index[slug] = index[model.oid or f"CL.{slug}"] = model
    return index


def _codes(ctx: _Ctx, cl) -> list[str]:
    """An enumerated codelist's coded values; a linked one's are its source's decodes."""
    if not isinstance(cl, EnumeratedCodeList):
        return []
    if cl.linked_to is None:
        return [t.code for t in cl.terms]
    source = ctx.codelists.get(_slug(cl.linked_to))
    if not isinstance(source, EnumeratedCodeList):
        return []
    return [t.code for t in derive_linked_terms(source)]


def _target(ctx: _Ctx, var):
    """The variable whose ItemDef a same_as: variable reuses (itself otherwise)."""
    ref = var.same_as
    if ref is None:
        return var
    key = ref.oid if isinstance(ref, RefByOid) else _item_key(ref)
    return ctx.items.get(key)


def _ref_key(ref) -> str:
    return ref.oid if isinstance(ref, RefByOid) else oidmod.slugify(ref)


def _check_spec_rules(objects: LoadedObjects, findings: list[LintFinding]) -> None:
    study = objects.get(("study", "study"))
    standards = objects.get(("standards", "standards"))
    documents = objects.get(("documents", "documents"))
    ctx = _Ctx(
        submission=study is None or study[0].odm.context == "Submission",
        standards=list(standards[0].standards) if standards else [],
        acrf=set(),
        datasets={
            oidmod.slugify(m.name): m
            for (k, _), (m, _) in objects.items()
            if k == "datasets"
        },
        valuelists=[m for (k, _), (m, _) in objects.items() if k == "valuelists"],
        items=_index_items(objects),
        whereclauses=_index_whereclauses(objects),
        codelists=_index_codelists(objects),
        findings=findings,
    )
    if documents:
        doc_model = documents[0]
        ctx.acrf = {_ref_key(r) for r in doc_model.annotated_crf}
        # An {oid: LF.X} reference and a name reference to the same document both match.
        by_name = {oidmod.slugify(d.name): d for d in doc_model.documents}
        for key in list(ctx.acrf):
            doc = by_name.get(key)
            if doc is not None:
                ctx.acrf.add(doc.oid or oidmod.leaf_document_oid(doc.name))
    if study is not None:
        _rules_study(ctx, *study)
    if standards is not None:
        _rules_standards(ctx, *standards)
    if documents is not None:
        _rules_documents(ctx, *documents)
    for (kind, _key), (model, path) in objects.items():
        if kind == "datasets":
            _rules_dataset(ctx, model, path)
        elif kind == "valuelists":
            _rules_valuelist(ctx, model, path)
        elif kind == "codelists":
            _rules_codelist(ctx, model, path)
        elif kind == "methods":
            _rules_method(ctx, model, path)
        elif kind == "comments":
            _rules_comment(ctx, model, path)
        elif kind == "whereclauses":
            _check_conditions(ctx, model.conditions, f"where clause {_key!r}", path)
        elif kind == "analysis_results":
            _rules_analysis(ctx, model, path)


def _rules_study(ctx: _Ctx, study, path: Path) -> None:
    if not re.fullmatch(r"2\.1\.\d+", study.metadata_version.define_version):
        ctx.add(
            "error",
            "define-version",
            f"metadata_version.define_version {study.metadata_version.define_version!r} "
            "must be 2.1.n (§5.3.5)",
            path,
        )
    language = study.odm.language
    if ctx.submission and language.lower().split("-")[0] != "en":
        ctx.add(
            "warning",
            "submission-language",
            f"odm.language is {language!r} - FDA submissions must be in English "
            "(§5.3.9.1.1)",
            path,
        )
    if not (study.study.description or "").strip():
        ctx.add(
            "warning",
            "study-description",
            "study.description is empty - StudyDescription is required (§5.3.4.3)",
            path,
        )
    if ctx.submission and not ctx.standards:
        ctx.add(
            "warning",
            "submission-standards",
            "no standards in standards.yaml - def:Standards is required when "
            "odm.context is Submission (§5.3.6)",
            path,
        )


def _rules_standards(ctx: _Ctx, model, path: Path) -> None:
    for std in model.standards:
        if std.name not in ct.STANDARD_NAMES:
            ctx.add(
                "error",
                "standard-name",
                f"standard {std.name!r} is not a def:Standard Name the XSD allows: "
                f"{', '.join(ct.STANDARD_NAMES)}",
                path,
            )
        if std.publishing_set and std.publishing_set not in ct.STANDARD_PUBLISHING_SETS:
            ctx.add(
                "error",
                "standard-publishing-set",
                f"standard {std.name} {std.version}: publishing_set {std.publishing_set!r} "
                f"is not one of {', '.join(ct.STANDARD_PUBLISHING_SETS)} (XSD)",
                path,
            )
        if std.type == "CT" and not std.publishing_set:
            ctx.add(
                "error",
                "standard-publishing-set",
                f"standard {std.name} {std.version}: a CT standard needs publishing_set: (§5.3.6.1)",
                path,
            )
        if std.type != "CT" and std.publishing_set:
            ctx.add(
                "error",
                "standard-publishing-set",
                f"standard {std.name} {std.version}: publishing_set: applies only to "
                "Type CT (§5.3.6.1)",
                path,
            )


_NCNAME = re.compile(r"[^\W\d][\w.-]*")  # xs:ID
_PREDECESSOR = re.compile(  # DATASET.VARIABLE, optionally "where QNAM=..." (§4.3.3.4)
    r"[A-Za-z_]\w*\.[A-Za-z_]\w*(\s+where\s+\S.*)?", re.IGNORECASE | re.DOTALL
)


def _rules_documents(ctx: _Ctx, model, path: Path) -> None:
    for doc in model.documents:
        if doc.oid is not None and not _NCNAME.fullmatch(doc.oid):
            ctx.add(
                "error",
                "leaf-oid",
                f"document {doc.name!r}: oid {doc.oid!r} is not an XML NCName, which "
                "def:leaf ID requires (XSD)",
                path,
            )


def _sas_name(ctx: _Ctx, value: str | None, key: str, where: str, path: Path) -> None:
    if value is not None and not ct.is_sas_name(value):
        ctx.add(
            "error",
            "sas-name",
            f"{where}: {key} {value!r} must be 1-8 letters, digits or underscores, "
            "not starting with a digit (XSD sasName)",
            path,
        )


def _codelist_use(
    ctx: _Ctx, var, name: str, family: str | None, where: str, path: Path
) -> None:
    """A variable and its codelist: same DataType (ODM §3.1.1.3.6.5), test codes."""
    if var.codelist is None:
        return
    cl = ctx.codelists.get(_ref_key(var.codelist))
    if cl is None:
        return
    var_type = "text" if var.type == "string" else var.type
    if var_type in ("text", "integer", "float") and var_type != cl.type:
        ctx.add(
            "error",
            "codelist-type",
            f"{where}: type {var.type} but codelist {cl.name} has type {cl.type} - they "
            "must be the same (ODM §3.1.1.3.6.5)",
            path,
        )
    lint_ig.check_test_codes(
        lambda *a: ctx.add(*a, path), family, name, cl.name, _codes(ctx, cl)
    )


def _type_rules(ctx: _Ctx, var, where: str, path: Path) -> None:
    """ItemDef DataType, Length, SignificantDigits, codelist (§4.3.1, §4.4, §5.3.12)."""
    if var.type not in ct.DEFINE_DATA_TYPES:
        ctx.add(
            "warning",
            "data-type",
            f"{where}: type {var.type!r} is ODM-valid but not a Define-XML 2.1 data type (§4.3.1)",
            path,
        )
    _sas_name(ctx, var.sas_field_name, "sas_field_name:", where, path)
    if var.length is not None and var.length < 1:
        ctx.add("error", "length", f"{where}: length: must be at least 1 (XSD)", path)
    if var.significant_digits is not None and var.significant_digits < 0:
        ctx.add(
            "error",
            "significant-digits",
            f"{where}: significant_digits: cannot be negative (XSD)",
            path,
        )
    sized = var.type in ("text", "integer", "float")
    if sized and var.length is None:
        ctx.add(
            "error",
            "length",
            f"{where}: type {var.type} requires length: (§5.3.12)",
            path,
        )
    if not sized and var.length is not None:
        ctx.add(
            "warning",
            "length",
            f"{where}: length: should be given only for text, integer or float (§5.3.12)",
            path,
        )
    if var.type == "float" and var.significant_digits is None:
        ctx.add(
            "error",
            "significant-digits",
            f"{where}: type float requires significant_digits: (§5.3.12)",
            path,
        )
    if var.codelist is not None and var.type in (
        "date",
        "time",
        "datetime",
        "partialDate",
        "partialTime",
        "partialDatetime",
        "incompleteDatetime",
        "durationDatetime",
        "intervalDatetime",
    ):
        ctx.add(
            "error",
            "date-codelist",
            f"{where}: a {var.type} variable cannot have a codelist (§4.4)",
            path,
        )


def _origin_rules(
    ctx: _Ctx,
    var,
    family: str | None,
    where: str,
    path: Path,
    *,
    legacy: bool = False,
) -> None:
    """def:Origin Type/Source by standard (§4.3.2.1-3), Derived needs a method
    (§5.3.12.3), Predecessor names its source, Collected cites the aCRF (§5.3.7.1.1).
    legacy: a variable of a non-standard analysis dataset (§4.3.2.2)."""
    origins = var.origins()
    if any(o.type == "Derived" for o in origins) and var.method is None:
        ctx.add(
            "error",
            "derived-method",
            f"{where}: a Derived origin requires method: (§5.3.9.2 MethodOID)",
            path,
        )
    for o in origins:
        if o.type == "Predecessor":
            if not o.source:
                ctx.add(
                    "error",
                    "predecessor-source",
                    f"{where}: a Predecessor origin names the copied DATASET.VARIABLE in source: (§4.3.2.2)",
                    path,
                )
            elif not _PREDECESSOR.fullmatch(o.source.strip()):
                ctx.add(
                    "warning",
                    "predecessor-format",
                    f"{where}: Predecessor source: {o.source!r} is not DATASET.VARIABLE "
                    '(or SUPPxx.QVAL where QNAM="...") (§4.3.2.2)',
                    path,
                )
            if o.data_source is not None:
                ctx.add(
                    "warning",
                    "origin-source",
                    f"{where}: a Predecessor origin doesn't use data_source: (§4.3.2.1-2)",
                    path,
                )
        elif family in ("SDTM", "ADAM") and o.data_source is None:
            ctx.add(
                "warning" if legacy else "error",
                "origin-source",
                f"{where}: {family} needs data_source: on a {o.type} origin (§4.3.2.1-2)",
                path,
            )
        if family == "ADAM" and o.type in ("Collected", "Protocol"):
            ctx.add(
                "warning",
                "origin-type",
                f"{where}: origin type {o.type} is generally not used for ADaM (§4.3.2.2)",
                path,
            )
            if o.data_source not in (None, "Sponsor"):
                ctx.add(
                    "warning",
                    "origin-source",
                    f"{where}: ADaM origins have data_source: Sponsor (§4.3.2.2)",
                    path,
                )
        if family == "SEND" and o.data_source is not None:
            ctx.add(
                "warning",
                "origin-source",
                f"{where}: SEND origins don't use data_source: (§4.3.2.3)",
                path,
            )
        if family in ("SDTM", "ADAM") and o.type == "Not Available":
            ctx.add(
                "error",
                "origin-type",
                f"{where}: origin type Not Available is not valid for {family} (§4.3.2.1-2)",
                path,
            )
        if (
            family == "ADAM"
            and o.type in ("Derived", "Assigned")
            and o.data_source not in (None, "Sponsor")
        ):
            ctx.add(
                "error",
                "origin-source",
                f"{where}: ADaM {o.type} origins have data_source: Sponsor (§4.3.2.2)",
                path,
            )
        if family == "SDTM" and o.data_source is not None:
            allowed = {
                "Collected": {"Subject", "Investigator", "Vendor"},
                "Derived": {"Vendor", "Sponsor"},
                "Assigned": {"Vendor", "Sponsor"},
                "Protocol": {"Sponsor"},
            }.get(o.type)
            if allowed is not None and o.data_source not in allowed:
                ctx.add(
                    "error",
                    "origin-source",
                    f"{where}: SDTM {o.type} with data_source {o.data_source} is not a "
                    "valid combination (§4.3.2.1)",
                    path,
                )
        if o.type == "Collected" and o.data_source in ("Investigator", "Subject"):
            refs = o.document_refs()
            if not any(r.all_page_refs() for r in refs):
                ctx.add(
                    "warning",
                    "collected-origin-page-ref",
                    f"{where}: a Collected / {o.data_source} origin cites no CRF page - "
                    "needs document: with pages: (def:PDFPageRef, §5.3.7.1.1)",
                    path,
                )
            if ctx.acrf and refs and not any(_ref_key(r.ref) in ctx.acrf for r in refs):
                ctx.add(
                    "warning",
                    "collected-origin-acrf",
                    f"{where}: a Collected / {o.data_source} origin should point to the "
                    "annotated CRF (documents.yaml annotated_crf:, §5.3.12.3)",
                    path,
                )
        if o.document is None and (o.pages is not None or o.pages_title is not None):
            ctx.add(
                "warning",
                "pages-without-document",
                f"{where}: pages:/pages_title: without document: are not emitted",
                path,
            )


def _rules_dataset(ctx: _Ctx, ds, path: Path) -> None:
    family = _dataset_family(ctx, ds)
    name = ds.name
    std = _resolve_standard(ctx, ds.standard)
    # §5.3.11 def:StandardOID / def:IsNonStandard
    described = (
        family is not None or ds.purpose == "Tabulation" or ds.standard is not None
    )
    # With no standards at all, submission-standards covers it.
    if described and ctx.standards:
        if ds.standard is None and not ds.is_non_standard:
            ctx.add(
                "error",
                "dataset-standard",
                f"dataset {name}: needs standard: or is_non_standard: true (§5.3.11)",
                path,
            )
        if ds.standard is not None and ds.is_non_standard:
            ctx.add(
                "warning",
                "dataset-standard",
                f"dataset {name}: is_non_standard should not be set with standard: (§5.3.11)",
                path,
            )
    if std is not None and std.type != "IG":
        ctx.add(
            "error",
            "dataset-standard",
            f"dataset {name}: standard: must be a Type IG standard (§5.3.11)",
            path,
        )
    # §5.3.11.2 def:Class
    if ds.cls and ds.cls not in ct.ITEM_GROUP_CLASSES:
        ctx.add(
            "error",
            "class-name",
            f"dataset {name}: class {ds.cls!r} is not a def:Class Name the XSD allows",
            path,
        )
    if family == "ADAM" and ds.is_non_standard and ds.cls:
        ctx.add(
            "warning",
            "dataset-class",
            f"dataset {name}: a non-standard ADaM dataset should have no class: (§5.3.11.2)",
            path,
        )
    if (
        family is not None
        and not ds.cls
        and not (family == "ADAM" and ds.is_non_standard)
    ):
        ctx.add(
            "error",
            "dataset-class",
            f"dataset {name}: class: is required for an {family} dataset (§5.3.11.2)",
            path,
        )
    # §5.3.11 Domain, Purpose, Repeating
    if family == "ADAM" and ds.domain is not None:
        ctx.add(
            "warning",
            "dataset-domain",
            f"dataset {name}: domain: is not applicable to ADaM (§5.3.11)",
            path,
        )
    if (
        family in ("SDTM", "SEND")
        and ds.domain is None
        and name.upper() not in ("RELREC", "POOLDEF")
    ):
        ctx.add(
            "error",
            "dataset-domain",
            f"dataset {name}: domain: is required for {family} (§5.3.11)",
            path,
        )
    expected_purpose = {
        "SDTM": "Tabulation",
        "SEND": "Tabulation",
        "ADAM": "Analysis",
    }.get(family)
    if expected_purpose and ds.purpose != expected_purpose:
        ctx.add(
            "error",
            "dataset-purpose",
            f"dataset {name}: purpose: {expected_purpose} for {family} (§5.3.11)",
            path,
        )
    if ds.is_reference_data and ds.repeating:
        ctx.add(
            "error",
            "reference-repeating",
            f"dataset {name}: is_reference_data needs repeating: false (§5.3.11)",
            path,
        )
    if ds.has_no_data and ds.comment is None:
        ctx.add(
            "error",
            "has-no-data-comment",
            f"dataset {name}: has_no_data needs comment: (§5.3.11 def:CommentOID)",
            path,
        )
    if not ds.label.strip():
        ctx.add("warning", "label", f"dataset {name}: label: is empty (§5.3.9.1)", path)
    if not ds.structure.strip():
        ctx.add(
            "warning",
            "structure",
            f"dataset {name}: structure: is empty - def:Structure is required (§5.3.11)",
            path,
        )
    _sas_name(ctx, ds.sas_dataset_name, "sas_dataset_name:", f"dataset {name}", path)
    if (ds.sas_dataset_name or name) != (ds.sas_dataset_name or name).upper():
        ctx.add(
            "warning",
            "sas-dataset-name",
            f"dataset {name}: SASDatasetName should be upper case (§5.3.11)",
            path,
        )
    _domain_rules(ctx, ds, family, path)
    variable_names = {v.name for v in ds.variables}
    for key in ds.keys:
        if key not in variable_names:
            ctx.add(
                "error",
                "keys",
                f"dataset {name}: keys: names {key!r}, which is not one of its variables",
                path,
            )
    if ctx.submission:
        if not ds.keys:
            ctx.add(
                "warning",
                "submission-keys",
                f"dataset {name}: no keys: - a key is required in a submission (§5.3.9.2)",
                path,
            )
        if ds.leaf is None and not ds.has_no_data:
            ctx.add(
                "warning",
                "submission-leaf",
                f"dataset {name}: no leaf: - required in a submission unless has_no_data (§4.9)",
                path,
            )
    _ig_rules(ctx, ds, family, path)
    for var in ds.variables:
        where = f"{name}.{var.name}"
        _item_ref_rules(ctx, var, family, where, path)
        if var.same_as is not None:
            # An alias ItemRef: its ItemDef is the target's, but MethodOID is its own.
            target = _target(ctx, var)
            if (
                target is not None
                and var.method is None
                and any(o.type == "Derived" for o in target.origins())
            ):
                ctx.add(
                    "error",
                    "derived-method",
                    f"{where}: same_as: a Derived variable still requires method: (§5.3.12.3)",
                    path,
                )
            continue
        if not var.label.strip():
            ctx.add("warning", "label", f"{where}: label: is empty (§5.3.9.1)", path)
        _type_rules(ctx, var, where, path)
        _codelist_use(ctx, var, var.name, family, where, path)
        legacy = family == "ADAM" and ds.is_non_standard
        _origin_rules(ctx, var, family, where, path, legacy=legacy)
        if ctx.submission and not var.origins() and var.valuelist is None:
            ctx.add(
                "warning",
                "submission-origin",
                f"{where}: no origin: - required for every variable in a submission (§5.3.12.3)",
                path,
            )


def _resolved_items(ctx: _Ctx, ds) -> lint_ig.Items:
    pairs = ((v.name, _target(ctx, v)) for v in ds.variables)
    return [(name, item) for name, item in pairs if item is not None]


def _ig_rules(ctx: _Ctx, ds, family: str | None, path: Path) -> None:
    """The implementation guides' own rules (lint_ig)."""

    def add(severity: str, rule: str, message: str) -> None:
        ctx.add(severity, rule, message, path)

    items = _resolved_items(ctx, ds)
    lint_ig.check_items(add, ds, family, items)
    if family == "ADAM":
        adsl = ctx.datasets.get("ADSL")
        reference = None if adsl in (None, ds) else dict(_resolved_items(ctx, adsl))
        lint_ig.check_adam(add, ds, items, reference)


def _item_ref_rules(ctx: _Ctx, var, family: str | None, where: str, path: Path) -> None:
    """ItemRef attributes, for variables and value-level entries (§5.3.9.2)."""
    if var.has_no_data and var.comment is None:
        ctx.add(
            "warning",
            "has-no-data-comment",
            f"{where}: has_no_data should have comment: explaining why, if it was planned (§5.3.9.2)",
            path,
        )
    if family != "ADAM":
        return
    if var.is_non_standard:
        ctx.add(
            "error",
            "adam-variable-non-standard",
            f"{where}: is_non_standard has no meaning for ADaM variables (§5.3.9.2)",
            path,
        )
    if var.role:
        ctx.add(
            "warning",
            "adam-role",
            f"{where}: role: is not applicable to ADaM (§5.3.9.2)",
            path,
        )


def _domain_rules(ctx: _Ctx, ds, family: str | None, path: Path) -> None:
    """Supplemental qualifiers and split datasets: DomainDescription Alias (§5.3.11.1),
    parent Domain (§5.3.11), QVAL value list (§5.3.9)."""
    if family not in ("SDTM", "SEND"):
        return
    name = ds.name.upper()
    supp = name.startswith("SUPP")
    split = (
        family == "SDTM"
        and not supp
        and ds.domain is not None
        and ds.domain.upper() != name
        and name not in ("RELREC", "POOLDEF")
    )
    required = split or (supp and (family == "SDTM" or ctx.submission))
    if required and not any(a.context == "DomainDescription" for a in ds.aliases):
        what = "supplemental qualifiers" if supp else "split"
        ctx.add(
            "warning",
            "supp-alias",
            f"dataset {ds.name}: a {what} dataset needs an Alias with context: "
            "DomainDescription (§5.3.11.1)",
            path,
        )
    if not supp:
        return
    if ds.domain is not None:
        parent = ctx.datasets.get(_slug(name[4:]))
        if parent is not None:
            matches = ds.domain.upper() == (parent.domain or parent.name).upper()
        else:  # parent not in the tree; a split parent's suffix may follow the domain
            matches = name[4:].startswith(ds.domain.upper())
        if not matches:
            ctx.add(
                "error",
                "supp-domain",
                f"dataset {ds.name}: domain: {ds.domain} must be the parent dataset's (§5.3.11)",
                path,
            )
    has_qval = any(
        _slug(vl.dataset) == _slug(ds.name) and _slug(vl.variable) == "QVAL"
        for vl in ctx.valuelists
    ) or any(v.name == "QVAL" and v.valuelist is not None for v in ds.variables)
    if family == "SDTM" and not has_qval:
        ctx.add(
            "error",
            "supp-valuelist",
            f"dataset {ds.name}: needs a value list describing QVAL (§5.3.9)",
            path,
        )


def _check_conditions(ctx: _Ctx, conditions, where: str, path: Path) -> None:
    """RangeChecks and CheckValues the XSD requires (§5.3.10)."""
    if not conditions:
        ctx.add(
            "error",
            "where-clause-empty",
            f"{where}: has no conditions (§5.3.10.1)",
            path,
        )
    for check in conditions:
        if not check.values:
            ctx.add(
                "error",
                "where-clause-empty",
                f"{where}: a condition has no values (§5.3.10.2)",
                path,
            )


def _shared_with(ctx: _Ctx, dataset: str, ref: str) -> bool:
    """Whether `dataset` lists (same_as:) the ItemDef another's variable `ref` names."""
    ds = ctx.datasets.get(dataset)
    target = ctx.items.get(_item_key(ref))
    return ds is not None and any(
        v.same_as is not None and _target(ctx, v) is target is not None
        for v in ds.variables
    )


_SUBJECT_KEYS = {"STUDYID", "SITEID", "SUBJID", "USUBJID"}


def _check_where_join(
    ctx: _Ctx, ref, current: str, comment, where: str, path: Path, *, value_level: bool
) -> None:
    """A where clause on another dataset only needs the join documented (§4.5.1). One
    spanning several datasets without comment: already fails the build. For value-level
    metadata the other dataset must be subject-level: its keys: end at the subject."""
    if isinstance(ref, list):
        conditions = ref
    else:
        key = ref.oid if isinstance(ref, RefByOid) else oidmod.path_to_slug(ref)
        named = ctx.whereclauses.get(key)
        if named is None:
            return
        conditions, comment = named.conditions, named.comment
    datasets = {
        _slug(c.variable.split(".")[0])
        for c in conditions
        if isinstance(c.variable, str) and not _shared_with(ctx, current, c.variable)
    }
    for name in sorted(datasets - {current}) if value_level else ():
        ds = ctx.datasets.get(name)
        deeper = [k for k in ds.keys if _slug(k) not in _SUBJECT_KEYS] if ds else []
        if deeper:
            ctx.add(
                "warning",
                "where-subject-level",
                f"{where}: the where clause tests {ds.name}, which has several records "
                f"per subject (key {deeper[0]}) - only this dataset or a subject-level "
                "one can be tested (§4.5.1)",
                path,
            )
    if comment is None and len(datasets) == 1 and current not in datasets:
        ctx.add(
            "warning",
            "where-join",
            f"{where}: the where clause tests only another dataset "
            f"({datasets.pop()}) - a comment: should document the join (§4.5.1)",
            path,
        )


def _rules_valuelist(ctx: _Ctx, vl, path: Path) -> None:
    ds = ctx.datasets.get(oidmod.slugify(vl.dataset))
    family = _dataset_family(ctx, ds) if ds is not None else None
    parent = (
        next((v for v in ds.variables if v.name == vl.variable), None) if ds else None
    )
    if parent is not None:
        parent = _target(ctx, parent)
    if not vl.entries:
        ctx.add(
            "error",
            "empty-valuelist",
            f"value list {vl.dataset}.{vl.variable} has no entries (XSD: ItemRef)",
            path,
        )
    supp = family == "SDTM" and vl.dataset.upper().startswith("SUPP")
    for entry in vl.entries:
        where = f"{vl.dataset}.{vl.variable}.{entry.name}"
        item = entry.item
        if item.same_as is None:
            _type_rules(ctx, item, where, path)
            _codelist_use(ctx, item, vl.variable, family, where, path)
            _origin_rules(
                ctx,
                item,
                family,
                where,
                path,
                legacy=family == "ADAM" and ds is not None and ds.is_non_standard,
            )
        _item_ref_rules(ctx, entry.item, family, where, path)
        if supp and entry.item.is_non_standard:
            ctx.add(
                "warning",
                "supp-value-non-standard",
                f"{where}: is_non_standard is not used on SUPPQUAL value-level metadata (§5.3.9.2)",
                path,
            )
        if (
            item.same_as is None
            and (supp or item.is_non_standard)
            and not item.label.strip()
        ):
            ctx.add("warning", "label", f"{where}: label: is empty (§5.3.9.1)", path)
        if supp and item.same_as is None:  # the label is QLABEL
            lint_ig.check_label(
                lambda *a: ctx.add(*a, path), where, item.label, "SDTMIG §4.5.3.1"
            )
        branches = (
            entry.where.any if isinstance(entry.where, WhereAny) else [entry.where]
        )
        for branch in branches:
            if branch is None or isinstance(branch, list):
                if not branch:
                    ctx.add(
                        "error",
                        "valuelist-where",
                        f"{where}: every value needs a where clause (§5.3.9.2.1)",
                        path,
                    )
                    continue
                _check_conditions(ctx, branch, where, path)
            _check_where_join(
                ctx,
                branch,
                _slug(vl.dataset),
                entry.comment,
                where,
                path,
                value_level=True,
            )
        if (
            parent is not None
            and parent.length is not None
            and entry.item.length is not None
            and entry.item.length > parent.length
        ):
            ctx.add(
                "error",
                "valuelist-length",
                f"{where}: length {entry.item.length} exceeds {vl.variable}'s {parent.length} (§5.3.12)",
                path,
            )
    if parent is None:
        return
    targets = [_target(ctx, e.item) for e in vl.entries]
    all_vlm = bool(targets) and all(t is not None and t.origins() for t in targets)
    if parent.origins() and all_vlm:
        ctx.add(
            "warning",
            "valuelist-origin",
            f"{vl.dataset}.{vl.variable}: every value has an origin, so the variable "
            "should have none (§5.3.12.3)",
            path,
        )
    if ctx.submission and not parent.origins() and not all_vlm:
        ctx.add(
            "warning",
            "submission-origin",
            f"{vl.dataset}.{vl.variable}: neither the variable nor every value has an "
            "origin - required in a submission (§5.3.12.3)",
            path,
        )


def _rules_codelist(ctx: _Ctx, cl, path: Path) -> None:
    std = _resolve_standard(ctx, cl.standard)
    if std is not None and std.type != "CT":
        ctx.add(
            "error",
            "codelist-standard",
            f"codelist {cl.name}: standard: must be a Type CT standard (§5.3.13)",
            path,
        )
    if (
        cl.type == "text"
        and cl.sas_format_name
        and not cl.sas_format_name.startswith("$")
    ):
        ctx.add(
            "error",
            "sas-format-name",
            f"codelist {cl.name}: a text codelist's sas_format_name starts with $ (§5.3.13)",
            path,
        )
    if not isinstance(cl, EnumeratedCodeList):
        return
    if not cl.terms and cl.linked_to is None:
        ctx.add(
            "error",
            "empty-codelist",
            f"codelist {cl.name}: has no terms (XSD: CodeListItem or EnumeratedItem)",
            path,
        )
    if cl.standard is None and not cl.is_non_standard:
        ctx.add(
            "error",
            "codelist-standard",
            f"codelist {cl.name}: needs standard: (CDISC CT) or is_non_standard: true "
            "(def:IsNonStandard) (§5.3.13)",
            path,
        )
    if cl.standard is not None and cl.is_non_standard:
        ctx.add(
            "warning",
            "codelist-standard",
            f"codelist {cl.name}: has both standard: and is_non_standard - "
            "give one (§5.3.13)",
            path,
        )
    if ctx.submission and cl.standard is not None:
        if not cl.nci_code:
            ctx.add(
                "warning",
                "ct-alias",
                f"codelist {cl.name}: a CDISC CT codelist needs nci_code: (§4.9)",
                path,
            )
        missing = [t.code for t in cl.terms if not t.extended and not t.nci_code]
        if missing:
            ctx.add(
                "warning",
                "ct-alias",
                f"codelist {cl.name}: CDISC CT terms need nci_code: (or extended: true): "
                f"{', '.join(missing[:5])}{' …' if len(missing) > 5 else ''} (§4.9)",
                path,
            )
    _coded_value_rules(ctx, cl, path)
    if any(not t.code.strip() for t in cl.terms):
        ctx.add(
            "warning",
            "blank-code",
            f"codelist {cl.name}: has a blank code - use Mandatory No instead (§4.4)",
            path,
        )
    if any(isinstance(t.rank, float) and not t.rank.is_integer() for t in cl.terms):
        ctx.add(
            "warning",
            "rank",
            f"codelist {cl.name}: rank: should be an integer (§5.3.13.1-2)",
            path,
        )


_CODED_NUMBER = {
    "integer": re.compile(r"\s*[+-]?\d+\s*"),
    "float": re.compile(r"\s*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?\s*"),
}


def _coded_value_rules(ctx: _Ctx, cl, path: Path) -> None:
    """ODM §3.1.1.3.7.1/.3: values of the DataType, no two equal as that type; unique
    ranks. (The model already rejects two identical codes.)"""
    pattern = _CODED_NUMBER.get(cl.type)
    if pattern is not None:
        by_value: dict[float, str] = {}
        for code in (t.code for t in cl.terms if t.code.strip()):
            if not pattern.fullmatch(code):
                ctx.add(
                    "error",
                    "coded-value",
                    f"codelist {cl.name}: code {code!r} is not a valid {cl.type} "
                    "(ODM §3.1.1.3.7)",
                    path,
                )
                continue
            other = by_value.setdefault(float(code), code)
            if other != code:
                ctx.add(
                    "error",
                    "coded-value",
                    f"codelist {cl.name}: codes {other!r} and {code!r} are the same "
                    f"{cl.type} (ODM §3.1.1.3.7)",
                    path,
                )
    seen: set[float] = set()
    for term in cl.terms:
        if term.rank is not None and term.rank in seen:
            ctx.add(
                "error",
                "rank",
                f"codelist {cl.name}: rank {term.rank} is used more than once "
                "(ODM §3.1.1.3.7)",
                path,
            )
        seen.add(term.rank)


def _rules_method(ctx: _Ctx, md, path: Path) -> None:
    if md.type not in ct.DEFINE_METHOD_TYPES:
        ctx.add(
            "warning",
            "method-type",
            f"method {md.name!r}: type {md.type} - Define-XML 2.1 allows Computation or Imputation (§5.3.14)",
            path,
        )
    contexts = [e.context for e in md.expressions]
    if len(contexts) != len(set(contexts)):
        ctx.add(
            "warning",
            "duplicate-expression-context",
            f"method {md.name!r}: two expressions share a context: - ODM allows several only if each has its own (§3.1.1.3.9)",
            path,
        )


def _rules_comment(ctx: _Ctx, comment, path: Path) -> None:
    if not comment.description.strip() and not comment.documents:
        ctx.add(
            "error",
            "comment-description",
            "comment has neither description: text nor documents: - CommentDef must "
            "contain a Description (§5.3.15)",
            path,
        )


def _conditions_of(ctx: _Ctx, where) -> list | None:
    """An analysis dataset's conditions; None when its named clause isn't found."""
    if where is None or isinstance(where, list):
        return where or []
    key = where.oid if isinstance(where, RefByOid) else oidmod.path_to_slug(where)
    named = ctx.whereclauses.get(key)
    return None if named is None else named.conditions


def _check_parameter(ctx: _Ctx, result, path: Path) -> None:
    """ARM §4.3.1, §5.3.5: ParameterOID is PARAMCD, and the selection criteria pick its
    values. Silent where an {oid:} reference hides which variable is meant."""
    parameter = result.parameter
    if isinstance(parameter, str) and _slug(parameter.split(".")[-1]) != "PARAMCD":
        ctx.add(
            "error",
            "analysis-parameter",
            f"result {result.name!r}: parameter: {parameter} must be the dataset's "
            "PARAMCD variable (ARM §5.3.5)",
            path,
        )
        return
    selected = []
    for ad in result.datasets:
        conditions = _conditions_of(ctx, ad.where)
        if conditions is None:
            return
        selected += [c.variable for c in conditions]
    if not all(isinstance(v, str) for v in selected):
        return
    by_code = any(_slug(v.split(".")[-1]) == "PARAMCD" for v in selected)
    if parameter is not None and not by_code:
        ctx.add(
            "error",
            "analysis-parameter",
            f"result {result.name!r}: has a parameter: but no where clause of its "
            "datasets selects a PARAMCD value (ARM §4.3.1)",
            path,
        )
    elif parameter is None and by_code:
        ctx.add(
            "warning",
            "analysis-parameter",
            f"result {result.name!r}: its where clause selects PARAMCD values, so "
            "parameter: should name that variable (ARM §5.3.5)",
            path,
        )


def _rules_analysis(ctx: _Ctx, display, path: Path) -> None:
    """ARM 1.0 §4.3.1, §5.3.7: a result's parameter, variables and where clauses."""
    for result in display.results:
        if not any(d.variables for d in result.datasets):
            ctx.add(
                "error",
                "analysis-variable",
                f"result {result.name!r}: no analysis variable in any of its datasets "
                "(ARM §5.3.7.2)",
                path,
            )
        _check_parameter(ctx, result, path)
        for ad in result.datasets:
            if ad.where is None:
                continue
            where = f"result {result.name!r}"
            if isinstance(ad.where, list):
                _check_conditions(ctx, ad.where, where, path)
                if not ad.where:
                    continue
            # join_comment: already documents how the datasets fit together
            if isinstance(ad.dataset, str) and result.join_comment is None:
                dataset = _slug(ad.dataset)
                _check_where_join(
                    ctx, ad.where, dataset, None, where, path, value_level=False
                )
