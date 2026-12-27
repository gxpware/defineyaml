# defineyaml-ui - design log

Why the editor and the CT browser work the way they do. What they do: [UI.md](UI.md),
[LOCALCT.md](LOCALCT.md). "Core §N" = [core design log](../defineyaml/CLAUDE.md). The modules named here other than
`server`, `serve`, `access` and `vcs_web` are in
[`defineyaml_editor`](../defineyaml-editor/CLAUDE.md), shared with the desktop editor.

## 1. Editor

### Saving

- **A save sends the whole object; `tree._merge` folds it into the file's ruamel node.**
  Untouched keys and items keep their comments and style. Items are matched by
  `name`/`code`/`context`, or by content when they have no identity (conditions,
  document refs). A row nothing matches (renamed) is merged into the row at its position
  when the list length is unchanged, and unchanged strings keep their quotes (2026-12-26:
  editing one value rewrote its row in block style and unquoted its neighbours). Each saved
  node is used once: rows may share a name (two `CDISC/NCI`
  standards), and merging both into one node saved one row twice. Fields with no widget survive because nothing removes them.
- **Blank keys on disk stay** (`state.loaded` baseline). Pruning every null deleted
  `standard:  # explanatory comment` lines on unrelated saves.
- **Indent style is kept** (`yaml_io.uses_indented_sequences`): ruamel has one sequence
  indent per document, and the canonical one re-indented hand-written lists.
  `test_save_layout.py` pins a no-op save as byte-identical.
- **The model is the only gate.** Live field checks are hints for things the model
  allows but are still wrong (blank class, off-spec names, 40-char labels).
- **Closed XSD enums are selects, not `Literal`s**: a `Literal` would stop a tree that
  already holds a bad value from opening, so it couldn't be fixed. The Check panel
  (lint + build + XSD) catches the rest. Enum values live in core `ct.py`, tested
  against the XSD.
- **`tree.py` caches parsed files** by mtime + size (opening an object: 1 s → 35 ms on a
  157-file tree). It hands out copies; saves always re-read.

### Structure

- **Plain scripts, not ES modules** (`static/app/*.js`, ordered in `index.html`): one
  shared scope, no imports, no build step. Load order matters; `boot.js` goes last.
- **Launcher**: Browse runs server-side, because a browser can't return a real path.
  Switching trees swaps `app.state.root` in place. **Import** is the exception: the
  file picker can read the define.xml but not give its path, so it's uploaded as the
  raw body (no multipart dependency). The importer `rmtree`s its destination, so the
  route refuses an existing non-empty folder; its printed report is captured
  (`redirect_stdout`, acceptable on a single-user server) and shown before opening.
- **A run has a secret** (`access.py`, `serve.py`, 2026-12-26). On a shared machine the
  second user's `define` failed on the fixed port and then opened the *first* user's
  editor, writing files as them. A free port alone would only have hidden that any local
  user can call the server, and that DNS rebinding let web pages in.
  - *Socket bound before the browser opens*, so the browser can't reach someone else's.
  - *Cookie, not a header*: define.xml / define.html and the CT window are plain links.
    Browsers share cookies between ports, so the name has the port. For the same reason
    another program on localhost that you visit receives the cookie (Jupyter has the
    same limit); it dies with the run.
  - *The browser gets a private redirect file*: other users can read command lines. On
    Linux it's in the home folder because snap browsers can't read /tmp or hidden folders.
  - *`Host`*: loopback names, `--host`, this machine's name and any IP address; not the
    port, which differs through an SSH tunnel.
  - **Rejected**: Unix socket (browsers can't open one), accounts in the app (one shared
    process would bypass file permissions; use JupyterHub or similar per user).
- **Cross-origin writes are refused** (`same_origin_writes` middleware): the launcher
  writes to any folder by design, and a page on another localhost port is same-site, so
  the browser adds the cookie to its no-preflight POST (text/plain body, query params).
  Non-GET requests with a foreign `Origin` or `Sec-Fetch-Site: cross-site` get 403.
  CodeQL's path-injection alert on `_new_tree_dir` stays: arbitrary local paths are
  the feature; it is dismissed as "won't fix", not sanitised away.
- **define.xml's stylesheet PI**: its href is relative to where the file is published
  (e.g. `../../stylesheets/define2-1.xsl`), so from `/api/render/xml` it lands anywhere
  under the server. Any `*.xsl` path whose file name is a bundled stylesheet serves it;
  the XML itself stays byte-identical to `define build`.
- **Where prefs live**: recent trees in machine-wide `config.json`; view, autosave and
  columns in per-tree `editor-state.json`. Neither is tracked content.
- **Full path in the header, never truncated**: it's the only way to tell two tabs apart.
- **Every navigation goes through `navigateTo()`**: before that, several paths dropped
  unsaved edits silently.
- **In-page dialogs** instead of `alert`/`confirm`/`prompt`: native ones block, and can't
  validate inline.

### Helpers

- **One UI-independent module** (`helpers.py`: `tips_for(context)`, no web imports): a
  second front end shows the same advice instead of growing its own copy. The caller
  sends what it already knows (object, unsaved, unused, check counts), so the function is
  pure and `POST /api/helpers` reads and writes nothing (POST only for the body size).
- **Rules**: every tip names the repo document its claim rests on (`source`); at most
  160 characters; emoji and text only. Tips never replace or
  reword a real message, never appear in confirm or delete dialogs, never block, and
  never reach YAML, define.xml or define.html.
- **Voice**: sarcastic, ironic, darkly humorous, with film quotes, because this should not
  be another boring corporate app. The fact comes first and must stay true without the
  joke. Never joke about trial subjects, adverse events or self-harm, never blame the user, never
  suggest hiding anything from a reviewer.
- **Random start** among the general tips, so a page doesn't repeat its joke on every
  visit; a tip about the object's current state always goes first.
- **Not per keystroke**: asked after navigation, save and check, and once when the object
  turns unsaved; an unchanged context isn't sent again. No `aria-live`, so navigation
  isn't narrated.

### Preferences, Help and About

- **Texts in one UI-independent module** (`manual.py`), like the helpers and with their
  voice rules. Fact and joke are separate fields, so plain mode (helpers off; the desktop's
  manager theme) drops every joke and loses no fact (`test_preferences_manual.py`).
  Shortcuts are not in it: the desktop lists its real menu actions, which can't go stale.
- **Preferences are per machine** (`preferences.py`, config.json), not per tree: a
  stylesheet is a matter of taste, not of the study. Autosave, helpers and version control
  stay per tree. A value that no longer exists reads as the default and is not deleted.
- **Light or dark is written into the page by the server** (`data-appearance`) and resolved
  by `appearance.js` before the CSS loads. Rejected: fetching it at start (the page flashes
  in the wrong one) and localStorage (each run may use another port, so another origin).

### References and renames

- **"Used by" scans raw YAML, not the linker** (`usages.py`): the linker needs the whole
  tree valid, so one typo would blank every panel. It matches with core's slug functions,
  so it agrees with a build.
- **Rename rewrites references** (`rename.py`) on each file's ruamel node, so comments
  survive. It has its own scanner because it needs every matching string, not just which
  objects. Documents/standards entries rename through **✎** (`rename_entry`), not by
  editing Name: a save matches list items by name, so it can't tell a rename from
  delete + add. A DocumentRef's `ref:` is rewritten, an external codelist's `ref:` (a
  dictionary instance, same key) is not. Not covered: value-list entry names.
- **Saving a changed Name renames.** Autosave doesn't, or it would rewrite the tree on
  every typing pause.
- **Where clause values come from the server** (`where_values.py`, `/api/where/values`),
  not the client's refs cache: it needs the codelist's terms, linked expansion and the
  standards' CT, which the client doesn't hold. Tree codelist first, so the picker offers
  what the build will check against; the standard's CT only fills the gap before a
  codelist exists. Off-list values are amber, not blocked: extensible CT and sponsor
  values are legitimate.
- **Value-list `comment:` shows only for inline conditions**: core ignores it on a named
  clause, so editing it there would do nothing.

### Lists

- **Reordering is content** (core §3): position is OrderNumber. Buttons and drag share
  `moveItem()`. Only datasets reorder in the sidebar - other kinds' order is cosmetic.
- **Table and card views take the same field specs**, so neither can edit less than the
  other. Variables are table-only, with a details modal: cards on 150 variables were a
  wall.
- **Optional nested objects are attached only once filled** (`lazyObject`,
  `optionalList`), so open → save never writes `{}` or `[]`.
- **Trap**: re-rendering inside a `change` event drops focus to `<body>`.
  `rerenderKeepingFocus` defers and restores it.

### Check results

- **Kept in client state, never re-run automatically** (`check.js`): the check builds and
  validates the whole tree, too slow to repeat per edit. Any write (`apiSend`) marks the
  result stale rather than dropping it; opening another tree reloads the page.
- **Row jumps need the server's `variable`**: `/api/check` matches a finding's
  `DATASET.VARIABLE:` prefix against the dataset's real names, so the client parses nothing.

### Unused, and the sidebar

- **Datasets and result displays are never "unused"** (top-level content): orphan kinds
  are those lint reports, plus value lists.
- **A missing object keeps its URL**, so a reload says again what's missing.
- **Narrow windows overlay the sidebar**; squeezing left the variables table unusable.

### Version control

Engine: core §9; `versioning.py` is shared by the editors; `vcs_web.py` is the web side.

- **Recorded by default** (`recording_route`): every non-read route is wrapped unless
  listed in `NOT_RECORDED`, so a forgotten route still gets committed; a test makes each
  one appear in `RECORDED` or `NOT_RECORDED`. Writing routes must be plain `def` (the
  recording holds a thread lock).
- **The outcome travels in the `X-Vcs` header**: response bodies, and so clients and
  tests, are unchanged.
- **Nobody's change can be saved over** (2026-12-26): a pull's, or another tab's or
  person's. GET returns `seen`, PUT and DELETE send it back, and the server answers 409 if
  the object on disk is another one by then. `seen` hashes the data, not the bytes, so
  `define fmt` in a commit hook is no change. One lock covers recorded writes and syncs; it
  is taken before the engine's locks.
- **Saves run one at a time**, and an edit made while one runs stays unsaved: a commit to a
  server takes seconds.
- **Save commits waiting autosaves** even with nothing new to write (the recorder alone
  returns early then).
- **No automatic sync after an autosave**: a sync first commits what is waiting, which
  would make every autosave a commit.
- **Cost accepted**: a save waits while a sync talks to a slow remote (the engine holds
  the repository lock over the fetch).

### Testing

`uat/` - 135 browser cases (see its README). Trap: a page with unsaved edits blocks
headless navigation on `beforeunload`; the driver must accept the dialog.

## 2. CT / standards browser

**Why not the CDISC Library API**: most of it needs a paid membership, and the free part
is awkward to reach. The client (`cdisc/client.py`, `config.py`, `cache.py`) is kept and
tested, but not routed. Both replacements are local-first and read-only, and never
touch the tree or the round-trip.

### 2.1 NCI EVS

- **List with a narrow S3 prefix**: the wide one is over 1000 keys and would need
  pagination.
- **No "current" entry**: the undated file is identical to the newest dated one.
  `"current"` is only an alias, so caches always key by a real date.
- **NCI moved SDTM** into `Archive/SDTM/` on 2026-11-06, and SDTM listed nothing. Both
  locations are now listed, and the versions cache has a `layout` number. An empty
  listing counts as a cache miss, so one bad fetch can't pin "no versions" for 24 h.
- **Releases are cached forever**: a published release never changes.
- **`to_ct_csv`** turns NCI's XML into the same CSV shape as a DSB export, so everything
  downstream has one input format.

### 2.2 Local standards folder

- **The folder is per tree** (`standards_folder:`), so two projects can use different
  CSV bundles. It's an editor pointer and is never emitted.
- **DuckDB cache**: re-reading a multi-MB CSV on every keystroke was too slow. One search
  table across all CSVs makes a search a single scan (~30 ms). The connection is kept
  open (connecting costs ~12 ms, queries under 1 ms) behind one lock: FastAPI's
  threadpool vs DuckDB's single writer.

### 2.2a Scaffolding and CT-aware editing

- **`standards_file:` sits on `StandardDef`** because models forbid extra keys. It's
  never emitted.
- **Scaffolded `class:` is mapped to the XSD value** (`Events` → `EVENTS`): the CSV
  spelling failed the XSD on every dataset created from a standard.
- **"Add variables from standards" adds client-side**: the user reviews, then saves.
  Nothing else is written.
- **Codes match case-sensitively**, as ODM `CodedValue` does.
- **The codelist-vs-IG check is a warning**: sponsors may deviate. A matching NCI code
  counts as "same", so renamed or subset lists pass.
- **Linking can adopt values by C-code**: CT decodes are NCI preferred terms, not the
  submission values, so linking by text alone would silently change submitted values.
  Link and unlink write two files, so they go through a dialog, not the open form.

### 2.3 Standards window

- **A separate window**: both sources are machine-wide, not tied to one tree.
- **Picking a release downloads it**: picking is the explicit action. Nothing
  auto-downloads.
- **URL hash with `replaceState`**: reload keeps your place; there's no Back stack worth
  having.
- **The filter resets on a standard switch**: an SDTM query matching nothing in ADaM
  looked like a broken load.
- `/static/` is served `no-store`, because files are edited during live sessions.
