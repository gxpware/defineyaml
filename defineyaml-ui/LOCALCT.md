# LOCALCT - Controlled Terminology & standards, local-first

Two read-only CT / standards sources, used by the editor only. Neither touches
define.xml, the importer or the round-trip. Why (and why not the CDISC Library API):
[design log](CLAUDE.md) §2. `cdisc/` and the other modules named here are in
[`defineyaml_editor`](../defineyaml-editor/src/defineyaml_editor/). The old Library client (`cdisc/client.py`, `config.py`,
`cache.py`) is kept but not routed.

## 1. NCI EVS (`cdisc/nci_evs.py`)

Full CDISC CT from `evs.nci.nih.gov`, free and keyless: one ODM-XML file per standard
(SDTM, ADaM, SEND) per quarter, back to 2011.

- **Listing**: `GET /ftp1/folder?folder=<prefix>` (an S3 `ListObjectsV2` proxy) over both
  `Archive/` and `Archive/{standard}/`; files named `{prefix} YYYY-MM-DD.odm.xml`, newest
  first. Cached 24 h in `~/.cache/defineyaml/cdisc/nci-evs/{standard}.versions.json`.
- **Versions** are dates; `"current"` resolves to the newest.
- **Download**: `{standard}@{date}.odm.xml`, fetched once and kept (SDTM ≈ 25 MB).
- **Dialect**: all terms are `EnumeratedItem`. Text is in `nciodm:` children
  (`PreferredTerm`, `CDISCSynonym`, `CDISCDefinition`); C-code and extensibility are
  attributes. Streamed with `iterparse`; codelist index in `{standard}@{date}.index.json`.
- **`to_ct_csv`**: writes a DSB-style CT CSV that `standard_csv` reads back; saved to
  `terminology/<std>/<STD>_CT_<date>.csv` in the standards folder.

## 2. Local standards folder (`cdisc/local_standards.py`)

CDISC CSV exports (IG variable tables, CT lists, CDASH, QRS), added by hand.

- `standards.yaml` `standards_folder:`: per tree, absolute or tree-relative, no default.
  An editor pointer, never emitted.
- `list_files` (grouped by subfolder, version parsed from the name), `read_file` (filter
  + paging), `search` (all CSVs), `rows`, `raw_path`. Paths outside the folder are
  rejected.
- **DuckDB cache** (browsing and search only) `<tree>/.cache/standards.duckdb` (`cdisc/csv_db.py`): one table per
  CSV plus `_search_index`, rebuilt per file on size/mtime change. Disposable,
  self-ignoring, rebuilds if deleted or corrupt. Falls back to streaming without duckdb.

## 3. Scaffolding (`defineyaml_editor/standard_scaffold.py`, `cdisc/standard_csv.py`)

A standard's `standards_file:` (path in the folder) says where its content comes from.
It's an editor pointer, never emitted. Its type is inferred: `terminology/*` → CT, else IG.

- **IG CSVs**: unit column `Dataset Name` / `Domain` / `Data Structure Name` (ADaM).
  `Char`→text, `Num`→integer, Core Req/HR → mandatory. Codelist C-codes are resolved
  against attached CT.
- Scaffolding and hints read the CSVs directly, cached in memory until a file changes.
- **CT CSVs**: empty `Codelist Code` = codelist header. name ← submission value,
  `nci_code` ← C-code, decode ← NCI preferred term (dropped from all terms if any
  term lacks one).
- `create_dataset`, `create_codelists` (rename, term subset, links), missing-codelist
  listing/creation, `codelist_reference` (term editor), `external_dictionary_names`
  (C66788 datalist), `ig_catalog` / `search_ig_variables` (add variables client-side),
  `dataset_standard_hints` (suggestions, ⓘ Standard, codelist check).

## 4. Routes

Thin wrappers: `ValueError` / `StandardCsvError` / `LocalStandardsError` → 400; not
found → 404; `NciEvsError` → 502/404.

```
GET  /api/cdisc/nci-evs/standards
GET  /api/cdisc/nci-evs/{std}/versions
POST /api/cdisc/nci-evs/{std}/download?version=
POST /api/cdisc/nci-evs/{std}/save-to-folder?version=
GET  /api/cdisc/nci-evs/{std}/codelists?version=
GET  /api/cdisc/nci-evs/{std}/codelists/{oid}?version=

GET|PUT /api/standards/config        # {folder, resolved, exists, creatable, error}
POST    /api/standards/config/create-folder
GET     /api/standards/{files,file,search,raw,external-dictionaries}

/api/standards/scaffold/{standards,units,unit-variables,ct-codelists,ct-codelist,
  ct-codelist-terms,ig-catalog,ig-variables,variable-hints}   GET
/api/standards/scaffold/{dataset,codelists}                    POST
/api/standards/scaffold/missing-codelists                      GET|POST
```

The browser window is `/cdisc-viewer` ([UI.md](UI.md)).

## 5. Invariants

- Nothing here reaches define.xml or the importer.
- Both caches (`~/.cache/defineyaml/`, `<tree>/.cache/`) are disposable.
- The only CT checks on editor fields are the variable codelist-vs-IG warning and the
  term editor's auto-Extended flag.
