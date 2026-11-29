# defineyaml-ui - design log

Why behind the editor (`define edit`, bare `define`) and the CT / standards browser.
Specs: [`UI.md`](UI.md), [`LOCALCT.md`](LOCALCT.md). "Core §N" = [`../defineyaml/CLAUDE.md`](../defineyaml/CLAUDE.md).
Generic tree I/O (`defineyaml.tree`) is core because `define lint` needs it.

## 1. Editor

### Architecture

- FastAPI + vanilla JS, no build step. Editor-shaped (tables, cross-links), not a clone
  of define.html.
- **Save** PUTs the whole object; `tree._merge` folds it into the on-disk ruamel node, so
  untouched keys/items keep comments. Items match by `name`/`code`/`context`; identity-less
  items (conditions, DocumentRefs) match by content. Fields without a widget survive because
  they're never removed from the working copy.
- **The pydantic model is the gate**; invalid saves are rejected, file untouched. Live
  field checks (`attachValidation`, red error / amber warning) are visual aids for what the
  model allows but is wrong (empty class, off-spec names, 40-char labels).
- **Models stay permissive** for closed XSD enums (`StandardName`, `ItemGroupClass`): a
  `Literal` would stop an existing bad tree from opening to be fixed. Selects + the XSD check
  (`GET /api/check` = lint + build + XSD) are the gate. Enums live in core `ct.py`, pinned to
  the XSD.
- **Classic scripts, not ES modules** (`static/app/*.js`, ordered in `index.html`): one
  shared scope, no import plumbing. Load order matters; `boot.js` last.
- `save_object` keeps the file's sequence-indent style (`yaml_io.uses_indented_sequences`);
  ruamel has one per document. `test_save_layout.py`: a no-op save is byte-identical.
- `doSave` prunes nulls the user cleared, but keeps keys null on disk (`state.loaded`
  baseline) - otherwise any save deletes blank keys and their comments.
- `tree.py` caches plain parsed data by mtime+size (opening an object went 1 s → 35 ms on a
  157-file tree). `read_object` returns a deep copy; saves load uncached.

### Launcher and state

- Bare `define` / `define edit` on a missing dir → launcher (`create_app(None)`): Recent,
  Browse (server-side, since a browser can't return a path), Create (`scaffold_tree`).
  Switching trees changes `app.state.root` in place.
- Machine-wide `~/.config/defineyaml/config.json` (recent trees) vs per-tree
  `editor-state.json` (last view, autosave, list views, columns) - UI prefs, never tracked
  content.
- Tab title and sidebar header show study + full path (never truncated) - the only way to
  tell two tabs apart.
- URL hash routing (`#/kind/key`). Every navigation goes through `navigateTo()` /
  `confirmDiscard()`; `beforeunload` warns while `state.dirty`.
- In-page `uiAlert`/`uiConfirm`/`uiPrompt` instead of native dialogs (inline validation,
  non-blocking).

### References

- **Usages** (`usages.py`) re-scan raw YAML, not the linker: the linker needs the whole tree
  valid, which would blank the panel on one typo. Matching uses core's `slugify` /
  `path_to_slug`, so it agrees with a build. `{oid:}` refs aren't tracked (said in the UI).
  Singleton files are never "unused".
- **Rename rewrites references** (`rename.py`): moves the file and/or sets `name:`, then
  rewrites matching strings on each file's ruamel node (comments survive). Matching mirrors
  the linker. Its own scanner because it needs every string, not just which objects.
  Predecessor `source:` is rewritten too. Not covered: entries in documents/standards
  `.yaml` and value-list entries.
- **A Name edit is a rename**: Save compares to `state.savedName` and calls the rename
  route. Autosave doesn't (it would rewrite the tree on every pause).
- `GET /api/refs` (saved datasets/variables/value lists/codelists) feeds datalists and
  `itemRefCheck`.
- Cross-dataset where clauses / ARM results flag a missing join comment live
  (`conditionDatasets()`, same rule as core). Value-list `where:` is a named/inline radio;
  `comment:` only shows for inline (core ignores it for named).

### Lists

- **Reordering is real content**: position is OrderNumber/term order (core §3). Buttons and
  drag-and-drop share `moveItem()`. The sidebar reorders only datasets, writing
  `dataset_order:` via `PUT /api/datasets/order`; other kinds' order is cosmetic.
- `tableListEditor` and `cardListEditor` take the same specs, so table view never edits
  less than card view (`opts.extra` = full-width sub-row). Table is the default.
- Variables are table-only, with a per-row details modal (`opts.details`): cards on 150
  variables were a wall. Sticky Name (left) and actions (right); column order/visibility
  per tree (`list_columns`). Rarely-filled columns are hidden by default.
- Term sort (`opts.sortable`) reorders the list itself; "Rank = row order" fills ranks.
- Optional nested objects use `lazyObject` / `optionalList`: attached when filled, deleted
  when blank, so opening and saving never writes `{}` / `[]`.
- Re-rendering inside `change` loses focus to `<body>`; `rerenderKeepingFocus` defers and
  restores it.

### Testing

`uat/` (README there, ~15 min, not in pytest): 105 browser cases, Playwright + system
Chromium, isolated `HOME`, fresh copy of the example tree + `cl-dsb`; checks disk and built
XML. Headless note: a dirty page blocks navigation on `beforeunload`; accept
`Page.javascriptDialogOpening`. Not covered: bare `define`, drag-and-drop, stylesheet
picker, copy-variables, Alt+↑/↓, dark mode, NCI downloads, non-Chromium.

## 2. CT / standards browser

The CDISC Library API client is retired (mostly paywalled). `cdisc/client.py`,
`config.py`, `cache.py` are kept and tested but not routed. Two local-first sources
replace it, read-only and independent of the linker and the tree.

### 2.1 NCI EVS (`cdisc/nci_evs.py`)

- Free ODM-XML per standard per quarter. The SPA's file API is an S3 `ListObjectsV2` proxy
  (`/ftp1/folder?folder=<prefix>`); a narrow prefix avoids pagination.
- No separate "current" entry (the undated file equals the newest archive); `"current"` is
  only an alias resolved to a real date, so caches key by date.
- NCI moved SDTM into `Archive/SDTM/` on 2026-11-06: list both `Archive/` and
  `Archive/{std}/`, keep the real S3 key. The versions cache has a `layout` number; an empty
  list counts as a miss. 24 h TTL.
- Releases are downloaded once and kept forever (a published release never changes).
- NCI dialect: every term is `EnumeratedItem`; text is in `nciodm:` children; C-code and
  extensibility are attributes. `iterparse` with clearing (25 MB file); a small index JSON
  per release.
- `to_ct_csv` writes a DSB-style CT CSV that `standard_csv` reads unchanged (test-pinned),
  saved into the standards folder.

### 2.2 Local standards folder (`cdisc/local_standards.py`)

- A folder of CDISC CSV exports the user maintains by hand; never downloaded.
- Per tree: `standards.yaml` `standards_folder:` (absolute or tree-relative, no default),
  an editor pointer never emitted. The module takes the folder path; it doesn't resolve it.
- `_safe_csv` rejects paths outside the folder.
- **DuckDB cache** (`cdisc/csv_db.py`, `<tree>/.cache/standards.duckdb`, self-ignoring): one
  table per CSV plus `_search_index` (lowercased blob + original row map). Rebuilt per file
  on size/mtime change; `_SCHEMA_VERSION` bump wipes it. One connection per db under a
  process-wide lock (connect costs ~12 ms, queries <1 ms); `close_all()` on shutdown, tree
  switch and after each test. Falls back to streaming when duckdb or a CSV fails.
- "Create this folder" appears when the path is set but missing.

### 2.2a Scaffolding and CT-aware editing

- `StandardDef.standards_file:` - local pointer to the CSV a standard comes from; declared
  because models are `extra="forbid"`, never emitted.
- `standard_csv.py` tells IG tables (unit column `Dataset Name` / `Domain` /
  `Data Structure Name`) from CT lists (empty `Codelist Code` = header). `Char`→text,
  `Num`→integer, Req/HR → mandatory. SDTMIG gives codelist C-codes only; resolved against
  attached CT.
- Scaffolded `class:` is mapped to the XSD enumeration (`xsd_class`); off-list text is kept
  so the editor flags it.
- `standard_scaffold.py`: create datasets / codelists (rename, term subset) from a standard,
  create referenced-but-missing codelists, IG variable search ("+ Add variable(s) from
  standards" adds client-side; the user saves), and per-dataset hints. ADaM templates match
  `xx`/`yy`/`zz` = two digits, other lowercase runs = 1+ digits.
- **Term editor**: attached CT drives datalists and auto-fill; a non-CT code sets the
  per-term `extended:` (not the list-wide flag). Matching is **case-sensitive** (ODM
  `CodedValue`).
- **Variable codelist vs IG** (`codelistStandardCheck`): amber when missing or different.
  Same = matching slug or matching `nci_code` (accepts sponsor subsets). A warning, since
  sponsors may deviate.
- Codelist kind select: CodeListItem / EnumeratedItem (adds/strips `decode`) / external /
  linked.
- **Linked codelists** (`codelist_links.py`; model is core §7.6): candidates ranked by name
  pair then overlap. `adopt` copies target values into source decodes by C-code (CT decodes
  are NCI preferred terms, not submission values). Both files are validated before writing.
  Unlink writes the derived terms in. Link/unlink are two-file server writes, so the select
  opens a dialog. `linked_to:` counts as a reference for usages and rename.
- Every `def:DocumentRef` edits pages too (`pagesControl`: `4 5` / `112-114` /
  `section2.1`).

### 2.3 Standards window (`/cdisc-viewer`)

A separate named window, since both sources are machine-wide. Two tabs (CT, folder).
- One release select per standard; picking one not on disk downloads it. Nothing
  auto-downloads.
- Hash routing with `replaceState` (no useful Back stack).
- The codelist filter ranks exact matches first; it survives a release switch and resets on
  a standard switch.
- Search as you type (~30 ms DuckDB scan). Cells clamp to 3 lines. The pane scrolls the
  table so the sticky header works.
- Routes are thin wrappers (`ValueError`→400, not found→404, `NciEvsError`→502/404).
  `/static/` is `no-store`.
