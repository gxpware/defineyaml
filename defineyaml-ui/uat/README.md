# Editor UAT

Browser-driven acceptance tests for the editor and the Standards & CT window: 140 cases
in 15 areas, acting through the UI and checking files on disk and/or the built
define.xml. Not in `pytest` (needs a browser, ~15 min). Design notes:
[`../CLAUDE.md`](../CLAUDE.md) §1 "Testing".

## Run

```sh
uv run --with playwright python -I defineyaml-ui/uat/run_all.py /tmp/uat-out              # everything
uv run --with playwright python -I defineyaml-ui/uat/run_all.py /tmp/uat-out s07_linked   # one area, merged into the earlier results
```

The run writes these to the output directory (keep it outside the repo):
- `report.md`: a summary and every case with its evidence.
- `results.json`: the raw results.
- `<area>/<case>.png`: a screenshot per case.
- `<area>/tree`: the tree each area finished with.

The exit code is 0 only when every case passes.

- **Browser.** The run uses `/usr/bin/chromium`. Set `UAT_CHROMIUM` to another path, or
  set it to an empty string to use Playwright's own Chromium (install that once with
  `uv run --with playwright playwright install chromium`).
- **Isolation.** Each area gets a fresh copy of `defineyaml/examples/define` and of
  `defineyaml-editor/tests/fixtures/cl-dsb`, plus the following:
  - LB/VS/EG TEST/TESTCD codelists appended to the CT CSV.
  - A sponsor TRT01P/TRT01PN pair.
  - An isolated `HOME`.

  Your `~/.config/defineyaml` is never touched.
- **Ports.** Each area starts its own `define edit` on 127.0.0.1:8810–8824, and the
  launcher area briefly uses 8899 as well. Servers are stopped by process group.
- **Network.** `s14_ct_browser` B-04/B-05 list and download the ADaM release from NCI
  EVS (it is ~100 KB). Every other case runs offline.

## README GIF

`uv run --with playwright python -I defineyaml-ui/uat/readme_gif.py` retakes
`defineyaml-ui/docs/editor.gif` (needs `ffmpeg`). Run it when the editor's look changes.

## Areas

| Suite | Covers |
|---|---|
| `s01_launcher` | launcher, browse/open, create a tree, import a define.xml, Recent, Switch…, a `--source` that doesn't exist |
| `s02_navigation` | overview, sidebar filter and collapse (narrow windows), hash routing and missing objects, object labels, unsaved-changes guard, Ctrl+S, autosave, beforeunload, helper tips |
| `s03_save` | comments/layout kept, Form/JSON, server validation, cleared fields, byte-identical untouched saves |
| `s04_datasets` | metadata collapse, columns (⚙), ⤢ details, row filter/actions, reorder, Class enum, dataset order, delete, button layout and tooltips |
| `s05_variables` | origins, codelist picker, Same As, yes-only flags, ✎ variable rename, translations |
| `s06_codelists` | kinds, CT-aware terms, keyboard entry, rank, case-sensitive codes, aliases, card view |
| `s07_linked` | linked codelists (add/link/unlink/rename/guards), sorting, Rank = row order |
| `s08_methods_comments` | expressions, document refs with pages, method picker |
| `s09_where_valuelists` | join-comment rule, condition suggestions, Applies-when radio |
| `s10_arm` | result sections, Reason/Purpose, records used, programming code |
| `s11_rename` | Rename…, path rename, taken names, Name-field rename, Duplicate…, document entry ✎ |
| `s12_check_render` | Check dialog (grouping, filter), persistent findings (badges, Problems panel, stale), define.xml/html tabs, broken references, usages, the helper line |
| `s13_standards` | standards editor, folder, scaffolding from IG/CT, IG hints, missing codelists, study |
| `s14_ct_browser` | the Standards & CT window: local folder, search, NCI EVS, Save to folder |
| `s15_versioning` | version control: status line, settings, commits and autosave, history, restore, a deleted object back from the tree history, a pull over unsaved edits, conflicts, a failing hook; light and dark screenshots |

Not covered:
- Bare `define`: it can't take a port and always opens a browser. The launcher is reached
  through `define edit --source <missing>` instead, which runs the same `create_app(None)`
  path.
- Drag-and-drop: the ▲/▼ buttons are tested; both use the same `moveItem()`.
- The stylesheet picker.
- Copying variables from another dataset.
- Alt+↑/↓.
- Dark mode.
- SDTM/SEND NCI downloads.

## Writing a case

A suite module defines `run(s)`, where `s` is a `lib.Suite`. Each case is a function
decorated with `@s.case(id, title, area)`. It receives an evidence list `ev` and calls
`expect(cond, msg)`. Helpers you'll use:
- `s.open(kind, key)` / `s.go(hash)`: a real page load.
- `s.save()`: Ctrl+S.
- `s.field(label)` / `s.col(key)`: form fields and table columns.
- `s.row_state(locator)`: `'error'` / `'warn'` / `''`.
- `s.modal()`, `s.answer(text)`, `s.discard()`: dialogs.
- `s.file(rel)`: a file in the tree.
- `s.srv.get(path)`: an API call.

The runner closes open dialogs between cases, so a case can't leave one open for the
next. In a table, press Tab to commit a cell before you fill the next one. Plain `fill()`
skips the commit that a user's Tab triggers.
