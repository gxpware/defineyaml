"""`define edit`'s backend: a small FastAPI app over tree.py's read/save functions,
plus the static frontend. Runs entirely on localhost, against one file tree passed
at startup - there's no auth, and it's not meant to be exposed beyond that.
"""

from __future__ import annotations

import io
import tempfile
from contextlib import asynccontextmanager, redirect_stdout
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from lxml import etree
from pydantic import ValidationError

from defineyaml import ct, html_render, tree, xsd
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml.linker import LinkError
from defineyaml.lint import run_lint
from defineyaml.scaffold import ScaffoldError, scaffold_tree
from defineyaml.xml_emit import render_xml_bytes
from defineyaml.xml_import import ImportError_, import_define_xml
from defineyaml_editor import (
    codelist_links,
    helpers,
    manual,
    preferences,
    standard_scaffold,
    where_values,
)
from defineyaml_editor import config as editor_config
from defineyaml_editor import copy_variables as copy_variables_module
from defineyaml_editor import rename as rename_module
from defineyaml_editor import state as state_module
from defineyaml_editor import usages as usages_module
from defineyaml_editor.cdisc import csv_db, local_standards, nci_evs, standard_csv
from defineyaml_editor.findings import finding_dict
from defineyaml_editor.setup_tree import new_tree_dir, study_fields, tree_label

from .vcs_web import TreeVcs, add_vcs_routes, data_version, recording_route

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def _lifespan(app: FastAPI):
    yield
    app.state.vcs.close()  # commits the autosaves still waiting
    csv_db.close_all()  # release the per-tree standards.duckdb connections on shutdown


def create_app(source: Path | None) -> FastAPI:
    """`source` may be None (or, from the CLI, is only ever a real directory): a None
    root starts the editor in first-run setup mode - every content route is unused
    until the frontend calls /api/setup/open or /api/setup/init and the server adopts
    a tree.
    """
    app = FastAPI(title="define edit", lifespan=_lifespan)
    app.state.root = source
    app.state.vcs = TreeVcs(app)
    # Before any route is declared: every one that writes the tree is then recorded.
    app.router.route_class = recording_route(app.state.vcs)

    @app.middleware("http")
    async def no_cache_static(request, call_next):
        # A named window.open() target (the sidebar's "CDISC Standards Viewer" link,
        # in static/app/) navigates rather than reloading from scratch, and browsers apply
        # heuristic freshness to a static response with no explicit Cache-Control at
        # all - either can serve stale JS after this tool's own
        # source changes underneath it, on a machine that's just built it from source
        # and iterates on it, not a deployed app with a real release cadence to key
        # cache invalidation off of. Simplest fix for a localhost-only, single-user
        # tool: never let the browser cache anything under /static/ at all.
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.middleware("http")
    async def same_origin_writes(request, call_next):
        # Second line behind AccessGuard's cookie, which browsers also send from pages on
        # other localhost ports (same site). Such a page could fire a no-preflight
        # POST (text/plain body, query-string params) and write a tree into an
        # arbitrary folder. Browsers send Origin on every cross-origin non-GET
        # request; refuse one that isn't this server's own.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            cross_site = request.headers.get("sec-fetch-site") == "cross-site"
            host = request.headers.get("host")
            if cross_site or (origin is not None and urlsplit(origin).netloc != host):
                return JSONResponse(
                    {"detail": "cross-origin request refused"}, status_code=403
                )
        return await call_next(request)

    @app.get("/api/info")
    def get_info():
        # The frontend uses this to put the tree's absolute path (and, alongside a read
        # of study.yaml, the study/protocol name) in the tab title and sidebar header -
        # the only way to tell two `define edit` tabs on different studies apart, since
        # otherwise both just say "define edit".
        root = app.state.root
        return {"source": str(root.resolve()) if root is not None else None}

    @app.get("/api/tree/last-modified")
    def get_tree_last_modified():
        # What an empty odm.creation_datetime becomes on the next build - shown as the
        # ghost/placeholder value of the study editor's Creation Date/Time field.
        from defineyaml.tree_time import latest_modification

        root = app.state.root
        if root is None:
            return {"datetime": None, "source": "none"}
        stamp, src = latest_modification(root)
        return {"datetime": stamp, "source": src}

    # Launcher: `define` with no arguments starts the server with app.state.root == None
    # and the frontend drives this flow - reopen a recent tree, browse to one, or
    # scaffold a new one - after which the server adopts the choice in place (no
    # restart) and moves it to the front of the recent list.

    @app.get("/api/setup/status")
    def setup_status():
        root = app.state.root
        return {
            "needs_setup": root is None or not root.is_dir(),
            "source": str(root.resolve()) if root is not None else None,
        }

    @app.get("/api/setup/recent")
    def setup_recent():
        # Up to 10 recently opened trees, most-recent first, already filtered by
        # config.get_recent_trees() to the ones that are still a directory. Each
        # carries a best-effort study/protocol label read straight from study.yaml.
        return {
            "recent": [
                {"path": str(p), **tree_label(p)}
                for p in editor_config.get_recent_trees()
            ]
        }

    @app.get("/api/setup/browse")
    def setup_browse(path: str | None = None):
        # A server-side directory picker: a browser can't hand back a real filesystem
        # path, and this is a localhost single-user tool, so listing directories the
        # user could already `ls` is not a disclosure concern. Directories only, never
        # file contents.
        start = _resolve_browse_start(path, app.state.root)
        try:
            entries = sorted(
                (
                    p
                    for p in start.iterdir()
                    if p.is_dir() and not p.name.startswith(".")
                ),
                key=lambda p: p.name.lower(),
            )
        except (PermissionError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "path": str(start),
            "parent": str(start.parent) if start.parent != start else None,
            "is_tree": (start / "study.yaml").is_file(),
            "writable": _is_writable(start),
            "entries": [
                {
                    "name": p.name,
                    "path": str(p),
                    "is_tree": (p / "study.yaml").is_file(),
                }
                for p in entries
            ],
        }

    @app.post("/api/setup/open")
    def setup_open(body: dict):
        target = Path(body.get("path") or "").expanduser()
        if not target.is_dir():
            raise HTTPException(status_code=400, detail=f"{target} is not a directory")
        return _adopt_tree(app, target)

    @app.post("/api/setup/init")
    def setup_init(body: dict):
        target = _tree_dir(body.get("parent"), body.get("name"))
        if not (body.get("study_name") or "").strip():
            raise HTTPException(status_code=400, detail="a study name is required")
        fields = study_fields(body)
        try:
            scaffold_tree(target, **fields)
        except ScaffoldError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return _adopt_tree(app, target)

    @app.post("/api/setup/import")
    def setup_import(
        parent: str,
        name: str,
        force_lang_en: bool = False,
        data: bytes = Body(..., media_type="application/xml"),
    ):
        # The launcher's "Import define.xml": the file comes up as the raw request body
        # (a browser file picker can read it but can't hand back its path), the tree is
        # written to parent/name exactly as `define import` would, and the import's
        # report lines (unmodelled content, dropped TranslatedText) come back so the
        # user sees them before opening the tree.
        target = _tree_dir(parent, name)
        if not data:
            raise HTTPException(status_code=400, detail="no file")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "define.xml"
            src.write_bytes(data)
            out = io.StringIO()
            try:
                # The importer reports by printing (it's the CLI's output); this is a
                # single-user server, so a process-wide redirect is acceptable.
                with redirect_stdout(out):
                    import_define_xml(src, target, force_lang_en=force_lang_en)
            except etree.XMLSyntaxError as exc:
                raise HTTPException(
                    status_code=400, detail=f"not well-formed XML: {exc}"
                ) from exc
            except ImportError_ as exc:  # raised before anything is written
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {**_adopt_tree(app, target), "report": out.getvalue().splitlines()}

    @app.get("/api/kinds")
    def get_kinds():
        return tree.list_kinds()

    @app.get("/api/kinds/{kind}/items")
    def get_items(kind: str):
        _require_kind(kind)
        items = tree.list_items(app.state.root, kind)
        orphans = usages_module.orphan_keys(app.state.root, kind)
        for item in items:
            item["orphan"] = item["key"] in orphans
        return items

    @app.get("/api/kinds/{kind}/search")
    def search_items_route(kind: str, q: str = "", limit: int = 200):
        # Backs the double-click ref picker (codelist/method/comment on a variable):
        # a name/label/key match plus a full-text pass over each file's contents, so
        # searching "male" turns up the SEX codelist. See tree.search_items.
        _require_kind(kind)
        return tree.search_items(app.state.root, kind, q, limit=limit)

    @app.put("/api/datasets/order")
    def put_dataset_order(body: dict):
        # study.yaml's dataset_order: (models/study.py) - names, not file keys, so the
        # frontend sends whatever list_items("datasets") gave it back for each item's
        # `name`. Routed through tree.save_object like any other save, so this gets the
        # same comment-preserving merge and pydantic validation every other write does -
        # there's nothing dataset-order-specific about *writing* it, only about which
        # field of which object a sidebar reorder ends up touching.
        order = body.get("order")
        if not isinstance(order, list):
            raise HTTPException(
                status_code=400, detail="body must be {'order': [dataset names, ...]}"
            )
        try:
            study_data = tree.read_object(app.state.root, "study", "study")
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        study_data["dataset_order"] = order
        try:
            tree.save_object(app.state.root, "study", "study", study_data)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail=_validation_errors(exc)
            ) from exc
        return {"ok": True}

    @app.get("/api/kinds/{kind}/items/{key:path}")
    def get_item(kind: str, key: str):
        _require_kind(kind)
        try:
            data = tree.read_object(app.state.root, kind, key)
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "data": data,
            "seen": data_version(data),  # a PUT or DELETE sends it back
            "schema": tree.schema_for(kind),
            "usages": usages_module.usages_for(app.state.root, kind, key),
        }

    @app.put("/api/kinds/{kind}/items/{key:path}")
    def put_item(
        kind: str,
        key: str,
        data: dict,
        autosave: bool = False,  # its commit waits (vcs_web)
        seen: str | None = None,  # refused if the object changed since (vcs_web)
    ):
        _require_kind(kind)
        try:
            tree.save_object(app.state.root, kind, key, data)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail=_validation_errors(exc)
            ) from exc
        saved = tree.read_object(app.state.root, kind, key)
        return {"ok": True, "seen": data_version(saved)}

    @app.delete("/api/kinds/{kind}/items/{key:path}")
    def delete_item(kind: str, key: str, seen: str | None = None):
        _require_kind(kind)
        try:
            tree.delete_object(app.state.root, kind, key)
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}

    @app.post("/api/kinds/datasets/items/{key:path}/copy-variables")
    def copy_variables(key: str, body: dict):
        try:
            result = copy_variables_module.copy_variables(
                app.state.root,
                target_key=key,
                source_key=body["source_key"],
                variable_names=body["variable_names"],
                reference_mode=body.get("reference_mode", "share"),
                set_predecessor=bool(body.get("set_predecessor", False)),
            )
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail=_validation_errors(exc)
            ) from exc
        return result

    @app.post("/api/kinds/{kind}/items/{key:path}/rename")
    def rename_item(kind: str, key: str, body: dict):
        # Move the file and/or change name:, then rewrite every reference (rename.py).
        _require_kind(kind)
        try:
            return rename_module.rename_object(
                app.state.root,
                kind,
                key,
                new_key=body.get("new_key"),
                new_name=body.get("new_name"),
            )
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/kinds/datasets/items/{key:path}/rename-variable")
    def rename_variable(key: str, body: dict):
        try:
            return rename_module.rename_variable(
                app.state.root, key, body.get("old", ""), body.get("new", "")
            )
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/kinds/valuelists/items/{key:path}/rename-value")
    def rename_value(key: str, body: dict):
        try:
            return rename_module.rename_value(
                app.state.root, key, body.get("old", ""), body.get("new", "")
            )
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/kinds/{kind}/rename-entry")
    def rename_entry(kind: str, body: dict):
        # A documents.yaml / standards.yaml entry, named by its `name:` (rename.py).
        try:
            return rename_module.rename_entry(
                app.state.root, kind, body.get("old", ""), body.get("new", "")
            )
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/refs")
    def get_refs():
        # Names the reference fields can point at, for the editor's suggestion lists:
        # datasets and their variables (DATASET.VARIABLE item refs, ARM variables:),
        # value-level items (DATASET.VARIABLE.ENTRY), value lists, and codelists (name +
        # nci_code, for the variable Codelist-vs-standard check). Best-effort like
        # usages.py: a file that won't parse is skipped, not fatal.
        return _ref_index(app.state.root)

    @app.get("/api/where/values")
    def get_where_values(variable: str):
        # The where clause builder's value picker: what a condition on `variable`
        # (DATASET.VARIABLE[.ENTRY]) can compare against - its codelist's terms, or the
        # attached standard's CT codelist for it (where_values.py).
        return where_values.value_options(app.state.root, variable)

    @app.get("/api/state")
    def get_editor_state():
        return state_module.get_state(app.state.root)

    @app.put("/api/state")
    def put_editor_state(data: dict):
        return state_module.update_state(app.state.root, data)

    # Per machine, not per tree, so both work on the start screen too.
    @app.get("/api/preferences")
    def get_preferences():
        return preferences.get()

    @app.put("/api/preferences")
    def put_preferences(changes: dict):
        try:
            return preferences.update(changes)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(
                status_code=500, detail=f"Preferences not saved: {exc}"
            ) from exc

    @app.get("/api/manual")
    def get_manual(plain: bool = False):
        return manual.manual("web", plain=plain)

    @app.post("/api/helpers")
    def get_helper_tips(context: dict):
        # POST only because the context carries the whole open object; reads nothing
        # from the tree and writes nothing (helpers.py).
        return {"tips": [asdict(t) for t in helpers.tips_for(context)]}

    @app.get("/api/render/xml")
    def render_xml():
        # The same linker pass + XML emission `define build` runs (xml_emit.py's
        # build_document_tree) - a tree with an unresolved reference or a naming
        # collision fails this exactly like it would fail a real build, not a
        # separately-weaker validation path.
        try:
            data = render_xml_bytes(app.state.root)
        except LinkError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        # inline: the browser still shows it, but Save As offers "define.xml", not "xml".
        return Response(
            content=data,
            media_type="application/xml",
            headers={"Content-Disposition": 'inline; filename="define.xml"'},
        )

    @app.get("/{prefix:path}.xsl")
    def bundled_stylesheet(prefix: str):
        # The define.xml above carries study.yaml's `xml-stylesheet` PI, whose href is
        # relative to where the file is published (e.g. "../stylesheets/define2-1.xsl").
        # Served from /api/render/xml it resolves somewhere under this server, so any
        # *.xsl path whose file name is a bundled stylesheet gets that stylesheet and the
        # browser renders the XML. Any other name is a 404: it isn't ours to guess.
        name = Path(prefix).name
        # The path is built from the allow-list entry, never from the request string.
        stem = next((s for s in html_render.available_stylesheets() if s == name), None)
        if stem is None:
            raise HTTPException(status_code=404, detail=f"no bundled {name}.xsl")
        return FileResponse(
            html_render.STYLESHEET_DIR / f"{stem}.xsl", media_type="text/xsl"
        )

    @app.get("/api/schema/enums")
    def schema_enums():
        # Closed XSD enumerations the editor renders as selects, plus the extensible
        # ARM CT it offers as suggestions - one source (defineyaml.ct) for both sides.
        return {
            "standard_names": list(ct.STANDARD_NAMES),
            "standard_publishing_sets": list(ct.STANDARD_PUBLISHING_SETS),
            "item_group_classes": list(ct.ITEM_GROUP_CLASSES),
            "analysis_reasons": list(ct.ANALYSIS_REASON_CT),
            "analysis_purposes": list(ct.ANALYSIS_PURPOSE_CT),
            "standard_types": list(ct.STANDARD_TYPES),
            "standard_statuses": list(ct.STANDARD_STATUSES),
            "origin_types": list(ct.ORIGIN_TYPES),
            "origin_sources": list(ct.ORIGIN_SOURCES),
            # Offered: the Define-XML 2.1 subsets; the model also accepts the rest of
            # ODM's (lint warns), which enumOptions keeps visible when a file holds one.
            "data_types": list(ct.DEFINE_DATA_TYPES),
            "method_types": list(ct.DEFINE_METHOD_TYPES),
        }

    @app.get("/api/check")
    def check_tree():
        # One "is this a correct define.xml?" answer for the editor: `define lint`'s
        # findings, then the real build (linker + emission), then XSD validation of
        # what the build produced. `xsd` is null when no schema was found - the
        # frontend must say validation didn't run, never imply it passed.
        root = app.state.root
        datasets: dict[str, object] = {}
        findings = [finding_dict(root, f, datasets) for f in run_lint(root)]
        build_error = None
        xsd_errors = None
        try:
            data = render_xml_bytes(root)
        except LinkError as exc:
            build_error = str(exc)
        else:
            errors = xsd.validate_bytes(data)
            if errors is not None:
                xsd_errors = [
                    {"line": e.line, "message": e.message, "context": e.context}
                    for e in errors
                ]
        return {
            "findings": findings,
            "build_error": build_error,
            "xsd": xsd_errors,
            "xsd_available": xsd.schema_path() is not None,
        }

    @app.get("/api/render/stylesheets")
    def render_stylesheets():
        # Every *.xsl in defineyaml/stylesheets/. The frontend shows a picker only
        # when there's more than one; with just the bundled stylesheet the "View
        # define.html" link stays a plain link.
        return [
            {
                "name": name,
                "label": html_render.stylesheet_label(name),
                "default": name == html_render.DEFAULT_STYLESHEET,
            }
            for name in html_render.available_stylesheets()
        ]

    @app.get("/api/render/html")
    def render_html_route(stylesheet: str | None = None):
        try:
            data = html_render.render_html(
                app.state.root, stylesheet or preferences.get()["stylesheet"]
            )
        except LinkError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return Response(content=data, media_type="text/html")

    # Controlled Terminology + standards lookup (CLAUDE.md §9). Entirely independent of
    # app.state.root - external/local reference data, not something that reads or writes
    # the define/ file tree. The CDISC Library API integration (defineyaml_editor/cdisc/client.py
    # etc.) is dormant: those modules are still in the tree but nothing routes to them.

    # NCI EVS (nci_evs.py) - the primary CT source. One .odm.xml file per (standard,
    # version); version is "current" or a YYYY-MM-DD archived quarterly release. Each is
    # downloaded once and cached on disk indefinitely (a published release never changes).

    @app.get("/api/cdisc/nci-evs/standards")
    def get_nci_evs_standards():
        return [
            {"standard": name, "downloaded": nci_evs.downloaded_versions(name)}
            for name in nci_evs.STANDARDS
        ]

    @app.get("/api/cdisc/nci-evs/{standard}/versions")
    def get_nci_evs_versions(standard: str, force: bool = False):
        _require_nci_standard(standard)
        try:
            return nci_evs.list_available_versions(standard, force=force)
        except nci_evs.NciEvsError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/cdisc/nci-evs/{standard}/download")
    def post_nci_evs_download(
        standard: str, version: str = nci_evs.CURRENT, force: bool = False
    ):
        _require_nci_standard(standard)
        try:
            resolved = nci_evs.resolve_version(standard, version)
            nci_evs.ensure_downloaded(standard, resolved, force=force)
        except nci_evs.NciEvsError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"version": resolved, "cache": nci_evs.cache_info(standard, resolved)}

    @app.post("/api/cdisc/nci-evs/{standard}/save-to-folder")
    def post_nci_evs_save_to_folder(standard: str, version: str = nci_evs.CURRENT):
        # Convert a cached (downloading first if needed) NCI EVS CT release to a
        # DSB-style CT CSV and drop it into this tree's Standards folder, so it
        # scaffolds datasets/codelists like any hand-downloaded export.
        _require_nci_standard(standard)
        try:
            return standard_scaffold.save_nci_evs_ct(app.state.root, standard, version)
        except local_standards.LocalStandardsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except nci_evs.NciEvsError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/cdisc/nci-evs/{standard}/codelists")
    def get_nci_evs_codelists(standard: str, version: str = nci_evs.CURRENT):
        _require_nci_standard(standard)
        try:
            return nci_evs.list_codelists(standard, version)
        except nci_evs.NciEvsError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/cdisc/nci-evs/{standard}/codelists/{oid}")
    def get_nci_evs_codelist_terms(
        standard: str, oid: str, version: str = nci_evs.CURRENT
    ):
        _require_nci_standard(standard)
        try:
            return nci_evs.get_codelist_terms(standard, version, oid)
        except nci_evs.NciEvsError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # Local standards folder - a directory of CDISC CSV exports, scanned/browsed/searched
    # in place. Per-tree: the path is `standards.yaml`'s `standards_folder:` (not a global
    # app setting), resolved by standard_scaffold.resolve_folder against app.state.root.

    def _std_folder():
        try:
            return standard_scaffold.resolve_folder(app.state.root)
        except local_standards.LocalStandardsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/standards/config")
    def get_standards_config():
        return standard_scaffold.folder_status(app.state.root)

    @app.post("/api/standards/config/create-folder")
    def create_standards_folder():
        # Backs the editor's "create the missing folder" button: the path is set in
        # standards.yaml but doesn't exist on disk (a moved/cloned tree, a folder the
        # user hasn't made yet). mkdir -p it, then return the refreshed status.
        try:
            return standard_scaffold.create_folder(app.state.root)
        except local_standards.LocalStandardsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/standards/config")
    def put_standards_config(body: dict):
        try:
            return standard_scaffold.set_folder(app.state.root, body.get("folder"))
        except local_standards.LocalStandardsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail=_validation_errors(exc)
            ) from exc

    @app.get("/api/standards/files")
    def get_standards_files():
        return local_standards.list_files(_std_folder())

    @app.get("/api/standards/file")
    def get_standards_file(
        path: str, q: str | None = None, limit: int = 500, offset: int = 0
    ):
        try:
            return csv_db.read_file(
                app.state.root, _std_folder(), path, q=q, limit=limit, offset=offset
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"no such file: {exc}") from exc
        except local_standards.LocalStandardsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/standards/search")
    def get_standards_search(q: str, limit: int = 200):
        try:
            return csv_db.search(app.state.root, _std_folder(), q, limit=limit)
        except local_standards.LocalStandardsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/standards/raw")
    def get_standards_raw(path: str):
        try:
            target = local_standards.raw_path(_std_folder(), path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"no such file: {exc}") from exc
        except local_standards.LocalStandardsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return FileResponse(target, media_type="text/csv", filename=target.name)

    # Scaffold datasets / codelists from a standards.yaml entry's standards_file
    # (standard_scaffold.py). Writes into app.state.root, unlike the read-only routes
    # above - the same server-orchestrated shape as /copy-variables.

    def _scaffold_call(fn, *args):
        try:
            return fn(app.state.root, *args)
        except tree.NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (
            ValueError,
            standard_csv.StandardCsvError,
            local_standards.LocalStandardsError,
        ) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail=_validation_errors(exc)
            ) from exc

    @app.get("/api/standards/scaffold/standards")
    def scaffold_standards():
        return standard_scaffold.standards_with_files(app.state.root)

    @app.get("/api/standards/scaffold/units")
    def scaffold_units(standard: str):
        return _scaffold_call(standard_scaffold.standard_units, standard)

    @app.get("/api/standards/scaffold/unit-variables")
    def scaffold_unit_variables(standard: str, unit: str):
        return _scaffold_call(standard_scaffold.standard_unit_variables, standard, unit)

    @app.post("/api/standards/scaffold/dataset")
    def scaffold_dataset(body: dict):
        return _scaffold_call(
            standard_scaffold.create_dataset,
            body.get("standard"),
            body.get("unit"),
            body.get("name"),
            body.get("key"),
        )

    @app.get("/api/standards/scaffold/ig-catalog")
    def scaffold_ig_catalog():
        return _scaffold_call(standard_scaffold.ig_catalog)

    @app.get("/api/standards/scaffold/ig-variables")
    def scaffold_ig_variables(
        standard: str | None = None,
        unit: str | None = None,
        q: str | None = None,
        limit: int = 800,
    ):
        return _scaffold_call(
            standard_scaffold.search_ig_variables,
            standard.split(",") if standard else None,
            unit.split(",") if unit else None,
            q,
            limit,
        )

    @app.get("/api/standards/scaffold/variable-hints")
    def scaffold_variable_hints(dataset: str):
        return _scaffold_call(standard_scaffold.dataset_standard_hints, dataset)

    @app.get("/api/standards/scaffold/ct-codelists")
    def scaffold_ct_codelists(standard: str, q: str | None = None):
        return _scaffold_call(standard_scaffold.list_ct_codelists, standard, q)

    @app.get("/api/standards/scaffold/ct-codelist")
    def scaffold_ct_codelist(name: str | None = None, nci_code: str | None = None):
        return _scaffold_call(standard_scaffold.codelist_reference, name, nci_code)

    @app.get("/api/standards/scaffold/ct-codelist-terms")
    def scaffold_ct_codelist_terms(standard: str, value: str):
        return _scaffold_call(standard_scaffold.ct_codelist_terms, standard, value)

    @app.post("/api/standards/scaffold/codelists")
    def scaffold_codelists(body: dict):
        # `items` (new: {value, name?, codes?}) or `values` (plain strings, still accepted)
        return _scaffold_call(
            standard_scaffold.create_codelists,
            body.get("standard"),
            body.get("items") or body.get("values") or [],
        )

    @app.get("/api/standards/external-dictionaries")
    def external_dictionaries():
        # CT C66788 "CodeList Dictionary Name" values for the ExternalCodeList editor's
        # Dictionary field - from an attached CT CSV if one carries it, else a sample list.
        return _scaffold_call(standard_scaffold.external_dictionary_names)

    @app.get("/api/standards/scaffold/missing-codelists")
    def scaffold_missing_codelists():
        return _scaffold_call(standard_scaffold.missing_referenced_codelists)

    @app.post("/api/standards/scaffold/missing-codelists")
    def scaffold_create_missing_codelists():
        return _scaffold_call(standard_scaffold.create_missing_codelists)

    # Linked codelists (codelist_links.py; XMLYAML.md "Linked codelists").
    @app.get("/api/codelist-links/status")
    def codelist_link_status(key: str):
        return _scaffold_call(codelist_links.status, key)

    @app.get("/api/codelist-links/candidates")
    def codelist_link_candidates(key: str):
        return _scaffold_call(codelist_links.candidates, key)

    @app.get("/api/codelist-links/preview")
    def codelist_link_preview(key: str, source: str):
        return _scaffold_call(codelist_links.preview, key, source)

    @app.post("/api/codelist-links/link")
    def codelist_link(body: dict):
        return _scaffold_call(
            codelist_links.link,
            body.get("key"),
            body.get("source"),
            bool(body.get("adopt")),
        )

    @app.post("/api/codelist-links/unlink")
    def codelist_unlink(body: dict):
        return _scaffold_call(codelist_links.unlink, body.get("key"))

    add_vcs_routes(app, app.state.vcs)

    @app.get("/")
    def index():
        return _page("index.html")

    @app.get("/cdisc-viewer")
    def cdisc_viewer_page():
        return _page("cdisc-viewer.html")

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return app


def _page(name: str) -> HTMLResponse:
    """A page that knows light or dark before it draws (static/app/appearance.js)."""
    html = (STATIC_DIR / name).read_text(encoding="utf-8")
    tag = f'<html lang="en" data-appearance="{preferences.get()["appearance"]}">'
    return HTMLResponse(html.replace('<html lang="en">', tag, 1))


def _ref_index(root: Path) -> dict:
    datasets, valuelists, codelists = [], [], []
    for kind, out in (
        ("datasets", datasets),
        ("valuelists", valuelists),
        ("codelists", codelists),
    ):
        for item in tree.list_items(root, kind):
            try:
                data = tree.read_object(root, kind, item["key"])
            except (*LOAD_ERRORS, tree.NotFoundError):
                continue
            if not isinstance(data, dict):
                continue
            if kind == "datasets" and data.get("name"):
                variables = [
                    v["name"]
                    for v in data.get("variables") or []
                    if isinstance(v, dict) and v.get("name")
                ]
                out.append({"name": data["name"], "variables": variables})
            elif kind == "valuelists" and data.get("dataset") and data.get("variable"):
                entries = [
                    e["name"]
                    for e in data.get("entries") or []
                    if isinstance(e, dict) and e.get("name")
                ]
                out.append(
                    {
                        "key": item["key"],
                        "dataset": data["dataset"],
                        "variable": data["variable"],
                        "entries": entries,
                    }
                )
            elif kind == "codelists" and data.get("name"):
                out.append({"name": data["name"], "nci_code": data.get("nci_code")})
    return {"datasets": datasets, "valuelists": valuelists, "codelists": codelists}


def _require_kind(kind: str) -> None:
    if kind not in tree.KIND_SPECS:
        raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _resolve_browse_start(path: str | None, root: Path | None) -> Path:
    """Where /api/setup/browse opens: an explicit `path` if it's a real directory,
    else the last-used tree's parent, else the user's home directory.
    """
    if path:
        candidate = Path(path).expanduser()
        if candidate.is_dir():
            return candidate.resolve()
    last = editor_config.get_last_tree()
    if last is not None:
        return last.parent
    return Path.home()


def _is_writable(directory: Path) -> bool:
    import os

    return os.access(directory, os.W_OK)


def _adopt_tree(app: FastAPI, target: Path) -> dict:
    """Point a running server at `target` (from the launcher flow) and move it to the
    front of the recent list a bare `define` offers.
    """
    resolved = target.resolve()
    csv_db.close_all()  # the old tree's standards.duckdb handle is no longer needed
    with app.state.vcs.lock:
        app.state.vcs.close()
    app.state.root = resolved
    editor_config.remember_tree(resolved)
    return {"source": str(resolved)}


def _tree_dir(parent: str | None, name: str | None) -> Path:
    try:
        return new_tree_dir(parent, name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _require_nci_standard(standard: str) -> None:
    if standard not in nci_evs.STANDARDS:
        raise HTTPException(status_code=400, detail=f"unknown standard {standard!r}")


def _validation_errors(exc: ValidationError) -> list[dict]:
    return [
        {"loc": [str(p) for p in e["loc"]], "msg": e["msg"], "type": e["type"]}
        for e in exc.errors()
    ]
