# defineyaml-qt - design log

## Why Qt widgets, not a web view (2026-12-26)

The web editor is a local server: on a shared machine that means a port, a token and
other users' browsers (defineyaml-ui/CLAUDE.md §1). A web view would keep the server
and add a browser engine. Widgets read and write the files in the user's own process.

- **PySide6-Essentials is LGPL-3.0; this project is MIT.** A wheel dependency the user can
  replace is fine. A single-file binary that bundles Qt carries LGPL obligations (notices,
  and a way to relink against another Qt), which a PyInstaller onefile makes awkward.
  So `packaging/define.spec` excludes Qt; settle the licence question before shipping GUI
  binaries. Not reviewed by a lawyer.
- `defineyaml_ui` is used for logic only (`rename`, `usages`, `config`, `findings`,
  `setup_tree`, `codelist_links`, `copy_variables`, `where_values`, `standard_scaffold`,
  `cdisc`), never `server` / `serve` / `access`; `test_qt_app.py` checks that no
  server module is loaded and nothing binds or listens. The dependency still installs
  fastapi and uvicorn: splitting the logic out of `defineyaml-ui` would remove that.

## Shape

`document.py`, `schema.py`, `values.py`, `refs.py`, `checks.py`, `operations.py` have no
widgets. `widgets.py` -> `inputs.py` (where, pages, maps, code) -> `forms.py` / `listmodel.py`,
`tables.py` -> `editor.py` -> `mainwindow.py` + `actions.py`, `edit_actions.py`, `watch.py`,
`version_actions.py` (+ `history.py`, `conflicts.py`, `version_settings.py`),
`standards_actions.py` (+ `standards_window.py`, `standards_dialogs.py`,
`standards_model.py`, `standards_panel.py`).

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
  row filter of the 47,000 rows up to 0.19 s, codelist dialog shown at once and filled in
  1.4 s, variables dialog in 3 s (with the small test IG files). The time goes into
  `standard_scaffold` reading the whole CT file several times; the web editor pays it too.
- Not here: variable hints, ⓘ Standard, the codelist-vs-IG warning, CT autocomplete and
  external dictionary names.

## Version control

The logic is `defineyaml_ui.versioning` (engine: `defineyaml.vcs`, defineyaml/CLAUDE.md §9).

- **Every write goes through `MainWindow.recorded()`**; nested uses belong to the outer
  action, so Save all, or a save that renames, is one commit. A step that fails inside
  commits nothing. `test_qt_versioning.py` runs every writing action with auto-commit
  on and requires a clean `git status`: add a new one there.
- **Commits run on the GUI thread** (local and fast, so a save and its commit can't be
  separated by a close). Cost: a slow hook, or svn's commit to the server, freezes the
  window until done (the engine stops it after 60 s). Sync, "Commit now" and history
  loading run in the background.
- **One background job at a time, and it owns the files**: saves asked for meanwhile run
  when it ends; delete, rename, link, copy, reorder and restore say "try again" (a
  delayed destructive action would act on changed data). Closing waits 10 s at most.
- **An automatic sync never opens a dialog**: it marks the status button. It doesn't
  start while a question is on screen.
- New trees and imports are not recorded: their settings can't be on yet.
- Not offered: restoring a deleted object (the engine lists no files per commit).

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
- **Colours are checked**: `test_qt_look.py` requires WCAG 4.5:1 for text in both themes.
- A stylesheet costs time: opening a dataset takes about 0.24 s instead of 0.1 s, changing
  theme with tabs open about 1 s (offscreen, 2026-12-26).

## Traps found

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
- Offscreen Qt prints `propagateSizeHints` warnings; harmless.
