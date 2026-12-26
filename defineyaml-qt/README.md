# defineyaml-qt - the desktop editor

A native editor (Qt widgets) over a define/ tree: no browser, no server, no port. It
reads and writes the YAML files directly, so anyone with access to the folder can use
it, and file permissions apply as usual.

```sh
uv sync --all-packages
uv run define gui                        # start screen
uv run define gui --source path/to/define
```

It needs a desktop session. It is not part of the `define` binaries.

## What it does

- **Start screen**: recent trees, Open folder, New tree, Import define.xml (with the
  importer's report).
- **Objects** (left): every kind, filterable (Ctrl+K). One tab per open object, `*` while
  unsaved. Each tab has its own undo / redo.
- **Forms and tables**: the object's fields on top; its variables, terms, results,
  entries, conditions, expressions, standards or documents as a table with a details
  pane. Edit in cells; Add, Duplicate, Delete, Up, Down; paste cells from a spreadsheet
  (Ctrl+V or Paste); right-click a header to show or hide columns.
- **References** complete from the tree; **Go to** (or Ctrl+click) opens the target.
- **Save** (Ctrl+S, Ctrl+Shift+S for all) keeps comments, order and untouched fields. A
  file with validation errors is not written. If it changed on disk since you opened it,
  you choose Reload or Overwrite.
- **New, Delete** (lists what uses the object), **Rename** (F2; updates references), and
  *Rename variable / entry* above a variables, documents or standards table.
- **Check** (F5): lint, build and XSD; double-click a finding to open it.
- **Export define.xml** (Ctrl+E) and **Preview define.html** (opened in your browser from
  a temporary file).

Values with no widget of their own (inline where clauses, `any:`, page lists) are edited
as YAML text.

## Not in the desktop editor yet

Use `define edit` for these: the standards / CT browser, scaffolding from standards,
editing linked codelists (their terms are shown read-only; `linked_to:` itself is a
field), copying variables from another dataset, and the where-clause value builder.
Also missing: switching a codelist between terms and external dictionary, sorting terms,
reordering datasets by dragging (edit *Dataset order* in Study), and autosave.
