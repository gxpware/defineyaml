# defineyaml-ui - the web editor

`define edit` (and a bare `define`) start a local web editor over a define/ YAML tree.
Command options are in [`../defineyaml/CLI.md`](../defineyaml/CLI.md); the CT / standards
subsystem in [`LOCALCT.md`](LOCALCT.md); design decisions in [`CLAUDE.md`](CLAUDE.md).

Install: `uv sync --all-packages` (workspace), or `pip install ./defineyaml ./defineyaml-ui`.


Starts a local web editor (FastAPI + a dependency-free vanilla-JS frontend,
`defineyaml-ui/src/defineyaml_ui/`) over the file tree: browse every object kind in the
sidebar, edit it in a structured form (or switch the header's **Form / JSON**
control to edit it as raw JSON), Save writes back through `ruamel.yaml`'s round-trip mode
so comments, key order and untouched fields survive - the same guarantee
`define fmt` is built on ([core CLAUDE.md](../defineyaml/CLAUDE.md) §1). No auth; it's a localhost-only tool.
Opening a tree here also adds it to the Recent list a bare `define` (above)
offers.

If `--source` isn't a directory (the default `define/` doesn't exist, or a
typo'd path), `define edit` doesn't error - it starts on the same launcher a
bare `define` shows, so you can pick or create a tree from the browser. And
once a tree is open, **Switch…** (beside the tree's path in the sidebar
header) switches to a different one without restarting the server.

**Finding your way around.** With nothing open, the editor shows an
**overview** of the tree: how many objects of each kind it holds, how many
nothing references ("unused"), and buttons for Check / View define.html /
View define.xml. Clicking the study name in the sidebar returns to it. The
sidebar's **filter box** (Ctrl/⌘+K, or `/`) narrows every group to the
objects whose name, label or file name contains the text; Enter opens the
first match, Escape clears it. Study, Standards and Documents sit together
under one *Study* group; each other group shows its count. The open object
is in the address bar (`#/datasets/dm`), so a reload stays on it, a link
opens it directly, and the browser's Back/Forward step between objects
you've visited. **Ctrl/⌘+S** saves. Moving to another object (sidebar,
"Used by" links, Back, a Check-panel link, "+" for a new one) with unsaved
edits asks first - Discard or stay.

Tables with 12 or more rows (a dataset's variables, a codelist's terms)
get a **Filter rows** box; reordering is paused while a filter is on. In
wide tables the row handle, the Name column and the row actions (duplicate ⧉,
remove ✕, ...) stay in view while scrolling sideways. The editor follows the
system's light/dark setting.

**A dataset** opens with its metadata collapsed to a one-line summary when it
has variables (expanded when it has none); the toggle sticks for that dataset
until reload. Its **variables** are always a table - no card view. Each row's
**⤢** opens every field of that one variable as a form, hidden columns included,
with Previous/Next (Alt+↑/↓) to step through the rows the filter shows.
**⚙ Columns** shows, hides and reorders columns (Name stays first); the layout is
saved per tree with the other editor preferences. Default order: Name, Label,
Type, Length, Codelist, Standard, Origin, Mandatory, Role, Method, Comment,
Value List, Display Format, Significant Digits; SAS Field Name, Same As,
Non-standard, No data and OID override are hidden until shown. Other lists
(terms, documents, ...) keep the Table/Card view toggle.

**A codelist's terms** sort by clicking any column header (ascending, then
descending; blanks last). Sorting really reorders the terms, because row order is
the order define.xml lists them in. **Rank = row order** sets Rank to 1, 2, 3…
in the current order. **Clear ranks** removes them all.

**Linked codelists** keep a paired list (LBTEST with LBTESTCD, TRT01P with
TRT01PN) in one place: the linked list's values are the other list's Decodes
([XMLYAML.md](../defineyaml/XMLYAML.md), "Linked codelists"). Pick *Values from
another codelist's Decodes* as the Codelist kind, or **Link to…**, to choose a
source. Likely partners come first, matched by name (`X` with `XCD`/`XN`), by
values, or by NCI codes. A preview shows what each value becomes and which terms
would be dropped. When the two lists match by NCI code but are spelled differently
(a CDISC TEST/TESTCD pair), linking can first copy this list's values into the
source's Decodes. A linked codelist shows its values read-only, with a link to
the source, **Change source…** and **Unlink**. Unlink copies the current values in
as the list's own terms. The source codelist lists the codelists linked to it.
In the CT *New codelist* dialog, a pair picked together (or whose partner is
already in the tree) is offered linked, ticked by default.

The sidebar's **define.html ↗** and **define.xml ↗** links
build the current tree on demand and open it in a new browser tab -
`GET /api/render/xml`/`GET /api/render/html`, the same linker pass and XML
emission `define build` runs, plus (for HTML) an XSLT transform through the
vendored CDISC stylesheet (`src/defineyaml/stylesheets/define2-1.xsl`, from
https://github.com/lexjansen/define-xml-2.1-stylesheets, MIT-licensed). A
tree with an unresolved reference or a naming collision returns a 422 with
the same message `define build` would print, rather than a broken page.

**Check define.xml** (sidebar) saves pending edits, then reports in one panel:
whether the tree builds, whether the built define.xml is valid against the
Define-XML 2.1 / ARM 1.0 schema (each error with the OID of the object it's in),
and every `define lint` finding with a link to open the object. Schema validation
needs the Define-XML XSDs: found automatically in a source checkout, otherwise set
`DEFINEYAML_SCHEMA_DIR` to a `define-xml/schema` folder - without them the panel
says validation didn't run rather than reporting the file valid.

**Every Define-XML field has a form widget** - Raw JSON is a fallback, not a
requirement. Fields the schema restricts to fixed values are drop-downs: a
standard's Name and Publishing Set, a dataset's Class, a subclass. A value already
in a file that isn't allowed still shows, outlined red. Datasets edit subclasses,
aliases, *Non-standard* and *Has no data*; variables (and value-list items) edit
*Non-standard* and *No data*; codelists and individual terms edit aliases (the
NCI C-code stays in NCI Code) and a term's Description. A variable can have
more than one origin ("+ Add another origin" in the origin dialog - rare, for
values that come from different sources); the dialog shows the Predecessor or
Description field to match the origin type, and flags a Collected origin from
the Investigator or Subject that cites no CRF page. The study editor sets the
document's Context (Submission / Other) and an optional comment on the define as
a whole; a dataset can set its SAS Dataset Name when that differs from its Name.
Document fields suggest the documents in Documents. Every object has an **Advanced - OID override**
section, blank by default (the OID is derived). Standard references on datasets
and codelists suggest the standards defined in Standards; Comment fields
double-click to search or create. An analysis result with no analysis dataset is
flagged - define.xml requires one. Clearing a field removes its line from the
YAML, and an optional list left empty isn't written.

**Rename and duplicate.** Every object (except the study, standards and documents
files) has **Rename…** and **Duplicate…** in its header's **⋯** menu (with
Delete…). Rename changes a dataset's
or codelist's Name, and/or any object's file name (a `/` makes a subdirectory), then
updates every reference to it across the tree so it still builds. Methods, comments
and where clauses are referenced by their file path, so renaming the file is how you
rename them. In a dataset's variables list, the **✎** on a saved variable renames it
and updates `DATASET.VARIABLE` references, `keys:`, value lists, analysis-result
variables and Predecessor origins. Pending edits are saved first. A rename refuses a
name or file that's already taken. `{oid: ...}` references aren't touched. Editing a
saved dataset's or codelist's **Name** field and pressing **Save** is the same rename
(the file name follows when it was derived from the name); autosave saves everything
else and leaves a Name change pending until Save. Duplicate
opens an unsaved copy under a new file name (and a new Name, where the name is the
identity), with `oid:` overrides dropped so the copy can't collide with the original.

**Reference suggestions.** Fields that point at a dataset variable (Same As,
Parameter, a condition's Variable) suggest every saved `DATASET.VARIABLE`
(`DATASET.VARIABLE.ENTRY` for value-level items) and flag, in amber, a name that
doesn't exist. Value List, an analysis dataset and the value-list editor's
Dataset/Variable suggest what exists. A named where clause double-clicks to search or
create, like Comment. Keys, an analysis dataset's Variables and the Annotated CRF /
Supplemental Docs lists flag names that aren't variables or documents.

**Where clauses.** A value-list entry's *Applies when* switches between "a named
where clause matches" (a reference to a file under `whereclauses/`) and "these
conditions match" (a condition table on the entry itself, saved as an inline
`where:` list); switching back and forth keeps what each side held. Conditions
always combine with AND. When the conditions use variables from more than one
dataset, the **Join comment** field turns red until it names a comment
explaining how the datasets are joined - the Define-XML rule `define build`
enforces ([XMLYAML.md](../defineyaml/XMLYAML.md)). The same check runs on a
named where clause's own Join comment and on an analysis result's Join Comment
(more than one analysis dataset). Datasets are counted from `DATASET.VARIABLE`
references; an `oid:LITERAL` condition isn't counted here (the build still
counts it).

**Analysis results.** Each result edits its analysis datasets (dataset,
variables, and which records: all, a named where clause, or conditions written
there), the join comment needed when it uses more than one dataset,
documentation (description plus an optional document and pages), and
programming code (context, then either the code itself or a reference to a
submitted program file). Analysis Reason and Purpose suggest the ARM
standard's values but accept your own. Conditions written on an analysis
dataset can't carry a join comment; if they use more than one dataset the
editor says so and points you to a named where clause.

Drop additional `*.xsl` files into `src/defineyaml/stylesheets/` (a restyled
fork, a sponsor's house variant - each must be self-contained XSLT 1.0, same
as the bundled one) and a small stylesheet picker appears under the
define.html link; with only the bundled stylesheet present it stays a plain
link. `GET /api/render/stylesheets` lists what's available;
`GET /api/render/html?stylesheet=<stem>` renders with a chosen one (unknown
name → 400).

The dataset list in the sidebar can be dragged (or moved with ▲/▼ buttons)
into whatever order matters for a review - the ItemGroupDef sequence
`define.html` is read top to bottom in - writing `study.yaml`'s
`dataset_order:` (`PUT /api/datasets/order`). No other kind's list reorders:
every other kind's document order is cosmetic, since each object is
independently OID-referenced rather than read in sequence.

The sidebar's "Standards & CT browser" link opens a separate window (`/cdisc-viewer`,
[CLAUDE.md](CLAUDE.md) §2) - a local-first lookup for Controlled Terminology and standards
metadata, independent of any one `define/` tree (so a window, not a tab).
Two tabs, each a toolbar over a list pane and a detail pane; the URL hash
(`#ct/SDTM/2026-09-25/CL.C66742.NY`, `#folder/<path>`) keeps the place across reloads.

**Controlled Terminology** - NCI's free, no-key CT export (`evs.nci.nih.gov`), one
ODM-XML file per standard (SDTM, ADaM, SEND) per quarterly release. Pick the standard,
then a release from one select: releases already on disk first, then every other dated
release (back to 2011, with size). Picking one not on disk downloads it - cached
indefinitely per `(standard, date)` under `~/.cache/defineyaml/cdisc/nci-evs/`, never
re-fetched. The newest release on disk opens by default; a chip flags a newer one
available, and ↻ re-checks NCI (the listing is otherwise cached 24h). Codelists filter
by submission value, name or C-code (exact matches first, Enter opens the top one);
terms filter within the open codelist. If a local standards folder is configured for
this tree, **"Save to standards folder"** converts the open release to a
CDISC-DSB-style CT CSV at `terminology/<standard>/<STANDARD>_CT_<date>.csv` there -
ready to scaffold datasets and codelists from, like any hand-downloaded export.

**Local standards folder** - a directory of CDISC CSV exports you maintain by
hand (variable tables, CT term lists, CDASH, QRS supplements); new versions are
yours to add as CDISC publishes them, this only reads. The path is **per-tree** -
`standards.yaml`'s `standards_folder:` (absolute, or relative to the `define/`
tree), set in the Standards editor or the Standards window, no default. If the
path is set but the folder isn't there yet (a hand-edited `standards.yaml`, a
cloned or moved tree), a **"Create this folder"** button next to the warning
`mkdir -p`s it. Files are
grouped by the folder's own layout (filterable by name); the toolbar's search scans
every CSV as you type, showing up to 8 hits per file with blank columns hidden - a
file's heading opens it filtered to the query. An open file is a paginated,
row-filterable table (cells clamp to 3 lines, click a row to expand) plus a raw-CSV
link. Browsing and searching run off a DuckDB cache at
`<tree>/.cache/standards.duckdb` (one table per CSV, rebuilt for a file only when
its size or mtime changes) so a big CT export isn't re-parsed on every request;
`.cache/` is disposable and git-ignored. Without `duckdb` (a `defineyaml-ui` dependency) it
falls back to streaming the CSVs directly.

**Scaffold from a standard** - set the folder above, then give a `standards.yaml`
entry a `standards_file:` (the "+ Add standard from local folder" button sets it,
or type the path in the Local CSV field). Then the datasets and codelists sidebar
"+" offer *From standard*: pick an SDTM domain / ADaM structure to create a dataset pre-filled
with all its standard variables (types default `Char`→text / `Num`→integer for
you to refine), or pick codelists from a CT export - each of which you can
**rename** and **trim to a subset of its terms** before creating (a No/Yes
codelist reduced to just `Y`, say) - plus a one-click "add every codelist a
dataset references but that doesn't exist yet".

The datasets editor's variables list also has **"+ Add variable(s) from standards"**
- an overlay listing every variable of every attached IG standard, filterable by
standard, by domain / structure, and by a substring over name / label / CDISC
notes; tick as many as you want and they're appended to the dataset (client-side,
review then save). Added variables get their **SAS Field Name and Role**
pre-filled from the standard.

When the open dataset corresponds to a domain / structure in an attached
standard, the **Codelist and Role fields suggest** that standard's values for
each variable (a `<datalist>`, keyed on the variable name), and every described
variable gets an **"ⓘ Standard"** link that opens an overlay with the standard's
full definition (label, type, core, role, codelist, notes). ADaM templated names
like `TRT01PN` match the IG's `TRTxxPN` - a 2-letter lowercase run (`xx`/`yy`/`zz`)
is two digits, a single letter (`y`/`z`/`w`) is one or more. Role suggestions need
an SDTM/CDASH IG (ADaM IG CSVs carry no Role column); the note above the list says
which fields actually have values. A variable's **Codelist turns amber** when the
standard names a codelist and the variable has none, or references a different one.
A renamed or subset codelist (`NY_Y_only`) counts as the same one if its NCI Code
matches the standard's.

With a CT file attached, the **codelist term editor** gains autocomplete: Code
and Decode suggest from the standard, picking one fills the rest of the row, and
a Code the standard doesn't have is auto-flagged Extended with its NCI Code
cleared. Opening a codelist aligns its existing rows to the standard.

The CDISC Library API client this page began as is retired - see CLAUDE.md
§2. Every `/static/` asset is still served `Cache-Control: no-store` so this
actively-edited page can't get stuck showing an old script in a reused
window.
