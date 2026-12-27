# defineyaml-qt - the desktop editor

A native editor (Qt widgets) over a define/ tree: no browser, no server, no port. It
reads and writes the YAML files directly, so anyone with access to the folder can use
it, and file permissions apply as usual.

```sh
uv sync --all-packages
uv run define gui                        # start screen
uv run define gui --source path/to/define
```

It needs a desktop session. It is not part of the `define` binary; releases have it as a
separate download, `define-gui` ([README](../README.md#install-it-now-well-wait)).

## What it does

- **Start screen**: recent trees, Open folder, New tree, Import define.xml (with the
  importer's report).
- **Overview** (Ctrl+H; on a Mac Cmd+Shift+O, and Cmd for Ctrl everywhere below): a card
  per kind with counts, unused objects and the last check.
- **Go to anything** (Ctrl+P): type part of a name to open an object or run a command.
- **Badger and raccoon**: tips about the object on screen, under the object list. *Hide*
  or View > Badger and raccoon turns them off.
- **Looks** (View menu): *Dumpster fire* (dark), *Roadkill at dawn* (light), and *My
  manager is watching*: plain and joke-free. **Ctrl+B** switches to that one and back.
  Animations can be turned off there too.
- **Preferences** (Edit menu, Ctrl+,): look, animations, tips, and the stylesheet of
  define.html (shared with the web editor). Autosave and version control belong to the
  tree: *Version control > Settings*.
- **Help** (F1) and **About** (Help menu): first steps, what to do when something goes
  wrong, a glossary, every shortcut, licences, and a badger with opinions. Ctrl+B works
  in them too.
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
  variable's codelist and the clause read back in words under the table.
- **Used by**, at the foot of a tab: what references the object; a click goes to the
  referencing field. An unused codelist, method, comment, where clause or value list says so.
- **Pages**: numbers, named destinations or a first-last range; several under *Page refs*.
  *Translations* is a field / language / text table. Program code has a monospace editor.
- **Codelists**: switch between terms and external dictionary (undoable), link (with a
  preview) and unlink, sort terms by code or decode.
- **Tables**: also move rows to Top / Bottom. **Copy from...** copies variables from
  another dataset. Datasets are reordered by dragging them in the sidebar or with
  Ctrl+Shift+Up / Down; this writes `dataset_order` in study.yaml. A codelist's **Rank**
  button numbers its terms in row order, or clears the ranks.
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
- **What the standards say** (needs a `standards_file:`; read in the background):
  - a dataset matching an IG unit gets Codelist and Role suggestions and *Standard
    details* above the variable's fields (ADaM templates match, `TRT01P` as `TRTxxP`);
    a codelist differing from the IG's is amber (same name or NCI code counts as same);
  - codelist terms complete from the CT. Entering a standard code fills decode and NCI
    code; any other code is marked Extended without an NCI code; a standard decode fills
    the code. It is one undo step, and only what you enter is changed: where existing
    terms disagree with the CT, **Align** changes them when you press it;
  - *Dictionary* of an external codelist has a menu of CT names.
- **Amber** marks, on a field or cell, what is worth a look but saves: variable names and
  labels over the xpt limits, values outside Define-XML's lists, a missing join comment,
  keys, value list or analysis variables that aren't in their dataset, `<`/`>` on coded
  text in a condition, a Collected origin without its CRF page, and the like.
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
    all commits with the files of each: *History* opens an object's own, *Restore...*
    (or Enter) brings a deleted one back, after asking;
  - conflicts: both sides of each file, who made them, *Keep mine* or *Take theirs*.
    Nothing changes until every file has a choice;
  - a pull rereads open objects without unsaved edits; the others get the "changed on
    disk" banner and are never replaced.
- **Standards & CT browser** (menu *Standards*, Ctrl+Shift+B): a window beside the editor.
  - *Controlled Terminology*: NCI EVS releases of SDTM, ADaM and SEND. The ones on disk
    open without the network; **List releases** and **Download** are the only things that
    use it. Filter codelists (an exact value or C-code comes first), then their terms.
    **Save to standards folder** writes the release as a CT CSV.
  - *Local folder*: the CSV exports in `standards_folder`: filter the files, open one and
    filter its rows, or search them all; Enter on a hit opens its file. **Change
    folder...** and **Create this folder** are here too.
- **From a standard** (menu *Standards*; needs a `standards_file:` on a standard):
  - *New dataset*: all the standard's variables of a domain or ADaM structure;
  - *New codelists* from CT: rename, keep some terms, link a pair, or add every
    referenced but missing codelist at once;
  - *Add variables* (also **From standards...** above the variables): picks from every
    attached IG, as an edit of the tab to review and save.
- The **standards** tab shows what the folder holds, creates it, and adds one of its files
  as a standard.
- **Check** (F5): lint, build and XSD; double-click a finding to open it. The sidebar
  then counts errors and warnings per object and kind, and an object's tab lists its own
  problems (a click goes to the field). After an edit both are marked out of date: the
  counts turn italic in brackets.
- **Export define.xml** (Ctrl+E) and **Preview define.html** (opened in your browser from
  a temporary file, with the stylesheet chosen in Preferences).

Link, unlink, copy, dataset order and the new datasets and codelists from a standard write
files at once, as rename does: they ask you to save first and are not on the tab's undo
stack.

## Not in the desktop editor

The sidebar does not mark unused objects (`define edit` does): the Overview counts them
and each one's tab says so.
