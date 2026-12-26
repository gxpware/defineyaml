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
  `setup_tree`), never `server` / `serve` / `access`; `test_qt_app.py` checks that no
  server module is loaded and nothing binds or listens. The dependency still installs
  fastapi and uvicorn: splitting the logic out of `defineyaml-ui` would remove that.

## Shape

`document.py`, `schema.py`, `values.py`, `refs.py`, `checks.py`, `operations.py` have no
widgets. `widgets.py` -> `forms.py` / `listmodel.py`, `tables.py` -> `editor.py` -> `mainwindow.py` +
`actions.py`.

- **Forms are generated from the pydantic models**; `schema.py` holds the only overrides.
  A new model field appears without code here. A value whose shape the widget can't hold
  is shown as YAML text.
- **The data is the state.** Widgets show the plain dict and emit only on user input;
  every edit is a `SetValue(path, old, new)` on the tab's undo stack. An untouched field
  is never converted, so it can't be altered.
- **Unchanged objects are never written.** `test_qt_fidelity.py` also forces the write
  and requires identical bytes, over the example tree and both CDISC imports.

## Traps found

- Saving an edited row used to re-emit it in block style, and every save dropped the
  quotes of hand-quoted strings (`tree._merge`; fixed in core, 2026-12-26).
- `QPlainTextEdit.toPlainText()` turns non-breaking spaces into spaces: use
  `document().toRawText()`.
- `QLineEdit` truncates at 32767 characters unless `maxLength` is raised.
- Text widgets take Ctrl+Z themselves: ignore the `ShortcutOverride` so the tab's undo
  stack gets it.
- A closed drop-down changes value on mouse wheel while scrolling a form (`ComboBox`).
- `setCurrentIndex` on a table can extend the selection: pass `ClearAndSelect`.
- Offscreen Qt prints `propagateSizeHints` warnings; harmless.
