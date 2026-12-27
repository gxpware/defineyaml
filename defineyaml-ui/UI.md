# defineyaml-ui - the web editor

`define` / `define edit` start a local editor over a define/ tree (options:
[CLI.md](../defineyaml/CLI.md); CT subsystem: [LOCALCT.md](LOCALCT.md); why:
[design log](CLAUDE.md)). Localhost only; each run is reachable
only through the link it prints ([CLI.md](../defineyaml/CLI.md), `define edit`).

## Basics

- Every object kind in the sidebar, edited as a form (or raw JSON via **Form / JSON**).
  Save keeps comments, key order and untouched fields.
- No tree open → launcher (Recent / Browse / Create / **Import define.xml**). **Switch…**
  in the sidebar header opens another tree without a restart. Import writes a new folder
  in the browsed location (an existing non-empty one is refused) exactly as
  `define import` does, and shows the importer's report before opening the tree.
- **Overview** (click the study name): object counts, unused counts, Check / define.html /
  define.xml, and the last check's error and warning counts. Datasets and analysis results
  need no reference, so they are never "unused".
- The sidebar collapses (« / », remembered); below 900 px it starts collapsed and opens over
  the editor. Comments, where clauses and value lists show a description, condition or
  variable summary after the file name, which the filter matches too.
- A URL naming an object the tree doesn't have says which one is missing.
- **Filter** (Ctrl/⌘+K or `/`): narrows the sidebar; Enter opens the first match.
- The URL holds the open object (`#/datasets/dm`): reload, links and Back/Forward work.
- **Ctrl/⌘+S** saves; optional autosave. Leaving with unsaved edits asks first.
- Tables with 12+ rows get **Filter rows**. Name and row actions stay visible when
  scrolling sideways.
- **Preferences** (foot of the sidebar, and the start screen): define.html stylesheet;
  light, dark or the system's setting; and for the open tree autosave, helpers and version
  control. Each applies at once.
- **Help** (also `?`) and **About** are next to it: first steps, what to do when something
  goes wrong, a glossary, shortcuts, version and licences. Facts first, then a joke.

- **Helpers**: at the foot of the sidebar a 🦡 badger (rules) or 🦝 raccoon (mess, next
  steps) gives a tip about what's open; **Next tip** cycles. The Check dialog adds one
  line above its results. **Hide** turns both off, and the jokes in Help and About
  (remembered per tree); **Show
  helpers** on the overview brings them back. They never change or replace a message.

## Checking and output

- **define.html ↗ / define.xml ↗** build the tree on demand. A broken reference shows
  the same error `define build` prints. define.xml is served as `define.xml` (Save As
  keeps the name); its `xml-stylesheet` PI resolves when it names a bundled stylesheet,
  so a browser that still runs XSLT renders it (Chromium 159 doesn't: use define.html).
  A picker, also in **Preferences**, chooses the stylesheet: **Periodic** (default:
  datasets as periodic-table tiles, search, filters, codelist previews, dark mode),
  **Classic** (the CDISC one) or any other self-contained XSLT 1.0 file in
  `src/defineyaml/stylesheets/`. The choice is remembered per user, for both editors; the
  stylesheet define.xml itself names is `odm: stylesheet`.
- **Check define.xml** saves, then reports build errors, XSD errors (with the object's
  OID) and lint findings, each linking to the object, grouped by severity and rule, with a
  filter for long lists. XSDs are found in a checkout,
  otherwise set `DEFINEYAML_SCHEMA_DIR`; without them it says validation didn't run.
- The last result stays until another tree is opened or the page reloads: count badges in
  the sidebar (red = errors, amber = warnings), a **Problems** panel on each object (a
  finding about a variable jumps to its row) and counts on the Check button. After a save,
  rename or delete it says it predates the change. It is never re-run automatically.

## Editing

- **Every Define-XML field has a widget.** Closed schema enumerations are drop-downs, their
  values served from core `ct.py` (tested against the XSD); an off-list value already in a
  file shows red. Data Type and Method Type offer the Define-XML 2.1 values and flag
  other ODM ones amber. Clearing a field removes its line; empty
  optional lists aren't written. Every object has **Advanced - OID override**.
- **Datasets**: metadata starts collapsed when there are variables. Variables are a
  table; **⤢** opens one variable as a full form (Previous/Next, Alt+↑/↓); **⚙ Columns**
  shows, hides and reorders columns (saved per tree). Rarely used columns are hidden by
  default.
- **Variables**: several origins allowed; the origin dialog shows Predecessor or
  Description by type and flags a Collected Investigator/Subject origin with no CRF page.
  **+ cite several documents / page references** switches an origin to a document list
  (it goes back to the single form on close when one plain reference is left). Hidden
  columns add **Aliases** (e.g. a long SAS name) and **Role Codelist**.
- **Datasets**: Class may be blank only for a non-standard ADaM dataset (amber otherwise).
- **Translations** ([XMLYAML.md](../defineyaml/XMLYAML.md) §7): under each text (in the
  variable's **⤢** form, the origin dialog, a term's card) a **Translations** list of
  field, language and text; closed while empty. A row missing a language or text isn't
  saved, and says so. Study has **Language** (of the plain texts) and **Schema Location**.
- **Reordering** (▲/▼ or drag) changes OrderNumber / term order. Dragging datasets in the
  sidebar sets `dataset_order:`.
- **Codelists**: kind = with Decode / without Decode / external dictionary / linked. The
  codelist fields (Description, NCI code, Standard, Comment, Aliases, …) apply to every kind,
  and switching to external keeps them; external adds Href and Ref. Label is editor-only.
  Click a column header to sort the terms (this really reorders them). **Rank = row
  order** numbers them; **Clear ranks** removes them.
- **Linked codelists** ([XMLYAML.md](../defineyaml/XMLYAML.md) "Linked codelists"): pick
  *linked* or **Link to…**. Likely partners are listed first, and a preview shows each
  value and any dropped terms. CDISC TEST/TESTCD pairs can copy values into the
  source's Decodes. A linked list is read-only, with **Change source…** and **Unlink**
  (which keeps the values).
- **Where clauses**: *Applies when* = a named where clause or conditions on the entry
  (AND), or on a value-list entry **any of several alternatives** (OR - one
  `def:WhereClauseRef` each). Value lists have a Description, and each value's item a
  **Key Sequence** and *Same As* (reuse another item's definition).
- **Where clause builder**: a condition's Values are chips with an input that suggests
  the variable's codes and decodes - from its codelist in the tree (a linked one's source
  decodes), else from the CT codelist its attached standard names for it, else free
  text. **☰** ticks values from the whole list; a second value switches EQ/NE to
  IN/NOTIN; a value outside the codelist is amber (codes are case-sensitive). A line
  under the conditions reads the clause back, with decodes. Using more than one dataset turns **Join comment** red until set; the same
  goes for named clauses and multi-dataset analysis results.
- **Analysis results**: output documents (one or more), datasets (variables; all records /
  named clause / conditions), join comment, documentation, programming code (inline,
  program files, or both). Any document reference can hold several page references (**+ several**). Reason and
  Purpose suggest the ARM values.
- **Page type**: *auto* follows the pages (numbers and ranges are PhysicalRef, names
  NamedDestination); set it only for the exception. A literal item reference in a
  Variables list reads `oid:…`.
- **References**: variable fields suggest saved `DATASET.VARIABLE` names and flag unknown
  ones amber. Comment and where-clause fields double-click to search or create. Each
  object lists what uses it.
- **Rename / Duplicate / Delete** (**⋯** menu): rename updates every reference across the
  tree, and refuses names that are taken. A variable's **✎** renames it everywhere, and
  so does **✎** on a saved Documents or Standards entry. Saving a changed Name is a
  rename (autosave leaves it pending). Duplicate drops `oid:` overrides. Not updated:
  `{oid:}` refs; value-list entry names.

## Version control

For a tree inside a git or Subversion working copy, using the installed `git` / `svn`.
Nothing is shown otherwise; **Version control…** on the overview says why. Everything
automatic is **off** until switched on, per user and tree:

| Setting | On |
|---|---|
| Commit automatically | every change (save, delete, rename, copy, link, reorder, scaffold) is one commit with a message saying what changed. With svn a commit goes to the server. |
| Pull / Update automatically | when the tree is opened and after each save |
| Push automatically (git) | after each save |
| When both sides have commits (git) | Fast-forward only (default) or Merge |
| When the same lines changed | Ask me (default), Keep mine or Take theirs |

- **Autosaves** are committed as one: at the next Save or change elsewhere, after a minute
  without edits, or on leaving the tree or quitting.
- The **status line** in the sidebar shows the branch, commits to push (↑) and pull (↓),
  uncommitted files, and a word when something needs attention. Its menu: **Sync now**,
  **Commit now**, **History of the tree…**, **Settings…**, **Resolve conflicts…**.
- A save is reported as saved even if the commit fails (a hook, say); git's own words
  are shown beside it. Automatic syncs never open a dialog; they mark the status line.
- **After a pull** the sidebar and the open object are reloaded. An object with unsaved
  edits is left alone: **Reload** drops them, **Keep mine** lets the next Save replace the
  new version. The server refuses a save made without that choice.
  The same happens, with or without version control, if someone else saved the object
  after you opened it.
- **History** (on an object): who, when, the message, and each change as where / before /
  after; the full YAML of a version; uncommitted changes first. Follows renames.
  **Restore this version** brings the file back, comments included; refused while the
  object has unsaved edits.
- **History of the tree**: each commit's message and the objects it added, changed,
  renamed or deleted. An object still there opens its own history; a deleted one has
  **Restore**, which asks first and brings the file back as it was before that commit.
- A new or imported tree is not committed by itself. With automatic commits on, a save
  still commits only what it changed; **Commit now** commits the rest as "Add the define
  tree".
- **Passwords** are never asked for, in a window or otherwise, and never shown: use a git
  credential helper, an ssh agent, or svn's stored login.
- **Conflicts**: one entry per file with who changed it on each side, when, and what.
  Nothing is applied until every file has a side and **Apply** is pressed.

## Standards & CT

The sidebar's **Standards & CT browser** opens a separate window (one per machine, not per
tree), with two tabs; the URL hash keeps your place.

- **Controlled Terminology** (NCI EVS: SDTM, ADaM, SEND): one release select, on disk
  first. Picking a release you don't have downloads it (cached forever). A chip flags
  newer releases; ↻ re-checks. The codelist filter puts exact matches first. **Save to
  standards folder** writes the release as a CT CSV.
- **Local standards folder**: your own CDISC CSV exports (read-only). The path is
  `standards.yaml` `standards_folder:` (per tree, no default); **Create this folder** if
  it's missing. Search as you type; files open as filterable tables.

With a standards folder and a `standards_file:` on a standard:
- **"+" → From standard** creates a dataset with all the standard variables (Char→text,
  Num→integer), or codelists from CT (rename, keep a term subset, optionally linked), plus
  one-click creation of every referenced but missing codelist.
- **+ Add variable(s) from standards**: search every attached IG and add picks (SAS
  name and Role filled in; review, then save).
- A dataset matching a standard gets Codelist/Role suggestions and an **ⓘ Standard**
  link per variable. ADaM templates match (`TRT01PN` ↔ `TRTxxPN`). The Codelist cell
  turns amber when it differs from the standard; a renamed/subset list with the same
  NCI code counts as the same.
- **CT-aware terms**: Code/Decode autocomplete and fill the row. A non-standard code is
  marked Extended with its NCI code cleared. Codes are case-sensitive.
