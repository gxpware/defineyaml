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
- **Overview** (Ctrl+H): a card per kind with counts, unused objects and the last check.
- **Go to anything** (Ctrl+P): type part of a name to open an object or run a command.
- **Badger and raccoon**: tips about the object on screen, under the object list. *Hide*
  or View > Badger and raccoon turns them off.
- **Looks** (View menu): *Dumpster fire* (dark), *Roadkill at dawn* (light), and *My
  manager is watching*: plain and joke-free. **Ctrl+B** switches to that one and back.
  Animations can be turned off there too.
- **Objects** (left): every kind, filterable (Ctrl+K). One tab per open object, `*` while
  unsaved. Each tab has its own undo / redo.
- **Forms and tables**: the object's fields on top; its variables, terms, results,
  entries, conditions, expressions, standards or documents as a table with a details
  pane. Edit in cells; Add, Duplicate, Delete, Up, Down; paste cells from a spreadsheet
  (Ctrl+V or Paste); right-click a header to show or hide columns.
- **References** complete from the tree; **Go to** (or Ctrl+click) opens the target.
  `oid:LITERAL` in a reference field writes `{oid: LITERAL}`.
- **Where** clauses: a named clause, inline conditions or `any:` alternatives. Conditions
  are a table of variable, comparator and values, with values suggested from the
  variable's codelist.
- **Pages**: numbers, named destinations or a first-last range; several under *Page refs*.
  *Translations* is a field / language / text table. Program code has a monospace editor.
- **Codelists**: switch between terms and external dictionary (undoable), link (with a
  preview) and unlink, sort terms by code or decode.
- **Tables**: also move rows to Top / Bottom. **Copy from...** copies variables from
  another dataset. Datasets are reordered by dragging them in the sidebar or with
  Ctrl+Shift+Up / Down; this writes `dataset_order` in study.yaml.
- **Save** (Ctrl+S, Ctrl+Shift+S for all) keeps comments, order and untouched fields. A
  file with validation errors is not written. If it changed on disk since you opened it,
  you choose Reload or Overwrite; an open file that changes also shows a banner.
- **Autosave** (File menu or *Settings*; off until you switch it on, per user and tree,
  the same switch as the web editor's): saves about a second after the last edit, without
  moving the cursor or losing undo. It does not save an object with validation errors or
  one that changed on disk, waits while a dialog is open, and leaves a changed Name of a
  dataset or codelist for Save, which renames every reference.
- **New, Delete** (lists what uses the object), **Rename** (F2; updates references), and
  *Rename variable / entry* above a variables, documents or standards table.
- **Version control** (only for a tree under git or svn, using the installed `git` /
  `svn`; menu *Version control*, button bottom right, everything off until you switch it
  on under *Settings*, per user and tree):
  - commit automatically: each save (Save all counts as one), delete, rename, copy,
    link, reorder or restore is one commit with a message saying what changed. It is
    made in the background, so a slow hook or server does not freeze the window; until
    it is done, a save waits for it and other changes say to try again. A commit
    that fails (a hook, say) never loses the save;
  - autosaves are committed as one: at the next Save, another object or action, on
    closing the tree or quitting, or after a minute without edits;
  - pull and push automatically, in the background; fast-forward only or merge;
  - *History of this object* (Ctrl+Shift+H): who changed what and when, field by field,
    the whole file of any version, *Restore this version*. *History of the tree* lists
    all commits;
  - conflicts: both sides of each file, who made them, *Keep mine* or *Take theirs*.
    Nothing changes until every file has a choice;
  - a pull rereads open objects without unsaved edits; the others get the "changed on
    disk" banner and are never replaced.
- **Check** (F5): lint, build and XSD; double-click a finding to open it.
- **Export define.xml** (Ctrl+E) and **Preview define.html** (opened in your browser from
  a temporary file).

Link, unlink, copy and dataset order write files at once, as rename does: they ask you to
save first and are not on the tab's undo stack.

## Not in the desktop editor

Use `define edit` for the standards / CT browser and scaffolding from standards. Restoring a deleted object is done with git or svn.
