// Schema enums, YesOnly/aliases/OID widgets, reference caches and suggestion lists, name checks.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

// Schema vocabularies, from GET /api/schema/enums (core defineyaml.ct, pinned to the
// vendored XSDs by tests): the closed enumerations (StandardName, StandardPublishingSet,
// ItemGroupClass) render as selects - any other value makes define.xml schema-invalid -
// while ARM's AnalysisReason / AnalysisPurpose are unions with free text, so suggestions
// only. Filled in place by boot() before anything renders.
const ENUMS = {
  standard_names: [], standard_publishing_sets: [], item_group_classes: [], analysis_reasons: [], analysis_purposes: [],
  standard_types: [], standard_statuses: [], origin_types: [], origin_sources: [], data_types: [], method_types: [],
};
const SUBCLASS_NAMES = ["TIME-TO-EVENT", "ADVERSE EVENT"]; // ItemGroupSubClass, closed (models/dataset.py)

// A closed enumeration's options, plus the current value when it's off-list - so a
// select still shows what the file holds (flagged by enumCheck) instead of silently
// rendering it as blank.
function enumOptions(options, current) {
  return current && !options.includes(current) ? [...options, current] : options;
}
function enumCheck(label, getOptions) {
  return (v) => {
    const options = getOptions();
    if (!v || !options.length || options.includes(v)) return null;
    return `"${v}" isn't a Define-XML ${label} - the schema allows only the listed values`;
  };
}

// An odm:YesOnly attribute (def:IsNonStandard, def:HasNoData, ...): present as "Yes" or
// absent, so the key is deleted when unticked rather than saved as `false`.
function yesOnlyControl(item, key) {
  const input = el("input", { type: "checkbox", onchange: (e) => {
    if (e.target.checked) item[key] = true;
    else delete item[key];
    notifyDirty();
  } });
  input.checked = !!item[key];
  return input;
}
function yesOnlyField(label, item, key, hint) {
  const wrap = el("label", { style: "display:flex;align-items:center;gap:6px;font-weight:600;font-size:12px;color:var(--text-dim);" }, [yesOnlyControl(item, key), label]);
  return el("div", { class: "field-row" }, [wrap, hint ? el("div", { class: "field-hint" }, hint) : null]);
}

// `aliases:` ({context, name} list - ODM Alias) on a dataset, codelist or term. A chip
// summarising what's set, opening a list editor in an overlay, so a terms table gets one
// compact cell rather than a nested table per row. `nci:ExtCodeID` is refused here: on a
// codelist/term that one is the NCI Code field (the model rejects it in aliases:).
function aliasesField(item, ctx = {}, opts = {}) {
  const box = el("div", ctx.cell ? {} : { class: "field-row" });
  const summary = () => (item.aliases || []).map((a) => `${a.context || "?"}: ${a.name || "?"}`).join(" · ");
  function render() {
    clear(box);
    if (!ctx.cell) box.appendChild(el("label", {}, "Aliases"));
    const has = (item.aliases || []).length > 0;
    box.appendChild(el("button", {
      class: `origin-chip${has ? "" : " empty"}`, type: "button", title: "Edit aliases (ODM Alias)",
      onclick: () => openModal("Aliases", () => {
        if (!item.aliases) item.aliases = [];
        const wrap = el("div", {}, [
          el("div", { class: "field-hint", style: "margin-bottom:8px;" }, opts.hint || "Alternative names in another context, e.g. Context DomainDescription on a SUPPxx dataset. Context must be unique per element."),
          toggleableListEditor("aliases", item.aliases, [
            { key: "context", label: "Context", kind: "text", validate: (v) => requiredField("Context")(v) || (opts.noNci && v === "nci:ExtCodeID" ? "Use the NCI Code field for nci:ExtCodeID" : null) },
            { key: "name", label: "Name", kind: "text", validate: requiredField("Name") },
          ], { newItem: () => ({ context: "", name: "" }), addLabel: "+ Add alias", summary: (a) => `${a.context || "?"}: ${a.name || "?"}` }),
        ]);
        return wrap;
      }, () => {
        if (item.aliases && !item.aliases.length) delete item.aliases;
        render();
      }),
    }, has ? summary() : "+ Add alias"));
  }
  render();
  return box;
}

// `oid:` - core CLAUDE.md §3's override of the derived OID. Blank deletes the key, so the
// OID is derived again; kept out of the way (collapsed) since it's for round-tripping
// another tool's OIDs, not everyday authoring.
function oidOverrideControl(item) {
  const input = el("input", { type: "text", placeholder: "derived", oninput: (e) => {
    const v = e.target.value.trim();
    if (v) item.oid = v; else delete item.oid;
    notifyDirty();
  } });
  input.value = item.oid || "";
  return input;
}
function oidOverrideSection(item) {
  const details = el("details", { class: "advanced" }, [
    el("summary", {}, item.oid ? `Advanced - OID override: ${item.oid}` : "Advanced - OID override"),
    fieldRow("OID override", oidOverrideControl(item), "Leave blank to derive the OID from the name/path (the normal case). Set only to keep another tool's OID, e.g. after define import."),
  ]);
  if (item.oid) details.open = true;
  return details;
}

// Every key whose value is null is dropped before a save: the models treat a missing
// optional field and an explicit null identically, and a cleared field then removes its
// line from the YAML instead of leaving `key:` behind.
// standards.yaml's entries, for the Standard reference suggestions on datasets and
// codelists. Refreshed at boot and after the standards file is saved.
let standardsCache = [];
async function refreshStandardsCache() {
  try {
    // A new tree may not have standards.yaml yet: ask the (never-404) list first, so a
    // missing file isn't a failed request in the console (UAT F7).
    if (!(await API.items("standards")).length) {
      standardsCache = [];
      return;
    }
    const { data } = await API.get("standards", "standards");
    standardsCache = (data && data.standards) || [];
  } catch {
    standardsCache = [];
  }
}
// The shortest `standard:` reference to each entry: its Name or, where several share it,
// with the publishing set and/or version ("CDISC/NCI ADaM"). Mirrors core standard_ref.py.
function standardNames(type) {
  const forms = (st) => {
    const text = (...parts) => [st.name, ...parts].filter(Boolean).join(" ");
    return [text(), text(st.publishing_set), text(st.version), text(st.publishing_set, st.version)];
  };
  const named = standardsCache.filter((st) => st.name);
  const matching = (ref) => {
    const want = refSlug(ref);
    const exact = named.filter((st) => refSlug(st.name) === want);
    return exact.length ? exact : named.filter((st) => forms(st).some((f) => refSlug(f) === want));
  };
  return named.filter((st) => !type || st.type === type).map((st) => forms(st).find((f) => matching(f).length === 1)).filter(Boolean);
}

// documents.yaml's document names, for suggestions on every document reference.
let documentsCache = [];
async function refreshDocumentsCache() {
  try {
    // A new tree may not have documents.yaml yet: ask the (never-404) list first, so a
    // missing file isn't a failed request in the console (UAT F7).
    if (!(await API.items("documents")).length) {
      documentsCache = [];
      return;
    }
    const { data } = await API.get("documents", "documents");
    documentsCache = ((data && data.documents) || []).map((d) => d.name).filter(Boolean);
  } catch {
    documentsCache = [];
  }
}
function documentNames() {
  return documentsCache;
}
// Datasets, their variables and value lists (GET /api/refs), for suggestions on the
// DATASET.VARIABLE-style reference fields. Refreshed at boot, after saving a dataset or
// value list, and after a rename. Saved files only - like documentsCache.
let refsCache = { datasets: [], valuelists: [], codelists: [] };
async function refreshRefsCache() {
  try {
    refsCache = { codelists: [], ...(await API.refs()) };
  } catch {
    refsCache = { datasets: [], valuelists: [], codelists: [] };
  }
}
// oid.slugify: how a `codelist:` name reference resolves to a codelist (by slug of name).
function refSlug(s) {
  return String(s || "").toUpperCase().replace(/[^A-Z0-9._]+/g, ".").replace(/\.{2,}/g, ".").replace(/^\.+|\.+$/g, "");
}
// A variable's Codelist against what an attached IG names for it (`hint` = one
// variable-hints entry). Matches on name slug, or - for a sponsor-renamed / subset codelist
// - on the referenced codelist's nci_code equalling the standard's C-code. An amber
// nudge only (sponsors may legitimately deviate); null when it can't be judged: no hint,
// an oid: literal, or a reference to a codelist that isn't saved yet.
function codelistStandardCheck(v, hint) {
  // A C-code with no resolved name (no attached CT file has it) still counts.
  const names = (hint && hint.codelist) || [];
  const ccodes = (hint && hint.codelist_ccode) || [];
  if (!names.length && !ccodes.length) return null;
  const labels = (hint.sources || [])
    .filter((s) => s.codelist || s.codelist_ccode)
    .map((s) => (s.codelist && s.codelist_ccode ? `${s.codelist} (${s.codelist_ccode})` : s.codelist || s.codelist_ccode));
  const want = [...new Set(labels.length ? labels : [...names, ...ccodes])].join(" or ");
  // tree codelists already carrying the standard's C-code - the likely fix
  const have = refsCache.codelists.filter((c) => c.nci_code && ccodes.includes(c.nci_code)).map((c) => c.name);
  const tip = have.length ? ` This tree has ${have.join(", ")}.` : "";
  const ref = typeof v === "string" ? v.trim() : "";
  if (!ref) return { warn: true, msg: `Standard expects codelist ${want}.${tip}` };
  if (/^oid:/i.test(ref)) return null;
  if (names.some((n) => refSlug(n) === refSlug(ref))) return null;
  const cl = refsCache.codelists.find((c) => refSlug(c.name) === refSlug(ref));
  if (!cl) return null;
  if (cl.nci_code && ccodes.includes(cl.nci_code)) return null;
  return { warn: true, msg: `Standard expects codelist ${want}; "${cl.name}" ${cl.nci_code ? `is ${cl.nci_code}` : "has no NCI Code"}.${tip}` };
}
function datasetNameList() {
  return refsCache.datasets.map((d) => d.name);
}
function variablesOf(datasetName) {
  const lc = (datasetName || "").trim().toUpperCase();
  const ds = refsCache.datasets.find((d) => d.name.toUpperCase() === lc);
  return ds ? ds.variables : [];
}
// DATASET.VARIABLE for every variable, plus DATASET.VARIABLE.ENTRY for every value-level
// item - what same_as:, parameter: and a where-clause condition's variable: resolve to.
function itemRefList() {
  const out = [];
  for (const d of refsCache.datasets) for (const v of d.variables) out.push(`${d.name}.${v}`);
  for (const vl of refsCache.valuelists) for (const e of vl.entries) out.push(`${vl.dataset}.${vl.variable}.${e}`);
  return out;
}
// valuelist: on a variable - a bare VARIABLE for the dataset being edited, or
// DATASET.VARIABLE for any other.
function valuelistRefList(currentDataset) {
  const cur = (currentDataset || "").toUpperCase();
  return refsCache.valuelists.map((vl) => (vl.dataset.toUpperCase() === cur ? vl.variable : `${vl.dataset}.${vl.variable}`));
}
// Does a DATASET.VARIABLE[.ENTRY] text name a saved item? null when it does, or when it
// can't be judged (an oid: literal, nothing loaded yet); an amber warning otherwise -
// the build is the real gate, this only catches typos early.
function itemRefCheck(v) {
  if (v == null || typeof v !== "string" || !v.trim() || !refsCache.datasets.length) return null;
  const known = new Set(itemRefList().map((s) => s.toUpperCase()));
  return known.has(v.trim().toUpperCase()) ? null : { warn: true, msg: `${v} isn't a saved variable (DATASET.VARIABLE)` };
}

// `base` is the object as loaded from disk. A key that was already null there and still is
// stays in the payload: the server merge drops any key the payload omits, and pruning it
// deleted every blank `key:` in the file on any save - with its comment (`standard:  # ->
// ...`) - though nobody touched it (UAT F2). A cleared field (non-null on disk) still goes.
function pruneNulls(value, base) {
  if (Array.isArray(value)) return value.map((v, i) => pruneNulls(v, loadedCounterpart(base, v, i)));
  if (value && typeof value === "object") {
    const b = base && typeof base === "object" && !Array.isArray(base) ? base : null;
    const out = {};
    for (const [k, v] of Object.entries(value)) {
      if (v === null || v === undefined) {
        if (v === null && b && Object.prototype.hasOwnProperty.call(b, k) && b[k] === null) out[k] = null;
        continue;
      }
      out[k] = pruneNulls(v, b ? b[k] : undefined);
    }
    return out;
  }
  return value;
}

// The loaded version of list item `item` - matched by identity (name / code / context, like
// the server merge) so a reordered row still finds its original, else by position.
function loadedCounterpart(base, item, i) {
  if (!Array.isArray(base) || !item || typeof item !== "object" || Array.isArray(item)) return undefined;
  for (const f of ["name", "code", "context"]) {
    if (typeof item[f] === "string" && item[f]) return base.find((b) => b && typeof b === "object" && b[f] === item[f]);
  }
  return base[i];
}
const JOIN_COMMENT_HINT ="Needed only when the conditions use more than one dataset: say how their records are matched (e.g. by USUBJID).";

// A CDISC / SAS-v5-transport variable name is uppercase, ≤8 chars, starts with a letter or
// underscore, and is letters/digits/underscore throughout - and a `--`-prefixed or
// lowercase-templated name (SMQzzSC, --SEQ) is a placeholder that should have been
// instantiated. None of this is rejected on save (the model takes any `str`); this just
// returns an amber {warn} so the field flags it. Returns null for a blank value -
// required-ness is a separate (hard) check.
function variableNameWarnings(v) {
  const name = (v == null ? "" : String(v)).trim();
  if (!name) return null;
  // A `--`/`xx`-style placeholder: report only that - the "bad start char" / "bad chars"
  // rules below would just be noise on a name that's meant to be replaced wholesale.
  if (name.startsWith("--")) {
    return { warn: true, msg: "starts with “--”: replace the domain-prefix placeholder with the real domain" };
  }
  const issues = [];
  if (name.length > 8) issues.push(`${name.length} chars - over the 8-char SAS v5 transport limit`);
  if (/[a-z]/.test(name)) issues.push("has lowercase letters - CDISC names are uppercase; a templated name must be instantiated");
  if (!/^[A-Za-z_]/.test(name)) issues.push("must start with a letter or underscore");
  if (/[^A-Za-z0-9_]/.test(name)) issues.push("has characters other than letters, digits and underscore");
  return issues.length ? { warn: true, msg: issues.join("; ") } : null;
}
