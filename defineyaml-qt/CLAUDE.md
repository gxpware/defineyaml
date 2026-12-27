# defineyaml-qt - design log

## Why Qt widgets, not a web view (2026-12-26)

The web editor is a local server: on a shared machine that means a port, a token and
other users' browsers (defineyaml-ui/CLAUDE.md §1). A web view would keep the server
and add a browser engine. Widgets read and write the files in the user's own process.

- **PySide6-Essentials is LGPL-3.0; this project is MIT.** A wheel dependency the user can
  replace is fine. A binary that bundles Qt must give notices and let the user put in
  another Qt (LGPL-3.0 §4). Not reviewed by a lawyer.
- Logic shared with the web editor comes from `defineyaml_editor`; nothing from
  `defineyaml_ui`, so no web server is installed. `test_qt_app.py` checks the imports and
  the declared dependencies, and that nothing binds or listens.

## Binaries: one folder, apart from `define` (2026-12-26)

`packaging/define-gui.spec`; `define.spec` still excludes Qt. Not reviewed by a lawyer.

- **One folder, not one file** (LGPL-3.0 §4): Qt, PySide6 and Shiboken are separate
  libraries, and PySide6's `.py` files are on disk, so each can be overwritten with a
  modified build. Rejected: onefile, which makes that awkward. Tried on Linux: 6.12.0's
  Qt, PySide6 and Shiboken in a 6.12.1 build pass the smoke test; Qt alone from another
  patch release doesn't load (private symbols carry the version), and the notices say so.
- `THIRD_PARTY_NOTICES` is generated per build (`gui_notices.py`); the build fails on a
  package with no licence file.
- **Only Core, Gui, Widgets** and what their platform plugins need. Plugins are an
  allowlist: no Virtual Keyboard (GPL only), no gtk3 theme (all of GTK), no QtNetwork,
  QML, images, SQL or printing. A new Qt module or plugin kind goes into the spec.
- **Linux libraries every desktop has stay out** (less to ship and give notices for).
- The interpreter is uv's (`only-managed`): `packaging/licenses/` covers its libraries.
- DuckDB stays (about a third of the size): without it, value suggestions from local
  standards read the CSVs each time.

## Shape

`document.py`, `schema.py`, `values.py`, `refs.py`, `checks.py`, `operations.py` have no
widgets. `widgets.py` -> `inputs.py` (where, pages, maps, code) -> `forms.py` / `listmodel.py`,
`tables.py` -> `editor.py` -> `mainwindow.py` + `actions.py`, `edit_actions.py`, `watch.py`,
`version_actions.py` (+ `history.py`, `conflicts.py`, `version_settings.py`), `autosave.py`,
`standards_actions.py` (+ `standards_window.py`, `standards_dialogs.py`,
`standards_model.py`, `standards_panel.py`), `hints.py`, `cautions.py`,
`object_notes.py` (problems and used-by of a tab).

- **Forms are generated from the pydantic models**; `schema.py` holds the only overrides.
  A new model field appears without code here. A value whose shape the widget can't hold
  is shown as YAML text.
- **Complete means tested** (`test_qt_complete.py`): every field of every model reachable
  from the ten kinds is set and cleared through its widget and read back from the file.
  The list of fields allowed to be YAML text (`YAML_ALLOWED`) is empty; keep it so. A new
  cross-field rule goes into the test's `BEFORE`, a new value type into its `_sample`.
- **What rewrites other files is not undoable** (link, unlink, copy, dataset order,
  rename): it needs saved tabs, writes through the same code as the web editor, and
  rereads the tabs. Codelist content switching stays in one file, so it is an undo step.
- **The data is the state.** Widgets show the plain dict and emit only on user input;
  every edit is a `SetValue(path, old, new)` on the tab's undo stack. An untouched field
  is never converted, so it can't be altered.
- **Unchanged objects are never written.** `test_qt_fidelity.py` also forces the write
  and requires identical bytes, over the example tree and both CDISC imports.

## Standards

The behaviour is the web editor's (defineyaml-ui/LOCALCT.md and CLAUDE.md §2); what that
does in JavaScript (cleaning a picked variable, the standards.yaml entry for a file, the
linkable pair) is in `operations.py`.

- **Long lists are models** (`standards_model.py`): item widgets can't hold a CT file.
- **Network only on a button**, unlike the web window, which lists releases on opening and
  downloads on picking one.
- **Reads that take seconds run off the GUI thread** (CT files, the codelist and variable
  dialogs). Writes don't, as commits don't; "Save to standards folder" takes about 2 s for
  SDTM.
- **The folder tab reads CSVs without `csv_db`**: filling its DuckDB cache took 1.6 s for
  a 47,000 row file, `local_standards.rows` 0.3 s. Search still uses it.
- Measured on SDTM CT 2026-09-25, offscreen (2026-12-26): codelist filter up to 0.13 s,
  row filter of the 47,000 rows up to 0.19 s.
- **Scaffolding dialogs** (SDTM CT 2026-03-27, small test IG files, 2026-12-26):
  `standard_csv` read the whole CT on every call and first filled the DuckDB search
  index. Now one in-process cache per file, size and mtime, no DuckDB: the first
  codelist dialog fills in 0.7 s instead of 1.7 s, the variables dialog in 0.2 s
  instead of 0.4 s.

### Hints (2026-12-26)

The web editor's suggestions, ⓘ Standard, codelist check, CT term filling and dictionary
menu (rules: `ct_terms.py` and `standard_scaffold.codelist_mismatch`, ported from its
JavaScript).

- **A lookup never waits** (`hints.py`): None until the background read is done, then
  `changed`, and only suggestions and notes are redrawn, never values. Dropped when
  standards.yaml, the folder or an attached CSV changes (a few `stat`s per refresh).
- **Unlike the web editor, opening a codelist aligns nothing.** There it rewrites NCI
  codes and Extended and marks the object dirty; here autosave would write that without
  anyone asking. A button does it, as one undo step.
- **Filling happens when the value is finished** (cell committed, field left, completion
  picked), not per keystroke: `M` on the way to `MONTHS` is a code too. It joins the
  typing's undo step.
- A duplicate code is left as typed, with the validation error; the web editor reverts it
  in a dialog.

## Version control

The logic is `defineyaml_editor.versioning` (engine: `defineyaml.vcs`, defineyaml/CLAUDE.md §9).

- **Every write goes through `MainWindow.recorded()`**; nested uses belong to the outer
  action, so Save all, or a save that renames, is one commit. A step that fails inside
  commits nothing. `test_qt_versioning.py` runs every writing action with auto-commit
  on and requires a clean `git status`: add a new one there.
- **The write is on the GUI thread, the commit is not** (2026-12-26). `recorded()` records
  with `defer=True`, which only takes the two snapshots, then `flush()` runs as a job. The
  repository lock is taken and released on each thread separately. Rejected: the write in
  a worker too (widgets and documents would need locking).
- **One background job at a time, and it owns the files**: saves asked for meanwhile run
  when it ends; delete, rename, link, copy, reorder and restore say "try again" (a
  delayed destructive action would act on changed data). An action that itself saves first
  goes on after that commit. Restore writes and commits in the job (the engine does both
  in one call). A commit is named in the status button only after 300 ms, or every save
  would flicker. Closing waits 10 s at most.
- **Autosaves still waiting are committed before anything else is written** (`commit_first`):
  the engine would otherwise commit them inside the next write, on the GUI thread. So an
  action on the same object gets its own commit too, unlike the web editor. The window
  times the idle commit; the recorder's own timer is set out of reach.
- **An automatic sync never opens a dialog**: it marks the status button. It doesn't
  start while a question is on screen.
- New trees and imports are not recorded: their settings can't be on yet.

## Autosave

The web editor's rules (defineyaml-ui/CLAUDE.md, the same `autosave` key in its per-tree
state): 900 ms debounce, invalid or changed-on-disk objects are left, a rename waits.

- **It writes without refreshing the tab**, and never commits an open cell editor, so
  cursor, selection and undo stay. The sidebar is rebuilt only if its entries changed.
- Edits are noticed by the undo stack, so a new object is not written before its first one.

## Look and voice

The first version was plain Qt and was rejected as "very boring, very corporate". So:

- **Three themes** (`theme.py`): two with a personality, and plain system Qt as "My manager
  is watching". The boss key (Ctrl+B) is the way out for anyone screen-sharing: that theme
  shows no emoji, jokes, toasts or helpers.
- **The fact comes first and is always shown**; the joke (`quips.py`) stands beside it. The
  rules of the web editor's helpers apply (defineyaml-ui/CLAUDE.md §1).
- **Animals are emoji only**, no drawings.
- **Tips are the web editor's**; `helpers.DESKTOP_WORDS` swaps the names of controls the
  desktop editor doesn't have. Rejected: a second set of texts, which would drift.
- **Help and About** are the web editor's texts too (`defineyaml_editor.manual`). They redraw
  when the theme changes and take the boss key themselves: a dialog is modal, so the main
  window's shortcut doesn't reach it.
- **Colours are checked**: `test_qt_look.py` requires WCAG 4.5:1 for text in both themes.
- A stylesheet costs time: opening a dataset takes about 0.24 s instead of 0.1 s, changing
  theme with tabs open about 1 s (offscreen, 2026-12-26).

## Traps found

- macOS moves menu actions by their *text* ("Settings", "About"): set `menuRole` on
  every action that looks like one. Not tried on a real Mac.
- `QDialogButtonBox.addButton` shows the button: hide it afterwards.
- A stylesheet on a combo or check box removes Qt's own arrow and tick; `theme.py` draws
  them. Radio buttons need their own indicator rules or vanish in the dark theme.
- Wrapped labels in a dialog are cut off when it is squeezed to its minimum size:
  `SetFixedSize` (settings dialog).
- Widgets left alive by a test are restyled at every theme change (the suite took 220 s
  instead of 60): `conftest.py` deletes them.

- Saving an edited row used to re-emit it in block style, and every save dropped the
  quotes of hand-quoted strings (`tree._merge`; fixed in core, 2026-12-26).
- `QPlainTextEdit.toPlainText()` turns non-breaking spaces into spaces: use
  `document().toRawText()`.
- `QLineEdit` truncates at 32767 characters unless `maxLength` is raised.
- Picking from a `QCompleter` on a `QLineEdit` sets the text without `textEdited`: the
  choice was lost in reference fields of forms (fixed 2026-12-26, `LineEditor._picked`).
- Text widgets take Ctrl+Z themselves: ignore the `ShortcutOverride` so the tab's undo
  stack gets it.
- A closed drop-down changes value on mouse wheel while scrolling a form (`ComboBox`).
- `setCurrentIndex` on a table can extend the selection: pass `ClearAndSelect`.
- A union field reports an error per branch; `Document.errors` keeps the branch the data
  looks like.
- An optional field set back to its default drops the key unless the loaded file spelled
  the default out. Typing `en-GB` passes through the default `en`, so a line edit keeps
  its text then.
- An empty `any:` branch is `[]` in the data whichever form is chosen; the widget keeps
  the chosen form.
- On macOS Return is the edit key, so `itemActivated` never fires for it and every list was
  dead to the keyboard: `widgets.enter_activates` (found by the macOS tests, 2026-12-26).
- Qt's Ctrl is Cmd on a Mac, and Cmd+H hides the program: Overview has another key there.
  Two actions with one shortcut both stop working (`test_no_shortcut_is_used_twice`).
- Offscreen Qt runs no drag loop (`QDrag.exec` returns at once): the drag test sends the
  drag events itself. A dataset dropped by a mouse must go where the drop indicator is,
  which is not the row under it (fixed 2026-12-26).
- Offscreen Qt prints `propagateSizeHints` warnings; harmless.
- Anything that reads every codelist (`RefIndex.codelists`, `where_values.value_options`)
  took 0.5 s on 500 codelists: it goes through `StandardHints`, keyed on
  `RefIndex.generation`, and the caller shows nothing until `changed` (2026-12-26).
