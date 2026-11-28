// define edit - a small, dependency-free (no build step) editor UI over the
// /api/kinds/{kind}/items/{key} REST API in server.py.
//
// Editing model: loading an object clones the FULL loaded JSON into
// `state.working`. Every widget mutates a specific key of that object in
// place (`working.name = ...`, `working.variables[i].label = ...`) rather
// than rebuilding the payload from only the fields a widget exists for -
// that's what lets a field this UI has no dedicated control for (e.g. a rare
// nested attribute) still round-trip untouched: it was never removed from
// `working` in the first place. On Save the *whole* working object is PUT
// back; the server (tree.py's _merge) folds it into the on-disk YAML,
// preserving comments on whatever key or list item didn't change shape.
//
// Every editor also has a raw-JSON fallback (see rawToggle()) for whatever
// this session's structured widgets don't cover - full editability without
// full hand-built coverage of every nested model.

// Kinds addressed by a fixed file (study.yaml/standards.yaml/documents.yaml) rather
// than one file per item - no "new"/"delete", and "used by/orphan" isn't a meaningful
// question at that granularity (see usages.py's own note on this).
const SINGLETON_KINDS = { study: true, standards: true, documents: true };
// Kinds whose references resolve by `name:` (the rest by file path) - a Name edit is a rename.
const NAME_KINDS = new Set(["datasets", "codelists"]);

const state = {
  kinds: [],
  itemsByKind: {},
  selection: null, // {kind, key}
  working: null,
  usages: null, // {used_by: [{kind,key,label,field}], orphan} for the current selection
  raw: false,
  autosave: false,
  dirty: false,
};

// Set by renderEditor() to its doSave() closure, so field widgets (which don't have
// access to that closure) can trigger a save via notifyDirty() when autosave is on.
let currentSave = null;
let autosaveTimer = null;
const AUTOSAVE_DEBOUNCE_MS = 900;

function notifyDirty() {
  state.dirty = true;
  updateDirtyIndicator();
  if (!state.autosave || !currentSave) return;
  clearTimeout(autosaveTimer);
  autosaveTimer = setTimeout(() => currentSave({ keepName: true }), AUTOSAVE_DEBOUNCE_MS);
}

function updateDirtyIndicator() {
  const el = document.getElementById("dirty-indicator");
  if (!el) return;
  if (state.pendingRename) el.textContent = "Name change - press Save to rename everywhere";
  else el.textContent = state.dirty ? (state.autosave ? "saving…" : "unsaved changes") : "";
}

// Closing/reloading the tab with an unsaved edit would silently discard it - same risk
// notifyDirty()'s autosave path exists to avoid, but autosave can be off, or a save may
// still be sitting in its debounce window. state.dirty is already false the instant a
// save actually lands (doSave(), the autosave path, and resetEditingState() all clear
// it), so this only fires when there's something genuinely unsaved. No custom message:
// every modern browser shows its own generic text regardless of returnValue's content -
// setting it (old-style) alongside preventDefault() (current standard) is what actually
// triggers the native confirm dialog across browsers.
window.addEventListener("beforeunload", (e) => {
  if (!state.dirty) return;
  e.preventDefault();
  e.returnValue = "";
});

// ---------------------------------------------------------------------------
// API
// ---------------------------------------------------------------------------

function encodeKey(key) {
  return key.split("/").map(encodeURIComponent).join("/");
}

// A thin indeterminate bar at the top of the window shows while any request is in
// flight - every call routes through apiGet/apiSend, so this covers boot, object
// switches, saves and the scaffold/standards calls without each wiring its own spinner.
let pendingRequests = 0;
function requestStarted() {
  pendingRequests += 1;
  const bar = document.getElementById("load-bar");
  if (bar) bar.classList.add("active");
}
function requestFinished() {
  pendingRequests = Math.max(0, pendingRequests - 1);
  if (pendingRequests === 0) {
    const bar = document.getElementById("load-bar");
    if (bar) bar.classList.remove("active");
  }
}

async function apiGet(url) {
  requestStarted();
  try {
    const r = await fetch(url);
    const body = await r.json();
    if (!r.ok) throw { status: r.status, body };
    return body;
  } finally {
    requestFinished();
  }
}

async function apiSend(method, url, data) {
  requestStarted();
  try {
    const r = await fetch(url, {
      method,
      headers: data !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: data !== undefined ? JSON.stringify(data) : undefined,
    });
    const body = await r.json();
    if (!r.ok) throw { status: r.status, body };
    return body;
  } finally {
    requestFinished();
  }
}

// A centered spinner + label, for a pane whose content is still being fetched.
function loadingBlock(text) {
  return el("div", { class: "loading-block" }, [el("span", { class: "spinner" }), text || "Loading…"]);
}

const API = {
  info: () => apiGet("/api/info"),
  kinds: () => apiGet("/api/kinds"),
  items: (kind) => apiGet(`/api/kinds/${kind}/items`),
  get: (kind, key) => apiGet(`/api/kinds/${kind}/items/${encodeKey(key)}`),
  save: (kind, key, data) => apiSend("PUT", `/api/kinds/${kind}/items/${encodeKey(key)}`, data),
  remove: (kind, key) => apiSend("DELETE", `/api/kinds/${kind}/items/${encodeKey(key)}`),
  rename: (kind, key, body) => apiSend("POST", `/api/kinds/${kind}/items/${encodeKey(key)}/rename`, body),
  renameVariable: (key, oldName, newName) => apiSend("POST", `/api/kinds/datasets/items/${encodeKey(key)}/rename-variable`, { old: oldName, new: newName }),
  refs: () => apiGet("/api/refs"),
  getEditorState: () => apiGet("/api/state"),
  putEditorState: (data) => apiSend("PUT", "/api/state", data),
  putDatasetOrder: (order) => apiSend("PUT", "/api/datasets/order", { order }),
  setupStatus: () => apiGet("/api/setup/status"),
  setupRecent: () => apiGet("/api/setup/recent"),
  setupBrowse: (path) => apiGet(`/api/setup/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`),
  setupOpen: (path) => apiSend("POST", "/api/setup/open", { path }),
  setupInit: (body) => apiSend("POST", "/api/setup/init", body),
};

// ---------------------------------------------------------------------------
// DOM helpers
// ---------------------------------------------------------------------------

function el(tag, props, children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") e.className = v;
    else if (k === "html") e.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) e.setAttribute(k, v);
  }
  for (const c of [].concat(children || [])) {
    if (c === null || c === undefined) continue;
    e.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
  }
  return e;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function get(obj, path) {
  return path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj);
}

function set(obj, path, value) {
  const parts = path.split(".");
  const last = parts.pop();
  let node = obj;
  for (const p of parts) {
    if (node[p] == null) node[p] = {};
    node = node[p];
  }
  node[last] = value;
}

// ---------------------------------------------------------------------------
// Field widgets - each takes (label, value, onChange, opts) and returns a .field-row
// ---------------------------------------------------------------------------

function fieldRow(label, control, hint) {
  return el("div", { class: "field-row" }, [el("label", {}, label), control, hint ? el("div", { class: "field-hint" }, hint) : null]);
}

// Live validation on a field row (or a table cell wrapper): `validate(value)` returns
// null when fine, a string for an error, or {msg, warn:true} for a softer amber flag.
// Re-runs on every input/change bubbling out of the row, reading the control's own value
// (so it doesn't need the item/key). Purely a visual aid - the server's pydantic pass is
// still what actually blocks a bad save.
function attachValidation(row, validate) {
  if (typeof validate !== "function") return row;
  const msg = el("div", { class: "field-error" });
  row.appendChild(msg);
  const run = () => {
    const input = row.querySelector("input, select, textarea");
    const value = !input ? "" : input.type === "checkbox" ? input.checked : input.value;
    const r = validate(value);
    const warn = !!r && typeof r === "object" && r.warn;
    row.classList.toggle("has-error", !!r && !warn);
    row.classList.toggle("has-warn", warn);
    msg.textContent = r ? r.msg || r : "";
  };
  row.addEventListener("input", run);
  row.addEventListener("change", run);
  row.revalidate = run; // for a check that depends on other fields (joinCommentCheck)
  run();
  return row;
}

// A few reusable validators for the field specs / *Field opts.
function requiredField(label) {
  return (v) => (v == null || String(v).trim() === "" ? `${label} is required` : null);
}
function maxLenField(label, max) {
  return (v) => (v && String(v).length > max ? { warn: true, msg: `${String(v).length} chars - over the ${max}-char limit` } : null);
}

// The datasets a where clause's conditions test, from each `DATASET.VARIABLE` reference -
// the same count the build makes (core xml_emit._where_clause_def). An oid:LITERAL
// condition shows no dataset here, so it isn't counted (the build still counts it when
// the tree defines that OID).
function conditionDatasets(conditions) {
  const names = new Set();
  for (const c of Array.isArray(conditions) ? conditions : []) {
    const v = c && typeof c.variable === "string" ? c.variable.trim() : "";
    if (v.includes(".")) names.add(v.split(".")[0].trim().toUpperCase());
  }
  return [...names].sort();
}
// Define-XML requires a join comment on a where clause that tests more than one dataset.
// `getConditions()` is read at check time, so the field can re-check as conditions change.
function joinCommentCheck(getConditions) {
  return (v) => {
    const ds = conditionDatasets(getConditions());
    if (ds.length < 2 || (v && String(v).trim())) return null;
    return `These conditions use ${ds.length} datasets (${ds.join(", ")}) - add a comment explaining how they are joined`;
  };
}
// Re-run `row`'s validation whenever anything inside `scope` changes - including the
// add/remove/move buttons of a list editor, which mutate the list on click.
// A comma-separated list field's value as validators see it: attachValidation passes the
// input's raw text, a direct call may pass the parsed array.
function splitList(v) {
  return Array.isArray(v) ? v : String(v || "").split(",").map((x) => x.trim()).filter(Boolean);
}
function revalidateOnEdit(scope, row) {
  for (const ev of ["input", "change", "click"]) scope.addEventListener(ev, () => row.revalidate && row.revalidate());
}

// The condition list of a where clause - shared by named where clauses and a value-list
// entry's own (inline) conditions, so both read and behave the same.
function whereConditionsEditor(viewKey, conditions) {
  return toggleableListEditor(
    viewKey,
    conditions,
    [
      { key: "variable", label: "Variable", kind: "ref", hint: "DATASET.VARIABLE (e.g. ADLB.PARAMCD), or oid:LITERAL.", suggest: () => itemRefList(), validate: itemRefCheck },
      { key: "comparator", label: "Comparator", kind: "select", options: ["EQ", "NE", "LT", "LE", "GT", "GE", "IN", "NOTIN"], required: true },
      { key: "values", label: "Values", kind: "stringlist", hint: "More than one value requires IN or NOTIN." },
    ],
    { newItem: () => ({ variable: "", comparator: "EQ", values: [] }), addLabel: "+ Add condition", summary: (item) => `${refToText(item.variable) || "?"} ${item.comparator || ""} ${(item.values || []).join(",")}` }
  );
}
// The "Applies when" sub-form for a `where:` field - a named where clause (a string
// ref), or conditions written in place (a list), plus "all records" (no `where:` at all)
// when `opts.optional` (an ARM analysis dataset). A radio switches between them; each
// side's last value is kept for the session, so flipping back loses nothing.
// `opts.commentKey` names the sibling field holding the join comment of written-in-place
// conditions (a value-list entry's `comment:`) - core ignores it for a named where clause
// (that one carries its own), so it's shown only for in-place conditions, or when a stale
// value is there to clean up. Without one (ARM), in-place conditions spanning datasets
// can't be documented at all, so they're flagged with a pointer to a named where clause.
function whereEditor(item, opts = {}) {
  const box = el("div", { class: "where-editor" });
  const modeOf = () => (Array.isArray(item.where) ? "inline" : item.where == null && opts.optional ? "all" : "named");
  const kept = { named: modeOf() === "named" ? item.where : "", inline: modeOf() === "inline" ? item.where : [] };
  const group = `where-mode-${Math.random().toString(36).slice(2)}`;
  const radio = (mode, label) =>
    el("label", { class: "radio" }, [
      el("input", { type: "radio", name: group, value: mode, ...(modeOf() === mode ? { checked: "" } : {}), onchange: () => {
        const cur = modeOf();
        if (cur !== "all") kept[cur] = item.where;
        if (mode === "all") delete item.where;
        else item.where = kept[mode];
        notifyDirty();
        render();
      } }),
      label,
    ]);
  const body = el("div", {});
  const render = () => {
    clear(body);
    const mode = modeOf();
    if (mode === "inline") {
      body.appendChild(whereConditionsEditor(opts.viewKey, item.where));
      if (opts.commentKey) {
        const comment = refField("Join comment", item[opts.commentKey], (v) => (item[opts.commentKey] = v), { hint: JOIN_COMMENT_HINT, validate: joinCommentCheck(() => item.where), onPicker: openCommentPicker });
        comment.style.marginTop = "14px";
        body.appendChild(comment);
        revalidateOnEdit(body, comment);
      } else {
        const note = el("div", { class: "field-error", style: "margin-top:6px;" });
        const update = () => {
          const ds = conditionDatasets(item.where);
          note.textContent = ds.length > 1 ? `These conditions use ${ds.length} datasets (${ds.join(", ")}), which needs a join comment - make them a named where clause and add the comment there` : "";
        };
        for (const ev of ["input", "change", "click"]) body.addEventListener(ev, update);
        update();
        body.appendChild(note);
      }
    } else if (mode === "named") {
      body.appendChild(refField("Where clause", item.where, (v) => (item.where = v), { hint: "Name of a where clause under whereclauses/ (e.g. alt-week4), or oid:LITERAL. Its join comment, if needed, goes on that where clause. Double-click to search or create.", suggestions: (state.itemsByKind.whereclauses || []).map((w) => w.key), onPicker: openWhereClausePicker }));
      if (opts.commentKey && item[opts.commentKey]) {
        body.appendChild(refField("Join comment", item[opts.commentKey], (v) => (item[opts.commentKey] = v), { validate: (v) => (v ? { warn: true, msg: "Not used with a named where clause - clear it, or put it on the where clause itself" } : null) }));
      }
    }
  };
  const choices = [
    opts.optional ? radio("all", "all records") : null,
    radio("named", "a named where clause matches"),
    radio("inline", "these conditions match"),
  ];
  box.appendChild(el("div", { class: "field-row" }, [el("label", {}, opts.label || "Applies when"), el("div", { class: "radio-group" }, choices)]));
  box.appendChild(body);
  render();
  return box;
}

// An optional nested object (`documentation:`, `programming_code:`, a single
// `document:`) edited through plain fields: the fields write into `obj`, and `commit()`
// - run after every edit inside the sub-form - attaches it to `parent[key]`, or removes
// the key once every field is blank again, so an untouched sub-form never saves an empty
// `{}` (or an object the model would reject for a missing required field).
function lazyObject(parent, key) {
  const obj = parent[key] && typeof parent[key] === "object" ? parent[key] : {};
  const blank = (v) => v == null || v === "" || (Array.isArray(v) && !v.length) || (typeof v === "object" && !Array.isArray(v) && Object.values(v).every(blank));
  const commit = () => {
    for (const k of Object.keys(obj)) if (blank(obj[k])) delete obj[k];
    if (blank(obj)) delete parent[key];
    else parent[key] = obj;
  };
  return { obj, commit };
}
// An optional list field (`subclasses:`, `documents:`, ...): the list editor works on
// `list`, and `commit()` attaches it to `parent[key]` while it has items and deletes the
// key when it's empty - so opening and saving an object never adds a `key: []` line.
function optionalList(parent, key) {
  const list = Array.isArray(parent[key]) ? parent[key] : [];
  const commit = () => {
    if (list.length) parent[key] = list;
    else delete parent[key];
  };
  return { list, commit };
}
function commitOnEdit(scope, commit) {
  for (const ev of ["input", "change", "click"]) scope.addEventListener(ev, commit);
}

// One `def:DocumentRef` ({ref, pages, title}) as plain fields - the single-ref
// counterpart of documentRefListEditor.
function documentRefFields(parent, key, opts = {}) {
  const { obj, commit } = lazyObject(parent, key);
  const box = el("div", {}, [
    el("div", { class: "two-col" }, [
      refField(opts.label || "Document", obj.ref, (v) => (obj.ref = v), { hint: opts.hint || "A document from documents.yaml, by name.", validate: opts.validate, suggestions: documentNames() }),
      pagesField(obj, "pages"),
    ]),
    textField("Page-link title", obj.title, (v) => (obj.title = v), { hint: "Optional label for the page link (def:PDFPageRef/@Title)." }),
  ]);
  commitOnEdit(box, commit);
  return box;
}

// An analysis result's `documentation:` (where the method is described) and
// `programming_code:` (the program that produced it - code pasted here, or a reference
// to a submitted program file; the model takes exactly one).
function armDocumentationFields(result) {
  const { obj, commit } = lazyObject(result, "documentation");
  const box = el("fieldset", {}, [
    el("legend", {}, "Documentation"),
    textareaField("Description", obj.description, (v) => (obj.description = v), { hint: "How the analysis is done, or where it's described (e.g. See SAP section 9.2)." }),
    documentRefFields(obj, "document", { hint: "Optional: the document describing it (e.g. the SAP)." }),
  ]);
  commitOnEdit(box, commit);
  return box;
}
function armProgrammingCodeFields(result) {
  const { obj, commit } = lazyObject(result, "programming_code");
  const kept = { code: obj.code, document: obj.document };
  const group = `pc-mode-${Math.random().toString(36).slice(2)}`;
  const modeOf = () => (obj.document ? "document" : "code");
  let mode = modeOf();
  const body = el("div", {});
  const render = () => {
    clear(body);
    if (mode === "code") {
      body.appendChild(textareaField("Code", obj.code, (v) => (obj.code = v), { code: true }));
    } else {
      body.appendChild(documentRefFields(obj, "document", { label: "Program file", hint: "The submitted program, from documents.yaml, by name." }));
    }
  };
  const radio = (m, label) =>
    el("label", { class: "radio" }, [
      el("input", { type: "radio", name: group, value: m, ...(mode === m ? { checked: "" } : {}), onchange: () => {
        if (mode === "code") kept.code = obj.code; else kept.document = obj.document;
        delete obj.code; delete obj.document;
        mode = m;
        if (m === "code" && kept.code) obj.code = kept.code;
        if (m === "document" && kept.document) obj.document = kept.document;
        notifyDirty();
        render();
      } }),
      label,
    ]);
  const box = el("fieldset", {}, [
    el("legend", {}, "Programming code"),
    textField("Context", obj.context, (v) => (obj.context = v), { hint: "Language and version, e.g. SAS 9.4 or R 4.4." }),
    el("div", { class: "field-row" }, [el("label", {}, "Code is"), el("div", { class: "radio-group" }, [radio("code", "written here"), radio("document", "in a submitted program file")])]),
    body,
  ]);
  render();
  commitOnEdit(box, commit);
  return box;
}

// Everything under one analysis result besides its scalar fields: the datasets it reads
// (each with its variables and an optional subset), the join comment those need when
// there's more than one, documentation and programming code.
function armResultDetails(result) {
  if (!result.datasets) result.datasets = [];
  const box = el("div", {});
  box.appendChild(el("h4", { class: "sub-heading" }, "Analysis datasets"));
  box.appendChild(
    toggleableListEditor(
      "analysis_results.datasets",
      result.datasets,
      [
        { key: "dataset", label: "Dataset", kind: "ref", hint: "Dataset name, e.g. ADLB.", validate: requiredField("Dataset"), suggest: () => datasetNameList() },
        {
          key: "variables", label: "Variables", kind: "stringlist", hint: "Comma-separated variables of this dataset used in the analysis, e.g. AVAL, CHG.",
          validate: (v, ds) => {
            const known = variablesOf(refToText(ds.dataset));
            const missing = known.length ? splitList(v).filter((n) => !known.includes(n)) : [];
            return missing.length ? { warn: true, msg: `Not variables of ${refToText(ds.dataset)}: ${missing.join(", ")}` } : null;
          },
        },
      ],
      {
        newItem: () => ({ dataset: "", variables: [] }),
        addLabel: "+ Add analysis dataset",
        summary: (ds) => `${refToText(ds.dataset) || "?"}: ${(ds.variables || []).map(refToText).join(", ")}`,
        extra: (ds) => whereEditor(ds, { viewKey: "analysis_results.datasets.where", optional: true, label: "Records used" }),
      }
    )
  );
  const none = el("div", { class: "field-error" });
  const updateNone = () => (none.textContent = (result.datasets || []).length ? "" : "A result needs at least one analysis dataset - define.xml requires one (arm:AnalysisDatasets).");
  for (const ev of ["input", "change", "click"]) box.addEventListener(ev, updateNone);
  updateNone();
  box.appendChild(none);
  const join = refField("Join comment", result.join_comment, (v) => (result.join_comment = v), {
    hint: "Needed only when the result uses more than one dataset: say how their records are matched (e.g. by USUBJID).",
    onPicker: openCommentPicker,
    validate: (v) => ((result.datasets || []).length > 1 && !(v && String(v).trim()) ? `This result uses ${result.datasets.length} datasets - add a comment explaining how they are joined` : null),
  });
  join.style.marginTop = "14px";
  box.appendChild(join);
  revalidateOnEdit(box, join);
  box.appendChild(armDocumentationFields(result));
  box.appendChild(armProgrammingCodeFields(result));
  return box;
}

// Schema vocabularies, from GET /api/schema/enums (core defineyaml.ct, pinned to the
// vendored XSDs by tests): the closed enumerations (StandardName, StandardPublishingSet,
// ItemGroupClass) render as selects - any other value makes define.xml schema-invalid -
// while ARM's AnalysisReason / AnalysisPurpose are unions with free text, so suggestions
// only. Filled in place by boot() before anything renders.
const ENUMS = { standard_names: [], standard_publishing_sets: [], item_group_classes: [], analysis_reasons: [], analysis_purposes: [] };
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
    const { data } = await API.get("standards", "standards");
    standardsCache = (data && data.standards) || [];
  } catch {
    standardsCache = [];
  }
}
// Names a `standard:` reference can use: only a Name unique across standards.yaml
// resolves by name (core linker.standard_lookup_key); a shared one needs oid:LITERAL.
function standardNames(type) {
  const counts = {};
  for (const st of standardsCache) counts[st.name] = (counts[st.name] || 0) + 1;
  return standardsCache.filter((st) => (!type || st.type === type) && st.name && counts[st.name] === 1).map((st) => st.name);
}

// documents.yaml's document names, for suggestions on every document reference.
let documentsCache = [];
async function refreshDocumentsCache() {
  try {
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
let refsCache = { datasets: [], valuelists: [] };
async function refreshRefsCache() {
  try {
    refsCache = await API.refs();
  } catch {
    refsCache = { datasets: [], valuelists: [] };
  }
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

function pruneNulls(value) {
  if (Array.isArray(value)) return value.map(pruneNulls);
  if (value && typeof value === "object") {
    const out = {};
    for (const [k, v] of Object.entries(value)) if (v !== null && v !== undefined) out[k] = pruneNulls(v);
    return out;
  }
  return value;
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

// Every field widget's onChange goes through this so an edit anywhere marks the
// object dirty and (if autosave is on) schedules a save - one place, rather than
// wiring notifyDirty() into each widget's own event listener individually.
function notified(onChange) {
  return (v) => {
    onChange(v);
    notifyDirty();
  };
}

// Each *Control builds the bare input/select/textarea element with its onChange wiring
// (notified, so notifyDirty()/autosave still fire) and nothing else - no label, no
// field-row wrapper. The matching *Field wraps one in fieldRow() for the vertical
// structured-form layout; buildCellFromSpec (below) uses the same controls bare, for a
// table layout where the column header already says what the field is.
function textControl(value, onChange, opts = {}) {
  onChange = notified(onChange);
  const input = el("input", { type: "text", oninput: (e) => onChange(e.target.value || null), placeholder: opts.placeholder || "" });
  input.value = value ?? "";
  if (opts.disabled) input.disabled = true;
  // opts.onCommit fires on `change` (blur / datalist pick), not every keystroke - for
  // fields that populate siblings and want a re-render once the value settles.
  if (opts.onCommit) input.addEventListener("change", () => opts.onCommit(input.value || null));
  return withDatalist(input, opts.suggestions);
}
function textField(label, value, onChange, opts = {}) {
  return attachValidation(fieldRow(label, textControl(value, onChange, opts), opts.hint), opts.validate);
}

function numberControl(value, onChange, opts = {}) {
  onChange = notified(onChange);
  const input = el("input", { type: "number", placeholder: opts.placeholder || "", oninput: (e) => onChange(e.target.value === "" ? null : Number(e.target.value)) });
  input.value = value ?? "";
  return input;
}
function numberField(label, value, onChange, opts = {}) {
  return attachValidation(fieldRow(label, numberControl(value, onChange), opts.hint), opts.validate);
}

function checkboxControl(value, onChange) {
  onChange = notified(onChange);
  const input = el("input", { type: "checkbox", onchange: (e) => onChange(e.target.checked) });
  input.checked = !!value;
  return input;
}
function checkboxField(label, value, onChange) {
  const wrap = el("label", { style: "display:flex;align-items:center;gap:6px;font-weight:600;font-size:12px;color:var(--text-dim);" }, [checkboxControl(value, onChange), label]);
  return el("div", { class: "field-row" }, [wrap]);
}

function textareaControl(value, onChange, opts = {}) {
  onChange = notified(onChange);
  const ta = el("textarea", { class: opts.code ? "code" : "", placeholder: opts.placeholder || "", oninput: (e) => onChange(e.target.value || null) });
  ta.value = value ?? "";
  return ta;
}
function textareaField(label, value, onChange, opts = {}) {
  return attachValidation(fieldRow(label, textareaControl(value, onChange, opts), opts.hint), opts.validate);
}

function selectControl(value, options, onChange, opts = {}) {
  onChange = notified(onChange);
  const select = el("select", { onchange: (e) => { onChange(e.target.value || null); select.classList.toggle("is-empty", !e.target.value); } });
  if (!opts.required) select.appendChild(el("option", { value: "" }, opts.placeholder || "-"));
  for (const opt of options) {
    const o = el("option", { value: opt }, opt);
    if (opt === value) o.selected = true;
    select.appendChild(o);
  }
  if (!value) select.classList.add("is-empty");
  return select;
}
function selectField(label, value, options, onChange, opts = {}) {
  return attachValidation(fieldRow(label, selectControl(value, options, onChange, opts), opts.hint), opts.validate);
}

function refToText(ref) {
  if (ref == null) return "";
  if (typeof ref === "string") return ref;
  if (typeof ref === "object" && ref.oid) return `oid:${ref.oid}`;
  return "";
}
function textToRef(text) {
  if (!text) return null;
  if (text.startsWith("oid:")) return { oid: text.slice(4).trim() };
  return text;
}
function refControl(value, onChange, opts = {}) {
  onChange = notified(onChange);
  const input = el("input", { type: "text", class: "ref-input", placeholder: opts.placeholder || "name, or oid:LITERAL", oninput: (e) => onChange(textToRef(e.target.value)) });
  input.value = refToText(value);
  // opts.onPicker(currentText, setValue): a double-click opens a search/create picker;
  // setValue(name) writes the choice back through the same `input` event path a keystroke
  // would, so attachValidation and notifyDirty()/autosave still fire.
  if (opts.onPicker) {
    input.title = "Double-click to search or create";
    input.addEventListener("dblclick", () =>
      opts.onPicker(input.value || "", (picked) => {
        input.value = picked || "";
        input.dispatchEvent(new Event("input", { bubbles: true }));
      })
    );
  }
  return withDatalist(input, opts.suggestions);
}
function refField(label, value, onChange, optsOrHint) {
  const opts = typeof optsOrHint === "string" || optsOrHint == null ? { hint: optsOrHint } : optsOrHint;
  return attachValidation(fieldRow(label, refControl(value, onChange, opts), opts.hint || "Reference by name, or oid:LITERAL for a literal OID override."), opts.validate);
}

// Wraps an <input> with a sibling <datalist> of suggestions (returns a fragment), or the
// bare input when there are none. Shared by textControl and refControl.
function withDatalist(input, suggestions) {
  if (!suggestions || !suggestions.length) return input;
  const listId = "dl-" + Math.random().toString(36).slice(2, 9);
  input.setAttribute("list", listId);
  const frag = document.createDocumentFragment();
  frag.appendChild(input);
  frag.appendChild(el("datalist", { id: listId }, suggestions.slice(0, 500).map((s) => el("option", { value: s }))));
  return frag;
}

function stringListControl(value, onChange, opts = {}) {
  onChange = notified(onChange);
  const input = el("input", { type: "text", placeholder: opts.placeholder || "", oninput: (e) => onChange(e.target.value ? e.target.value.split(",").map((s) => s.trim()).filter(Boolean) : []) });
  input.value = (value || []).join(", ");
  return input;
}
function stringListField(label, value, onChange, hint) {
  return fieldRow(label, stringListControl(value, onChange), hint || "Comma-separated.");
}

// def:PDFPageRef page references. The value is a union (matching the model's `Pages`):
//   [4, 5]            list of integers  -> Type="PhysicalRef", PageRefs
//   ["section2.1"]    list of strings   -> Type="NamedDestination", PageRefs
//   {first, last}     a page range      -> FirstPage/LastPage
// which the emitter infers Type back out from - so the editor just needs to round-trip
// the shape. A text field is the natural input: "4 5", "112-114", "section2.1".
function pagesToText(p) {
  if (p == null) return "";
  if (Array.isArray(p)) return p.join(" ");
  if (typeof p === "object" && p.first != null) return `${p.first}-${p.last}`;
  return "";
}
function textToPages(s) {
  s = (s || "").trim();
  if (!s) return null;
  const range = s.match(/^(\d+)\s*[-–]\s*(\d+)$/);
  if (range) return { first: Number(range[1]), last: Number(range[2]) };
  const parts = s.split(/[\s,]+/).filter(Boolean);
  return parts.every((x) => /^\d+$/.test(x)) ? parts.map(Number) : parts;
}
// Reads/writes item[key] directly (the value isn't a plain string, so the generic text
// spec can't drive it). `del` clears the key entirely when blank rather than leaving a
// null (keeps a saved DocumentRef/Origin free of an empty pages: line).
function pagesControl(item, key, opts = {}) {
  const input = el("input", {
    type: "text",
    class: opts.cell ? "" : "",
    placeholder: opts.placeholder || "e.g.  4 5   ·   112-114   ·   section2.1",
    oninput: (e) => {
      const v = textToPages(e.target.value);
      if (v == null) delete item[key];
      else item[key] = v;
      notifyDirty();
    },
  });
  input.value = pagesToText(item[key]);
  return input;
}
function pagesField(item, key, ctx = {}) {
  const box = el("div", ctx.cell ? {} : { class: "field-row" });
  if (!ctx.cell) box.appendChild(el("label", {}, "Pages"));
  box.appendChild(pagesControl(item, key, { cell: ctx.cell }));
  if (!ctx.cell) {
    box.appendChild(el("div", { class: "field-hint" }, "Space-separated PDF page numbers (PhysicalRef), a first–last range, or PDF bookmark names (NamedDestination). Type is inferred from the values."));
  }
  return box;
}

// A list-of-DocumentRef editor ({ref, pages, title}) - used wherever the model nests
// `list[DocumentRef]` (MethodDef.documents, CommentDef.documents). `pages`/`title` map to
// the optional def:PDFPageRef child.
function documentRefListEditor(viewKey, list) {
  return toggleableListEditor(viewKey, list, [
    { key: "ref", label: "Document", kind: "ref", hint: "A document from documents.yaml, by name.", suggest: () => documentNames() },
    { key: "pages", label: "Pages", kind: "custom", render: (item, ctx) => pagesField(item, "pages", ctx) },
    { key: "title", label: "Page-link title", kind: "text", hint: "def:PDFPageRef/@Title - an optional, more descriptive label for the page link." },
  ], {
    newItem: () => ({ ref: null }),
    addLabel: "+ Add document reference",
    summary: (item) => `${refToText(item.ref) || "(no document)"}${item.pages != null ? "  ·  p. " + pagesToText(item.pages) : ""}`,
  });
}

// Per-item collapse state, keyed by object identity rather than list index (so it
// survives reordering/insertion/removal of *other* items) and kept out of the data
// object itself (it must never end up in the JSON sent to the server). A list
// longer than COLLAPSE_DEFAULT_THRESHOLD starts collapsed - useful for a 150-variable
// dataset - a short one starts open.
const collapseState = new WeakMap();
const COLLAPSE_DEFAULT_THRESHOLD = 5;

function isCollapsed(item, list) {
  return collapseState.has(item) ? collapseState.get(item) : list.length > COLLAPSE_DEFAULT_THRESHOLD;
}

// Which field identifies an item within its list (checked in this order - the first
// one present on the item wins), and which field is its human-readable companion, per
// kind of card: Variable {name, label}, Term {code, decode}, Expression {context, -},
// StandardDef/Document/ValueListEntry/AnalysisResult {name, -}. A card with neither
// (RangeCheck: variable/comparator/values) duplicates with no prompt - nothing on it
// works as a name two entries could collide on.
const DUPLICATE_IDENTITY_FIELDS = ["name", "code", "context"];
const DUPLICATE_LABEL_FIELDS = ["label", "decode"];

// Resolves to a non-blank value not in `existingValues`, or null when cancelled - a clash
// is reported inline and the dialog stays open.
function promptUniqueValue(message, suggested, existingValues, title = "Choose a name") {
  return uiPrompt(message, suggested, {
    title,
    validate: (v) => (existingValues.includes(v) ? `"${v}" is already used in this list - duplicate names collide when the file builds. Pick a different one.` : null),
  });
}

// Deep-clones `item` and, if it has a name/code/context, prompts for a new one (and a
// new label/decode, if it has one) before returning it - never silently produces two
// list entries with the same identity, which would derive the same OID and hard-fail
// `define build`'s collision check. Returns null if the user cancels the identity
// prompt (a cancelled label prompt just keeps the original label).
async function duplicateItem(item, list) {
  const clone = JSON.parse(JSON.stringify(item));
  const idField = DUPLICATE_IDENTITY_FIELDS.find((f) => f in item);
  if (idField) {
    const existing = list.map((i) => i[idField]).filter((v) => v !== undefined);
    const newValue = await promptUniqueValue(`New ${idField} for the duplicate (must be unique in this list):`, `${item[idField]}_COPY`, existing, "Duplicate");
    if (newValue === null) return null;
    clone[idField] = newValue;
  }
  const labelField = DUPLICATE_LABEL_FIELDS.find((f) => f in item);
  if (labelField) {
    const newLabel = await uiPrompt(`New ${labelField} for the duplicate:`, item[labelField] || "", { title: "Duplicate", allowBlank: true });
    if (newLabel) clone[labelField] = newLabel;
  }
  return clone;
}

// A reusable "list of objects" editor: collapsible cards with a summary header, a
// remove button, and per-item fields built from `fields` (a spec array consumed by
// buildFieldFromSpec). `list` is mutated in place; card summaries are only re-read
// on add/remove/collapse-toggle, not on every keystroke, to avoid fighting
// text-input focus.
function cardListEditor(list, fields, opts) {
  const container = el("div", { class: "card-list" });
  const summary = opts.summary || ((item) => item.name || item.code || item.context || "");
  // Native HTML5 drag-and-drop: set on drag start, read (and cleared) on drop. Module-
  // scoped to this call's closure, not global, so dragging in one list can't be dropped
  // into another list's editor.
  let dragFromIdx = null;

  // Order is content here (CLAUDE.md §3: OrderNumber/KeySequence/etc. are always derived
  // from list position, never stored) - moving an item in this list is literally how a
  // user changes it, so this mutates `list` in place and marks the object dirty exactly
  // like editing any other field would.
  function moveItem(fromIdx, toIdx) {
    if (fromIdx === toIdx || fromIdx < 0 || fromIdx >= list.length || toIdx < 0 || toIdx >= list.length) return;
    const [moved] = list.splice(fromIdx, 1);
    list.splice(toIdx, 0, moved);
    notifyDirty();
    rerender();
  }

  function renderCard(item, idx) {
    const collapsed = isCollapsed(item, list);
    const card = el("div", {
      class: "expr-block",
      ondragover: (e) => {
        e.preventDefault();
        card.classList.add("drag-over");
      },
      ondragleave: () => card.classList.remove("drag-over"),
      ondrop: (e) => {
        e.preventDefault();
        card.classList.remove("drag-over");
        if (dragFromIdx !== null) moveItem(dragFromIdx, idx);
        dragFromIdx = null;
      },
    });
    const body = el("div", { hidden: collapsed || null });
    for (const spec of fields) {
      body.appendChild(buildFieldFromSpec(spec, item, { rerender }));
    }
    if (opts.extra) {
      const extra = opts.extra(item, () => (toggle.firstChild.textContent = `${collapsed ? "▸" : "▾"} ${summary(item) || `#${idx + 1}`}`));
      if (extra) body.appendChild(extra);
    }
    const toggle = el(
      "button",
      {
        type: "button",
        style: "border:none;background:none;cursor:pointer;font-weight:600;text-align:left;flex:1;padding:0;font-size:13px;",
        onclick: () => {
          collapseState.set(item, !isCollapsed(item, list));
          body.hidden = isCollapsed(item, list);
          toggle.firstChild.textContent = `${isCollapsed(item, list) ? "▸" : "▾"} ${summary(item) || `#${idx + 1}`}`;
        },
      },
      [el("span", {}, `${collapsed ? "▸" : "▾"} ${summary(item) || `#${idx + 1}`}`)]
    );
    const dragHandle = el(
      "span",
      {
        class: "drag-handle",
        draggable: "true",
        title: "Drag to reorder",
        ondragstart: (e) => {
          dragFromIdx = idx;
          e.dataTransfer.effectAllowed = "move";
        },
        ondragend: () => (dragFromIdx = null),
      },
      "⠿"
    );
    card.appendChild(
      el("div", { class: "expr-block-header" }, [
        dragHandle,
        toggle,
        el("button", { class: "row-move", type: "button", title: "Move up", disabled: idx === 0 ? "" : null, onclick: () => moveItem(idx, idx - 1) }, "▲"),
        el("button", { class: "row-move", type: "button", title: "Move down", disabled: idx === list.length - 1 ? "" : null, onclick: () => moveItem(idx, idx + 1) }, "▼"),
        ...(opts.rowActions ? opts.rowActions(item) : []),
        el(
          "button",
          {
            class: "row-duplicate",
            type: "button",
            title: "Duplicate",
            onclick: async () => {
              const copy = await duplicateItem(item, list);
              if (copy === null) return; // cancelled
              collapseState.set(copy, false); // a freshly duplicated item always opens expanded
              list.splice(idx + 1, 0, copy);
              notifyDirty();
              rerender();
            },
          },
          "⧉"
        ),
        el(
          "button",
          {
            class: "row-remove",
            type: "button",
            onclick: () => {
              list.splice(idx, 1);
              notifyDirty();
              rerender();
            },
          },
          "✕ remove"
        ),
      ])
    );
    card.appendChild(body);
    return card;
  }

  function rerender() {
    clear(container);
    if (list.length > 1) {
      container.appendChild(
        el("div", { style: "margin-bottom:8px;" }, [
          el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;margin-right:6px;", onclick: () => { list.forEach((i) => collapseState.set(i, true)); rerender(); } }, "Collapse all"),
          el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;", onclick: () => { list.forEach((i) => collapseState.set(i, false)); rerender(); } }, "Expand all"),
        ])
      );
    }
    list.forEach((item, idx) => container.appendChild(renderCard(item, idx)));
    container.appendChild(
      el(
        "button",
        {
          class: "row-add",
          type: "button",
          onclick: () => {
            const item = opts.newItem();
            collapseState.set(item, false); // a freshly added item always opens expanded
            list.push(item);
            notifyDirty();
            rerender();
          },
        },
        opts.addLabel || "+ Add"
      )
    );
  }

  rerender();
  return container;
}

// Same list/fields/opts shape as cardListEditor - one row per item, one column per
// field, for a kind where a spreadsheet-style overview reads better than a stack of
// cards (a handful of fields each, many items: standards, documents, ...). Reuses
// duplicateItem()'s identity-uniqueness prompt and the same in-place moveItem()
// mutation cardListEditor uses, so the two layouts can't drift in what they allow.
function tableListEditor(list, fields, opts) {
  const container = el("div", { class: "table-list" });
  let dragFromIdx = null;

  function moveItem(fromIdx, toIdx) {
    if (fromIdx === toIdx || fromIdx < 0 || fromIdx >= list.length || toIdx < 0 || toIdx >= list.length) return;
    const [moved] = list.splice(fromIdx, 1);
    list.splice(toIdx, 0, moved);
    notifyDirty();
    rerender();
  }

  function renderRow(item, idx) {
    const row = el("tr", {
      class: "array-item",
      ondragover: (e) => {
        e.preventDefault();
        row.classList.add("drag-over");
      },
      ondragleave: () => row.classList.remove("drag-over"),
      ondrop: (e) => {
        e.preventDefault();
        row.classList.remove("drag-over");
        if (dragFromIdx !== null) moveItem(dragFromIdx, idx);
        dragFromIdx = null;
      },
    });
    row.appendChild(
      el("td", { class: "row-table-handle" }, [
        el("span", { class: "drag-handle", draggable: "true", title: "Drag to reorder", ondragstart: (e) => { dragFromIdx = idx; e.dataTransfer.effectAllowed = "move"; }, ondragend: () => (dragFromIdx = null) }, "⠿"),
        el("button", { class: "row-move", type: "button", title: "Move up", disabled: idx === 0 ? "" : null, onclick: () => moveItem(idx, idx - 1) }, "▲"),
        el("button", { class: "row-move", type: "button", title: "Move down", disabled: idx === list.length - 1 ? "" : null, onclick: () => moveItem(idx, idx + 1) }, "▼"),
      ])
    );
    for (const spec of fields) {
      row.appendChild(el("td", {}, buildCellFromSpec(spec, item, { rerender })));
    }
    row.appendChild(
      el("td", { class: "row-table-actions" }, [
        ...(opts.rowActions ? opts.rowActions(item) : []),
        el(
          "button",
          {
            class: "row-duplicate",
            type: "button",
            title: "Duplicate",
            onclick: async () => {
              const copy = await duplicateItem(item, list);
              if (copy === null) return; // cancelled
              list.splice(idx + 1, 0, copy);
              notifyDirty();
              rerender();
            },
          },
          "⧉"
        ),
        el("button", { class: "row-remove", type: "button", title: "Remove", onclick: () => { list.splice(idx, 1); notifyDirty(); rerender(); } }, "✕"),
      ])
    );
    return row;
  }

  // opts.extra (a nested Origin editor, a where-clause/Item sub-form, ...) has no
  // column of its own - it goes in a full-width row directly under the item's row, so
  // switching views never hides something the card layout could edit. The refresh
  // callback cardListEditor passes to opts.extra (for updating a collapsed card's own
  // summary text) has no equivalent here - table rows aren't collapsible - so it's a
  // no-op; nothing currently defined uses that callback anyway.
  function renderExtraRow(item) {
    const content = opts.extra(item, () => {});
    if (!content) return null;
    return el("tr", { class: "array-item-extra" }, [el("td", { colspan: String(fields.length + 2) }, [content])]);
  }

  function rerender() {
    clear(container);
    const tbody = el("tbody", {});
    list.forEach((item, idx) => {
      tbody.appendChild(renderRow(item, idx));
      if (opts.extra) {
        const extraRow = renderExtraRow(item);
        if (extraRow) tbody.appendChild(extraRow);
      }
    });
    const table = el("table", { class: "rows" }, [
      el("thead", {}, [el("tr", {}, [el("th", {}, ""), ...fields.map((f) => el("th", {}, f.label)), el("th", {}, "")])]),
      tbody,
    ]);
    container.appendChild(table);
    container.appendChild(
      el(
        "button",
        {
          class: "row-add",
          type: "button",
          onclick: () => {
            list.push(opts.newItem());
            notifyDirty();
            rerender();
          },
        },
        opts.addLabel || "+ Add"
      )
    );
  }

  rerender();
  return container;
}

// spec: {key, label, kind: 'text'|'number'|'checkbox'|'select'|'ref'|'stringlist', options?, hint?, validate?}
// `validate(value, item)` -> null | "error" | {msg, warn:true}; wired through attachValidation.
function buildFieldFromSpec(spec, item, ctx = {}) {
  const value = get(item, spec.key);
  const onChange = (v) => set(item, spec.key, v);
  const v = spec.validate ? (x) => spec.validate(x, item) : undefined;
  switch (spec.kind) {
    case "custom":
      return spec.render(item, ctx); // returns a complete element (its own .field-row)
    case "number":
      return numberField(spec.label, value, onChange, { hint: spec.hint, validate: v });
    case "checkbox":
      return checkboxField(spec.label, value, onChange);
    case "yesonly":
      return yesOnlyField(spec.label, item, spec.key, spec.hint);
    case "oid":
      return fieldRow(spec.label, oidOverrideControl(item), spec.hint || "Blank = derived (the normal case).");
    case "select":
      return selectField(spec.label, value, typeof spec.options === "function" ? spec.options(item) : spec.options, onChange, { ...spec, validate: v });
    case "ref":
      return refField(spec.label, value, onChange, { hint: spec.hint, validate: v, suggestions: spec.suggest ? spec.suggest(item) : undefined, onPicker: spec.picker });
    case "stringlist":
      return attachValidation(stringListField(spec.label, value, onChange, spec.hint), v);
    case "textarea":
      return textareaField(spec.label, value, onChange, { ...spec, validate: v });
    default:
      return textField(spec.label, value, onChange, { ...textOpts(spec, item, ctx), validate: v });
  }
}

// A text field spec can carry `suggest(item) -> string[]` (datalist), `disabled(item)`,
// and `onCommit(item, value)` (mutate the item, then re-render the whole list so
// sibling fields reflect it) - used by the CT-aware codelist term editor.
function textOpts(spec, item, ctx) {
  const opts = { hint: spec.hint, placeholder: spec.placeholder };
  if (spec.suggest) opts.suggestions = spec.suggest(item) || [];
  if (spec.disabled) opts.disabled = spec.disabled(item);
  if (spec.onCommit) {
    opts.onCommit = (v) => {
      set(item, spec.key, v);
      spec.onCommit(item, v);
      notifyDirty();
      if (ctx.rerender) ctx.rerender();
    };
  }
  return opts;
}

// Same field specs as buildFieldFromSpec, bare (no label/hint) - one <td> cell in
// tableListEditor's row-per-item layout, where the column header already is the label.
function buildCellFromSpec(spec, item, ctx = {}) {
  const value = get(item, spec.key);
  const onChange = (v) => set(item, spec.key, v);
  // In a table cell the column header is the only label, so an empty control shows the
  // field name as placeholder text.
  const ph = spec.label;
  let control;
  switch (spec.kind) {
    case "custom":
      return spec.render(item, { ...ctx, cell: true });
    case "number":
      control = numberControl(value, onChange, { placeholder: ph }); break;
    case "checkbox":
      return checkboxControl(value, onChange);
    case "yesonly":
      return yesOnlyControl(item, spec.key);
    case "oid":
      return oidOverrideControl(item);
    case "select":
      control = selectControl(value, typeof spec.options === "function" ? spec.options(item) : spec.options, onChange, { ...spec, placeholder: ph }); break;
    case "ref":
      control = refControl(value, onChange, { placeholder: ph, suggestions: spec.suggest ? spec.suggest(item) : undefined, onPicker: spec.picker }); break;
    case "stringlist":
      control = stringListControl(value, onChange, { placeholder: ph }); break;
    case "textarea":
      control = textareaControl(value, onChange, { ...spec, placeholder: ph }); break;
    default: {
      const opts = textOpts(spec, item, ctx);
      if (!opts.placeholder) opts.placeholder = ph;
      control = textControl(value, onChange, opts);
    }
  }
  if (!spec.validate) return control;
  return attachValidation(el("div", { class: "cell-wrap" }, [control]), (v) => spec.validate(v, item));
}

// ---------------------------------------------------------------------------
// Shared field specs
// ---------------------------------------------------------------------------

const VARIABLE_TYPES = [
  "text", "integer", "float", "date", "time", "datetime", "partialDate", "partialTime",
  "partialDatetime", "durationDatetime", "intervalDatetime", "incompleteDatetime",
  "incompleteDatePartialTime", "incompleteTimePartialDate", "boolean",
];

const ORIGIN_TYPES = ["Assigned", "Collected", "Derived", "Not Available", "Predecessor", "Protocol"];
const ORIGIN_SOURCES = ["Investigator", "Sponsor", "Subject", "Vendor"];

// `hints` (optional): { VARNAME: { codelist: [...], role: [...], sources: [...] } } from
// the attached standards that describe this dataset - drives the datalist on Codelist and
// Role and the "ⓘ Standard" info field.
function variableFieldSpecs(hints) {
  const entryFor = (item) => (hints && item.name ? hints[item.name.trim().toUpperCase()] : null);
  const listFor = (item, field) => {
    const h = entryFor(item);
    return h ? h[field] || [] : [];
  };
  const specs = [
    { key: "name", label: "Name", kind: "text", validate: (v) => requiredField("Name")(v) || variableNameWarnings(v) },
    {
      key: "label", label: "Label", kind: "text",
      validate: (v) => requiredField("Label")(v) || maxLenField("Label", 40)(v),
      hint: "Variable labels are capped at 40 characters in xpt v5.",
    },
    { key: "type", label: "Type", kind: "select", options: VARIABLE_TYPES, validate: requiredField("Type") },
    { key: "length", label: "Length", kind: "number" },
    { key: "significant_digits", label: "Significant Digits", kind: "number" },
    { key: "display_format", label: "Display Format", kind: "text" },
    { key: "mandatory", label: "Mandatory", kind: "checkbox" },
    { key: "role", label: "Role", kind: "text", suggest: hints ? (item) => listFor(item, "role") : undefined },
    { key: "sas_field_name", label: "SAS Field Name", kind: "text", hint: "Defaults to Name if left blank.", validate: (v) => variableNameWarnings(v) },
    {
      key: "codelist", label: "Codelist", kind: "ref",
      hint: "Reference by name, or oid:LITERAL. Double-click to search existing codelists or create a new one.",
      suggest: hints ? (item) => listFor(item, "codelist") : undefined,
      picker: (text, setValue) => openCodelistPicker(text, setValue),
    },
    {
      key: "method", label: "Method", kind: "ref",
      hint: "Reference by path under methods/ (e.g. adsl/trtsdt), or oid:LITERAL. Double-click to search existing methods or create a new one.",
      picker: (text, setValue) => openMethodPicker(text, setValue),
    },
    {
      key: "comment", label: "Comment", kind: "ref",
      hint: "Reference by path under comments/ (e.g. adsl__usubjid), or oid:LITERAL. Double-click to search existing comments or create a new one.",
      picker: (text, setValue) => openCommentPicker(text, setValue),
    },
    {
      key: "valuelist", label: "Value List", kind: "ref",
      hint: "VARIABLE (a value list for this dataset) or DATASET.VARIABLE, from valuelists/.",
      suggest: () => valuelistRefList(state.selection && state.selection.kind === "datasets" ? state.working.name : null),
    },
    { key: "same_as", label: "Same As (alias target)", kind: "ref", hint: "DATASET.VARIABLE this variable shares its definition with.", suggest: () => itemRefList(), validate: itemRefCheck },
    { key: "origin", label: "Origin", kind: "custom", render: (item, ctx) => originField(item, ctx) },
    { key: "is_non_standard", label: "Non-standard", kind: "yesonly", hint: "def:IsNonStandard - a sponsor-defined variable that isn't part of the standard." },
    { key: "has_no_data", label: "No data", kind: "yesonly", hint: "def:HasNoData - the variable is submitted, but has no values." },
    { key: "oid", label: "OID override", kind: "oid" },
  ];
  if (hints) {
    specs.push({ key: "__standard", label: "Standard", kind: "custom", render: (item, ctx) => standardInfoField(entryFor(item), ctx) });
  }
  return specs;
}

// The "ⓘ Standard" cell/field on a variable: a chip when an attached standard describes
// it (click → overlay with every field the standard carries), nothing when it doesn't.
function standardInfoField(entry, ctx = {}) {
  const box = el("div", ctx.cell ? {} : { class: "field-row" });
  if (!ctx.cell) box.appendChild(el("label", {}, "Standard"));
  const sources = (entry && entry.sources) || [];
  if (!sources.length) {
    if (!ctx.cell) box.appendChild(el("span", { class: "field-hint" }, "not in an attached standard"));
    return box;
  }
  const s0 = sources[0];
  box.appendChild(
    el("button", {
      class: "origin-chip", type: "button", title: "Show standard definition",
      onclick: () => openStandardVariableOverlay(sources),
    }, `ⓘ ${s0.standard}/${s0.unit}${s0.template ? " (≈" + s0.name + ")" : ""}${sources.length > 1 ? "  +" + (sources.length - 1) : ""}`)
  );
  return box;
}

function openStandardVariableOverlay(sources) {
  const s0 = sources[0];
  openModal(`${s0.name} - standard definition`, () => {
    const body = el("div", {});
    for (const s of sources) {
      const rows = [
        ["Standard", `${s.standard} / ${s.unit}`],
        ["Variable", s.name + (s.template ? "  (templated - matched by digit pattern)" : "")],
        ["Label", s.label || "-"],
        ["Type", s.type || "-"],
        ["Core", s.mandatory ? "Required / Expected" : "Permissible"],
        ["Role", s.role || "- (not in this standard)"],
        ["Codelist", s.codelist || "-"],
      ];
      const tbl = el("table", { class: "rows", style: "margin-bottom:10px;" },
        rows.map(([k, v]) => el("tr", {}, [
          el("td", { style: "font-weight:600;color:var(--text-dim);white-space:nowrap;" }, k),
          el("td", {}, v),
        ]))
      );
      body.appendChild(tbl);
      if (s.description) body.appendChild(el("div", { class: "field-hint", style: "white-space:pre-wrap;margin-bottom:14px;" }, s.description.replace(/\\n/g, "\n")));
    }
    return body;
  });
}

// A variable's def:Origin list, whichever shape `origin:` has (one mapping, or a list
// when there's more than one - core models/dataset.py), and the inverse: write back the
// shape the model expects (deleted / a mapping / a list).
function originList(item) {
  if (!item.origin) return [];
  return Array.isArray(item.origin) ? item.origin : [item.origin];
}
function setOrigins(item, list) {
  if (!list.length) delete item.origin;
  else item.origin = list.length === 1 ? list[0] : list;
}

// One origin's fields. The model keeps a Predecessor's DATASET.VARIABLE in `source:` and
// every other type's text in `description:` (exactly one, by type), so one text field
// shows, labelled for the type, and changing the type moves the text across.
function originFields(o) {
  const box = el("div", {});
  const textBox = el("div", {});
  const renderText = () => {
    clear(textBox);
    if (o.type === "Predecessor") {
      textBox.appendChild(textField("Predecessor", o.source, (v) => (o.source = v), { hint: "The dataset.variable it's copied from, e.g. DM.STUDYID." }));
    } else {
      textBox.appendChild(textField("Description", o.description, (v) => (o.description = v), { hint: "Optional clarification, e.g. “EDC System” or “From central lab”." }));
    }
  };
  box.appendChild(selectField("Origin Type", o.type, ORIGIN_TYPES, (v) => {
    const text = o.type === "Predecessor" ? o.source : o.description;
    delete o.source; delete o.description;
    o.type = v;
    if (text) o[v === "Predecessor" ? "source" : "description"] = text;
    renderText();
  }, { required: true }));
  renderText();
  box.appendChild(textBox);
  const pageRule = () =>
    o.type === "Collected" && ["Investigator", "Subject"].includes(o.data_source) && !o.document
      ? { warn: true, msg: "A Collected origin from the Investigator or Subject should cite its CRF page" }
      : null;
  box.appendChild(selectField("Source", o.data_source, ORIGIN_SOURCES, (v) => (o.data_source = v), { hint: "Who provided the value (def:Origin/@Source)." }));
  const doc = refField("Document", o.document, (v) => (o.document = v), { hint: "e.g. the annotated CRF, from documents.yaml.", suggestions: documentNames(), validate: pageRule });
  revalidateOnEdit(box, doc);
  box.appendChild(el("div", { class: "two-col" }, [doc, pagesField(o, "pages")]));
  box.appendChild(textField("Page-link title", o.pages_title, (v) => (o.pages_title = v), { hint: "Optional label for the page link (def:PDFPageRef/@Title)." }));
  return box;
}

// A one-line summary of what an origin says, for the chip.
function originSummary(o) {
  if (!o) return "";
  const bits = [o.type || "?"];
  if (o.source) bits.push(o.source);
  else if (o.description) bits.push(o.description);
  if (o.data_source) bits.push(o.data_source);
  const doc = refToText(o.document);
  if (doc) bits.push("↪ " + doc);
  return bits.join(" · ");
}

// Origin as a compact chip (a read-only view of what's set, or a dashed "+ Add origin").
// Clicking it opens the full form in an overlay - used in the variables list, where
// inlining four fields per row would drown the actual variable metadata. `ctx.cell` is
// set when this renders as a table cell (no label - the column header already is one).
function originField(item, ctx = {}) {
  const box = el("div", ctx.cell ? {} : { class: "field-row" });
  function render() {
    clear(box);
    if (!ctx.cell) box.appendChild(el("label", {}, "Origin"));
    const list = originList(item);
    if (!list.length) {
      box.appendChild(el("button", {
        class: "origin-chip empty", type: "button",
        onclick: () => { item.origin = { type: "Derived" }; notifyDirty(); openOriginOverlay(item, render); },
      }, "+ Add origin"));
      return;
    }
    box.appendChild(el("button", {
      class: "origin-chip", type: "button", title: "Edit origin",
      onclick: () => openOriginOverlay(item, render),
    }, list.map(originSummary).join("  +  ")));
  }
  render();
  return box;
}

// Every origin of one variable. Define-XML allows several (def:Origin is unbounded) -
// e.g. collected for some records and derived for others - though one is the norm.
function openOriginOverlay(item, refresh) {
  const list = [...originList(item)];
  const commit = () => { setOrigins(item, list); notifyDirty(); };
  openModal(
    `Origin - ${item.name || "variable"}`,
    (close) => {
      const body = el("div", {});
      const render = () => {
        clear(body);
        list.forEach((o, i) => {
          const parts = [originFields(o), el("button", { class: "row-remove", type: "button", onclick: () => { list.splice(i, 1); commit(); render(); } }, list.length > 1 ? "✕ remove this origin" : "✕ remove origin")];
          body.appendChild(list.length > 1 ? el("fieldset", {}, [el("legend", {}, `Origin ${i + 1}`), ...parts]) : el("div", {}, parts));
        });
        body.appendChild(el("div", { style: "display:flex;gap:8px;margin-top:14px;" }, [
          el("button", { class: "primary", type: "button", onclick: close }, "Done"),
          el("button", { class: "secondary", type: "button", title: "Rare: use when different records have different origins", onclick: () => { list.push({ type: "Derived" }); commit(); render(); } }, list.length ? "+ Add another origin" : "+ Add origin"),
        ]));
      };
      render();
      body.addEventListener("input", commit);
      body.addEventListener("change", commit);
      return body;
    },
    refresh
  );
}

const STANDARD_FIELDS = [
  {
    key: "name", label: "Name", kind: "select", options: (item) => enumOptions(ENUMS.standard_names, item.name),
    hint: "Controlled terminology is always CDISC/NCI (Publishing Set says which).",
    validate: (v, item) => requiredField("Name")(v) || enumCheck("standard name", () => ENUMS.standard_names)(v) ||
      (item && item.type === "CT" && v && v !== "CDISC/NCI" ? { warn: true, msg: "A CT standard is normally named CDISC/NCI" } : null),
  },
  { key: "type", label: "Type", kind: "select", options: ["IG", "CT"], required: true },
  { key: "version", label: "Version", kind: "text", validate: requiredField("Version") },
  {
    key: "publishing_set", label: "Publishing Set", kind: "select", options: (item) => enumOptions(ENUMS.standard_publishing_sets, item.publishing_set),
    hint: "Which CT package (SDTM, ADaM, DEFINE-XML, ...) - for a CT standard.",
    validate: (v, item) => enumCheck("publishing set", () => ENUMS.standard_publishing_sets)(v) ||
      (item && item.type === "CT" && !v ? { warn: true, msg: "A CT standard normally names its publishing set" } : null),
  },
  { key: "status", label: "Status", kind: "select", options: ["Final", "Draft"] },
  { key: "comment", label: "Comment", kind: "ref", picker: (text, setValue) => openCommentPicker(text, setValue) },
  { key: "oid", label: "OID override", kind: "oid" },
  { key: "standards_file", label: "Local CSV", kind: "text", hint: "Path in the Standards folder, e.g. data_tabulation/SDTMIG_v3.4.csv. Drives 'new dataset / codelists from standard'." },
];

// Table vs card view, per list-of-objects editor. Table is the default; a key is only
// present here once the user has toggled that list, and holds `false` when they picked
// card. Persisted the same way as the autosave preference - server.py's /api/state,
// ~/.config/defineyaml/editor-state.json (webui/state.py) - restored in boot() and
// re-saved on every toggle, so it survives a reload the same way autosave and the
// last-opened object already do. Keyed by a short string naming which list this is
// ("codelists.terms", "datasets.variables", ...), not by object kind alone, since one
// kind can have more than one list-of-objects field.
const listViewState = {};

// Whether the datasets editor's general-metadata block is collapsed to its summary row.
// In-memory only (an ordinary view preference, like sidebar collapse) - not persisted,
// not part of any save payload.
let datasetMetaCollapsed = false;

// A toggle between tableListEditor and cardListEditor over the same list/fields/opts -
// every list-of-objects editor gets one. Table view is the default (a compact grid reads
// better for the common case - many rows, a few short fields - and table view is never a
// narrower editor than card view, opts.extra dropping to a full-width row underneath);
// the user can switch any single list to cards, file-by-file, and that choice persists.
function toggleableListEditor(viewKey, list, fields, opts) {
  const wrap = el("div", {});
  const body = el("div", {});
  const toggle = el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;margin-bottom:8px;" });
  function render() {
    const isTable = listViewState[viewKey] !== false; // absent -> table (the default)
    toggle.textContent = isTable ? "Card view" : "Table view";
    clear(body);
    body.appendChild(isTable ? tableListEditor(list, fields, opts) : cardListEditor(list, fields, opts));
  }
  toggle.onclick = () => {
    listViewState[viewKey] = listViewState[viewKey] === false; // flip, defaulting from table
    render();
    // Persisted like the autosave preference (server.py's /api/state ->
    // ~/.config/defineyaml/editor-state.json, webui/state.py) - an ordinary per-machine
    // UI preference, not submission content, so it doesn't belong in the tree itself.
    API.putEditorState({ list_views: listViewState }).catch(() => {});
  };
  wrap.appendChild(toggle);
  wrap.appendChild(body);
  render();
  return wrap;
}

// ---------------------------------------------------------------------------
// Per-kind editors. Each returns a DOM node appended into the form body.
// `working` is the full loaded object for the item (mutated in place).
// ---------------------------------------------------------------------------

// "+ Add standard from local folder" - only shown when this tree's standards_folder:
// (standards.yaml, CLAUDE.md §9.2) resolves and has files. Picking one appends a
// StandardDef pre-filled from the file's name/version (type inferred: terminology/* ->
// CT, else IG); the user tweaks the rest inline.
async function renderAddStandardFromFolder(slot, working) {
  let files;
  try {
    const cfg = await apiGet("/api/standards/config");
    if (!cfg.folder || !cfg.exists) return;
    files = await apiGet("/api/standards/files");
  } catch {
    return;
  }
  const allFiles = files.categories.flatMap((c) => c.files);
  if (!allFiles.length) return;

  const select = el("select", { style: "max-width:340px;" });
  for (const cat of files.categories) {
    const group = el("optgroup", { label: cat.category || "(root)" });
    for (const f of cat.files) {
      group.appendChild(el("option", { value: f.path }, `${f.standard || f.name}${f.version ? " " + f.version : ""}`));
    }
    select.appendChild(group);
  }
  const addBtn = el(
    "button",
    {
      class: "secondary",
      type: "button",
      style: "margin-left:6px;font-size:11px;padding:3px 8px;",
      onclick: () => {
        const f = allFiles.find((x) => x.path === select.value);
        if (!f) return;
        const isCt = (f.category || "").startsWith("terminology");
        working.standards.push({
          name: (f.standard || f.name.replace(/\.csv$/i, "")).trim(),
          type: isCt ? "CT" : "IG",
          version: (f.version || "").replace(/^v/i, ""),
          status: "Final",
          standards_file: f.path,
        });
        notifyDirty();
        renderEditor();
      },
    },
    "Add"
  );
  const panel = el("div", { hidden: true, style: "margin-top:6px;" }, [select, addBtn]);
  const link = el("button", { class: "row-add", type: "button", onclick: () => (panel.hidden = !panel.hidden) }, "+ Add standard from local folder");
  slot.appendChild(link);
  slot.appendChild(panel);
}

// C66788 "CodeList Dictionary Name" values for the ExternalCodeList Dictionary field -
// fetched once per session (the local CT CSVs don't change mid-edit). Empty array when
// no CT is attached; the field stays free-text either way.
let externalDictNamesCache = null;
async function ensureExternalDictNames() {
  if (externalDictNamesCache) return externalDictNamesCache;
  try {
    externalDictNamesCache = (await apiGet("/api/standards/external-dictionaries")).names || [];
  } catch {
    externalDictNamesCache = [];
  }
  return externalDictNamesCache;
}

// The codelist term editor, CT-aware. When an attached CT standards_file (CLAUDE.md
// §9.2) has this codelist (matched by its C-code, then its submission value), its terms
// drive: datalist suggestions on Code/Decode, auto-fill of the rest of a row when a
// standard code is entered, and - for a code that isn't in the standard - a blanked,
// disabled NCI Code plus an auto-ticked per-term Extended (def:ExtendedValue). Existing
// rows are aligned to the standard once on open (marking the object dirty). With no CT
// file attached it's the plain Code / Decode / NCI Code / Extended editor.
//
// opts.withDecode (default true): false for an EnumeratedItem codelist (coded values with
// no Decode) - the Decode column and its CT auto-fill are dropped.
async function renderCodelistTerms(host, working, opts = {}) {
  const withDecode = opts.withDecode !== false;
  if (!working.terms) working.terms = [];
  clear(host);
  host.appendChild(el("div", { class: "field-hint" }, "Checking attached CT…"));

  let ref = { found: false, terms: [] };
  try {
    const params = new URLSearchParams();
    if (working.name) params.set("name", working.name);
    if (working.nci_code) params.set("nci_code", working.nci_code);
    ref = await apiGet(`/api/standards/scaffold/ct-codelist?${params.toString()}`);
  } catch {
    /* no CT folder configured, or lookup failed - fall through to the plain editor */
  }
  clear(host);

  const refTerms = ref.found ? ref.terms : [];
  // CT term codes (CodedValue) are case-sensitive - "PA" and "Pa" are different values -
  // so match them exactly (whitespace-trimmed only). Decodes are human labels, matched
  // loosely on purpose.
  const ckey = (c) => (c || "").trim();
  const byCode = new Map(refTerms.map((t) => [ckey(t.code), t]));
  const byDecode = new Map(refTerms.filter((t) => t.decode).map((t) => [t.decode.trim().toLowerCase(), t]));
  const hasCt = !!ref.found;
  const inCt = (code) => !!ckey(code) && byCode.has(ckey(code));

  if (hasCt) {
    let changed = 0;
    for (const t of working.terms) {
      const m = t.code ? byCode.get(ckey(t.code)) : null;
      if (m) {
        if (!t.nci_code && m.nci_code) { t.nci_code = m.nci_code; changed++; }
        if (t.extended) { delete t.extended; changed++; }
      } else if (t.code && t.code.trim()) {
        if (t.nci_code) { delete t.nci_code; changed++; }
        if (!t.extended) { t.extended = true; changed++; }
      }
    }
    if (changed) {
      notifyDirty();
      showStatus(true, `Aligned ${changed} field(s) to ${ref.standard} CT - review, then save.`);
    }
    host.appendChild(
      el("div", { class: "field-hint", style: "margin-bottom:6px;" },
        `Standard CT: ${ref.standard} · ${ref.value} (${refTerms.length} terms${ref.extensible ? ", extensible" : ""}). A Code not in it is auto-flagged Extended with NCI Code cleared.`)
    );
  }

  // A term's `code` is its CodedValue - two CodeListItems with the same one is invalid
  // Define-XML that P21 flags. Case-sensitive ("PA" != "Pa"), whitespace-trimmed. The last
  // accepted code per term lets a duplicate entry revert rather than just blank.
  const goodCode = new WeakMap();
  for (const t of working.terms) goodCode.set(t, ckey(t.code));
  const codeClashes = (item, v) =>
    !!ckey(v) && working.terms.some((t) => t !== item && ckey(t.code) === ckey(v));

  const applyStandardFill = (item, v) => {
    if (!hasCt) return;
    const m = v ? byCode.get(ckey(v)) : null;
    if (m) {
      if (withDecode && m.decode != null && m.decode !== "") item.decode = m.decode;
      if (m.nci_code) item.nci_code = m.nci_code;
      else delete item.nci_code;
      delete item.extended;
    } else if (v && v.trim()) {
      delete item.nci_code;
      item.extended = true;
    }
  };
  const commitCode = (item, v) => {
    if (codeClashes(item, v)) {
      uiAlert(`A term with code "${(v || "").trim()}" is already in this codelist. Codes must be unique.`, "Duplicate code");
      item.code = goodCode.get(item) || null;
      return;
    }
    goodCode.set(item, ckey(v));
    applyStandardFill(item, v);
  };
  const applyDecode = (item, v) => {
    if (!hasCt || !v || !v.trim()) return;
    const m = byDecode.get(v.trim().toLowerCase());
    if (!m) return;
    if (codeClashes(item, m.code)) {
      uiAlert(`Decode "${v.trim()}" maps to code "${m.code}", already in this codelist - not applied.`, "Duplicate code");
      return;
    }
    item.code = m.code;
    goodCode.set(item, ckey(m.code));
    if (m.nci_code) item.nci_code = m.nci_code;
    delete item.extended;
  };

  // @Rank - "numeric significance relative to the other items"; NOT display order (that's
  // OrderNumber, always the row position). Optional, but all-or-none across the codelist
  // and distinct when set (EnumeratedCodeList._check_ranks enforces it at save; this is the
  // live visual nudge). Recomputed from the whole list, not just this row's value.
  const rankValidate = () => {
    const rs = working.terms.map((t) => t.rank);
    const setv = rs.filter((r) => r !== null && r !== undefined && r !== "");
    if (setv.length && setv.length !== rs.length) return { warn: true, msg: "Rank: set it on every term, or none." };
    if (new Set(setv.map(Number)).size !== setv.length) return { warn: true, msg: "Rank values must be distinct." };
    return null;
  };

  const specs = [
    { key: "code", label: "Code", kind: "text", suggest: () => refTerms.map((t) => t.code), onCommit: commitCode },
  ];
  if (withDecode) {
    specs.push({
      key: "decode", label: "Decode", kind: "text",
      suggest: () => refTerms.filter((t) => t.decode).map((t) => t.decode), onCommit: hasCt ? applyDecode : undefined,
    });
  }
  specs.push(
    { key: "rank", label: "Rank", kind: "number", hint: "Optional ranking key - not display order. All terms or none; distinct.", validate: rankValidate },
    { key: "nci_code", label: "NCI Code", kind: "text", disabled: hasCt ? (item) => !!item.code && !inCt(item.code) : undefined },
    { key: "extended", label: "Extended (this term is beyond the standard)", kind: "checkbox" },
    { key: "description", label: "Description", kind: "text", hint: "Optional longer explanation of the term (beyond its Decode)." },
    { key: "aliases", label: "Aliases", kind: "custom", render: (item, ctx) => aliasesField(item, ctx, { noNci: true, hint: "Sponsor aliases for this term. Its NCI C-code goes in NCI Code, not here." }) }
  );

  host.appendChild(
    toggleableListEditor("codelists.terms", working.terms, specs, {
      newItem: () => (withDecode ? { code: "", decode: "" } : { code: "" }),
      addLabel: "+ Add term",
      summary: (item) => `${item.code || "(new)"}${withDecode && item.decode ? " - " + item.decode : ""}${item.rank != null && item.rank !== "" ? "  ·  rank " + item.rank : ""}${item.extended ? "  ·  extended" : ""}`,
    })
  );
}

// The datasets editor's variables list. Renders immediately, then - if the dataset
// corresponds to a unit in one of the attached IG standards (CLAUDE.md §9.2) - re-renders
// with datalist hints on the Codelist and Role fields drawn from that standard.
async function renderDatasetVariables(host, working) {
  if (!working.variables) working.variables = [];
  clear(host);
  const listBox = el("div", {});
  const note = el("div", { class: "field-hint", style: "margin:2px 0 6px;" }, "");
  host.appendChild(note);
  host.appendChild(listBox);

  const savedNames = new Set(state.isNew ? [] : variablesOf(working.name));
  const build = (hints) => {
    clear(listBox);
    listBox.appendChild(
      toggleableListEditor("datasets.variables", working.variables, variableFieldSpecs(hints), {
        newItem: () => ({ name: "", label: "", type: "text", mandatory: false }),
        addLabel: "+ Add variable",
        // Only a saved variable can be renamed everywhere (references are on disk).
        rowActions: (item) => (savedNames.has(item.name)
          ? [el("button", { class: "row-duplicate", type: "button", title: "Rename this variable and every reference to it", onclick: () => renameVariableEverywhere(item) }, "✎")]
          : []),
      })
    );
  };
  build(null);

  const sel = state.selection;
  if (!sel || state.isNew || sel.kind !== "datasets") return;
  try {
    const res = await apiGet(`/api/standards/scaffold/variable-hints?dataset=${encodeKey(sel.key)}`);
    const vars = (res && res.variables) || {};
    if (res && res.matched && res.matched.length && Object.keys(vars).length) {
      const hv = Object.values(vars);
      const has = (f) => hv.some((h) => (h[f] || []).length);
      const fields = [has("codelist") && "Codelist", has("role") && "Role"].filter(Boolean);
      const where = res.matched.map((m) => `${m.standard} / ${m.unit}`).join(", ");
      note.textContent =
        `Matches ${where}. ` +
        (fields.length
          ? `${fields.join(" and ")} suggest standard values; `
          : `no codelist/role values in this standard to suggest (ADaM IGs have no Role column); `) +
        `each described variable gets an ⓘ Standard link.`;
      build(vars);
    }
  } catch {
    /* no standards folder / no match - the plain list stays */
  }
}

// "+ Add variable(s) from standards" - a filterable overlay over every variable of every
// attached IG standard. `existingNames` is a Set; `onAdd(cleanVariableDicts[])` appends
// the picked variables to the working dataset (client-side, like "+ Add variable").
function openAddVariablesFromStandardsModal(existingNames, onAdd) {
  let close = () => {};
  const selected = new Map(); // "std\u0000unit\u0000name" -> clean variable dict
  const filters = { standard: "", unit: "", q: "" };
  let catalog = { standards: [] };

  const stdSelect = el("select", {}, [el("option", { value: "" }, "All standards")]);
  const unitSelect = el("select", {}, [el("option", { value: "" }, "All datasets / structures")]);
  const searchInput = el("input", { type: "text", placeholder: "Search name, label or description…" });
  const listBox = el("div", { style: "margin:10px 0;max-height:340px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;padding:8px 10px;" });
  const countLine = el("div", { class: "field-hint" }, "");
  const addBtn = el("button", { class: "primary", type: "button", disabled: "" }, "Add variables");

  const cleanVar = (v) => {
    const out = { name: v.name, label: v.label || "", type: v.type || "text", mandatory: !!v.mandatory };
    // the standard's SAS field name is the variable name - but not for a templated name
    // (SITEGRy, TRTxxP), which the user will rename; blank then just tracks the new name.
    if (v.name === v.name.toUpperCase()) out.sas_field_name = v.name;
    if (v.role) out.role = v.role;
    if (v.codelist) out.codelist = v.codelist;
    return out;
  };
  const rowKey = (v) => `${v.standard}\u0000${v.unit}\u0000${v.name}`;

  function refreshAddBtn() {
    addBtn.disabled = selected.size === 0;
    addBtn.textContent = selected.size ? `Add ${selected.size} variable${selected.size === 1 ? "" : "s"}` : "Add variables";
  }

  function fillUnitSelect() {
    const chosen = catalog.standards.filter((s) => !filters.standard || s.name === filters.standard);
    const units = new Map();
    for (const s of chosen) for (const u of s.units || []) units.set(u.unit, (units.get(u.unit) || 0) + u.variable_count);
    unitSelect.innerHTML = "";
    unitSelect.appendChild(el("option", { value: "" }, "All datasets / structures"));
    for (const u of [...units.keys()].sort()) unitSelect.appendChild(el("option", { value: u }, `${u} (${units.get(u)})`));
    if ([...units.keys()].includes(filters.unit)) unitSelect.value = filters.unit;
    else filters.unit = "";
  }

  let searchSeq = 0;
  async function runSearch() {
    const seq = ++searchSeq;
    clear(listBox);
    listBox.appendChild(loadingBlock("Searching…"));
    const params = new URLSearchParams();
    if (filters.standard) params.set("standard", filters.standard);
    if (filters.unit) params.set("unit", filters.unit);
    if (filters.q.trim()) params.set("q", filters.q.trim());
    let res;
    try {
      res = await apiGet(`/api/standards/scaffold/ig-variables?${params.toString()}`);
    } catch (err) {
      if (seq !== searchSeq) return;
      clear(listBox);
      listBox.appendChild(el("div", { class: "field-hint" }, describeError(err)));
      return;
    }
    if (seq !== searchSeq) return;
    renderResults(res);
  }

  function renderResults(res) {
    clear(listBox);
    const vars = res.variables || [];
    countLine.textContent = `${vars.length}${res.truncated ? "+ (narrow the filters)" : ""} variable(s) match` + (selected.size ? ` · ${selected.size} selected` : "");
    if (!vars.length) {
      listBox.appendChild(el("div", { class: "field-hint" }, "Nothing matches these filters."));
      return;
    }
    listBox.appendChild(
      el("div", { style: "margin-bottom:6px;" }, [
        el("button", {
          class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;margin-right:6px;",
          onclick: () => { for (const v of vars) if (!existingNames.has(v.name)) selected.set(rowKey(v), cleanVar(v)); renderResults(res); refreshAddBtn(); },
        }, "Select all shown"),
        el("button", {
          class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;",
          onclick: () => { for (const v of vars) selected.delete(rowKey(v)); renderResults(res); refreshAddBtn(); },
        }, "Deselect shown"),
      ])
    );
    for (const v of vars) {
      const exists = existingNames.has(v.name);
      const cb = el("input", {
        type: "checkbox", disabled: exists ? "" : null,
        onchange: (e) => { if (e.target.checked) selected.set(rowKey(v), cleanVar(v)); else selected.delete(rowKey(v)); countLine.textContent = `${vars.length}${res.truncated ? "+" : ""} variable(s) match · ${selected.size} selected`; refreshAddBtn(); },
      });
      cb.checked = selected.has(rowKey(v));
      listBox.appendChild(
        el("label", { style: `display:flex;gap:8px;padding:3px 0;font-size:13px;align-items:baseline;${exists ? "color:var(--text-dim);" : ""}` }, [
          cb,
          el("div", {}, [
            el("span", { style: "font-family:var(--mono);font-weight:600;" }, v.name),
            el("span", { style: "color:var(--text-dim);" }, `  ${v.standard}/${v.unit}${v.mandatory ? " · required" : ""}${v.codelist ? " · CL " + v.codelist : ""}${v.role ? " · " + v.role : ""}`),
            v.label ? el("div", { style: "color:var(--text-dim);font-size:12px;" }, v.label) : null,
            v.description ? el("div", { style: "color:var(--text-dim);font-size:11px;margin-top:1px;" }, v.description.length > 200 ? v.description.slice(0, 200) + "…" : v.description) : null,
            exists ? el("span", { class: "orphan-badge", style: "background:var(--bg-alt);color:var(--text-dim);" }, "already in this dataset") : null,
          ]),
        ])
      );
    }
  }

  stdSelect.onchange = () => { filters.standard = stdSelect.value; fillUnitSelect(); runSearch(); };
  unitSelect.onchange = () => { filters.unit = unitSelect.value; runSearch(); };
  let debounce = null;
  searchInput.oninput = () => { filters.q = searchInput.value; clearTimeout(debounce); debounce = setTimeout(runSearch, 250); };

  addBtn.onclick = () => {
    const added = [...selected.values()].filter((v) => !existingNames.has(v.name));
    close();
    if (added.length) {
      onAdd(added);
      showStatus(true, `Added ${added.length} variable${added.length === 1 ? "" : "s"} from standards - review types/codelists, then save.`);
    }
  };

  const body = el("div", {});
  body.appendChild(el("div", { class: "two-col" }, [fieldRow("Standard", stdSelect), fieldRow("Dataset / structure", unitSelect)]));
  body.appendChild(fieldRow("Search", searchInput));
  body.appendChild(countLine);
  body.appendChild(listBox);
  body.appendChild(el("div", { style: "display:flex;justify-content:flex-end;gap:8px;margin-top:14px;" }, [
    el("button", { class: "secondary", type: "button", onclick: () => close() }, "Cancel"),
    addBtn,
  ]));

  clear(listBox);
  listBox.appendChild(loadingBlock("Loading standards…"));
  apiGet("/api/standards/scaffold/ig-catalog")
    .then((cat) => {
      catalog = cat || { standards: [] };
      if (!catalog.standards.length) {
        clear(listBox);
        listBox.appendChild(el("div", { class: "field-hint" }, "No standard has an IG CSV attached. Add one in Standards → Local CSV."));
        return;
      }
      for (const s of catalog.standards) stdSelect.appendChild(el("option", { value: s.name }, s.name));
      fillUnitSelect();
      runSearch();
    })
    .catch((err) => { clear(listBox); listBox.appendChild(el("div", { class: "field-hint" }, describeError(err))); });

  close = openModal("Add variables from standards", (c) => { close = c; return body; });
}

const EDITORS = {
  study(working) {
    const wrap = el("div", {});
    const creationField = textField(
      "Creation Date/Time",
      working.odm.creation_datetime,
      (v) => (working.odm.creation_datetime = v),
      { hint: "If empty - the define tree's latest modification is written as CreationDateTime when define.xml / define.html is generated (git history when the tree is version-controlled, otherwise the newest YAML file's timestamp)." },
    );
    // Ghost/placeholder = the value an empty field would build with right now.
    apiGet("/api/tree/last-modified")
      .then((r) => {
        if (!r || !r.datetime) return;
        const input = creationField.querySelector("input");
        if (input) input.placeholder = r.datetime;
      })
      .catch(() => {});
    wrap.appendChild(el("fieldset", {}, [
      el("legend", {}, "ODM Header"),
      textField("File OID", working.odm.file_oid, (v) => (working.odm.file_oid = v)),
      creationField,
      textField("As-Of Date/Time", working.odm.as_of_datetime, (v) => (working.odm.as_of_datetime = v)),
      textField("Originator", working.odm.originator, (v) => (working.odm.originator = v)),
      textField("Source System", working.odm.source_system, (v) => (working.odm.source_system = v)),
      textField("Source System Version", working.odm.source_system_version, (v) => (working.odm.source_system_version = v)),
      textField("Stylesheet href", working.odm.stylesheet, (v) => (working.odm.stylesheet = v), { hint: "Path to define2-1.xsl, e.g. ../stylesheets/define2-1.xsl. Leave blank to omit." }),
      selectField("Context", working.odm.context || "Submission", ["Submission", "Other"], (v) => {
        if (v === "Submission") delete working.odm.context; else working.odm.context = v;
      }, { required: true, hint: "def:Context - Submission for a regulatory submission, Other for any other use." }),
    ]));
    wrap.appendChild(el("fieldset", {}, [
      el("legend", {}, "Study"),
      textField("OID", working.study.oid, (v) => (working.study.oid = v)),
      textField("Name", working.study.name, (v) => (working.study.name = v)),
      textField("Description", working.study.description, (v) => (working.study.description = v)),
      textField("Protocol Name", working.study.protocol_name, (v) => (working.study.protocol_name = v)),
    ]));
    wrap.appendChild(el("fieldset", {}, [
      el("legend", {}, "Metadata Version"),
      textField("OID", working.metadata_version.oid, (v) => (working.metadata_version.oid = v)),
      textField("Name", working.metadata_version.name, (v) => (working.metadata_version.name = v)),
      textField("Description", working.metadata_version.description, (v) => (working.metadata_version.description = v)),
      textField("Define Version", working.metadata_version.define_version, (v) => (working.metadata_version.define_version = v)),
      refField("Comment", working.metadata_version.comment, (v) => (working.metadata_version.comment = v), { hint: "Optional comment on the define as a whole (def:CommentOID). Double-click to search or create.", onPicker: openCommentPicker }),
    ]));
    wrap.appendChild(stringListField("Expression Contexts", working.expression_contexts, (v) => (working.expression_contexts = v), 'Permitted FormalExpression/ProgrammingCode Context values, e.g. "SAS 9.4, R 4.4".'));
    return wrap;
  },

  standards(working) {
    if (!working.standards) working.standards = [];
    const wrap = el("div", {});
    const statusLine = el("div", { class: "field-hint", style: "margin:2px 0 10px;" }, "");
    wrap.appendChild(
      textField(
        "Local CSV standards folder",
        working.standards_folder,
        (v) => (working.standards_folder = v),
        { hint: "Folder of CDISC CSV exports this tree's standards_file: paths are relative to. Absolute, or relative to the define/ tree. Stored in this standards.yaml - save to apply." }
      )
    );
    wrap.appendChild(statusLine);
    const createSlot = el("div", { style: "margin:0 0 10px;" });
    wrap.appendChild(createSlot);
    const importSlot = el("div", { style: "margin-bottom:8px;" });
    wrap.appendChild(importSlot);
    const opts = { newItem: () => ({ name: "", type: "IG", version: "", status: "Final" }), addLabel: "+ Add standard" };
    wrap.appendChild(toggleableListEditor("standards", working.standards, STANDARD_FIELDS, opts));
    // Live status reflects the *saved* standards.yaml (the server resolves it), so it
    // catches up after Save rather than while typing.
    const refreshFolderStatus = () => {
      clear(createSlot);
      apiGet("/api/standards/config")
        .then(async (cfg) => {
          if (!cfg.folder) { statusLine.textContent = "No folder set - 'Add standard from local folder' and CSV scaffolding are unavailable."; return; }
          if (!cfg.exists) {
            statusLine.textContent = `⚠ ${cfg.error || "folder does not resolve"} (${cfg.folder})`;
            if (cfg.creatable) {
              const btn = el("button", { class: "secondary", type: "button", style: "font-size:12px;padding:4px 10px;" }, "Create this folder");
              btn.onclick = async () => {
                btn.disabled = true;
                btn.textContent = "Creating…";
                try {
                  await apiSend("POST", "/api/standards/config/create-folder");
                  showStatus(true, "Standards folder created");
                  refreshFolderStatus();
                  renderAddStandardFromFolder(importSlot, working);
                } catch (err) {
                  btn.disabled = false;
                  btn.textContent = "Create this folder";
                  showStatus(false, describeError(err));
                }
              };
              createSlot.appendChild(btn);
            }
            return;
          }
          try {
            const files = await apiGet("/api/standards/files");
            const n = files.categories.reduce((a, c) => a + c.files.length, 0);
            statusLine.textContent = `✓ ${cfg.resolved} - ${n} CSV file(s)`;
          } catch {
            statusLine.textContent = `✓ ${cfg.resolved}`;
          }
        })
        .catch(() => {});
    };
    refreshFolderStatus();
    renderAddStandardFromFolder(importSlot, working);
    return wrap;
  },

  documents(working) {
    if (!working.documents) working.documents = [];
    const wrap = el("div", {});
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:0 0 4px;" }, "Documents"));
    wrap.appendChild(toggleableListEditor("documents.documents", working.documents, [
      { key: "name", label: "Name", kind: "text" },
      { key: "href", label: "Href", kind: "text" },
      { key: "title", label: "Title", kind: "text" },
      { key: "oid", label: "OID override", kind: "text" },
    ], { newItem: () => ({ name: "", href: "", title: "" }), addLabel: "+ Add document" }));
    const docNames = () => new Set(working.documents.map((d) => d.name).filter(Boolean));
    const docListCheck = (v) => {
      const missing = splitList(v).filter((n) => !docNames().has(n));
      return missing.length ? `Not in Documents above: ${missing.join(", ")}` : null;
    };
    for (const [label, key] of [["Annotated CRF", "annotated_crf"], ["Supplemental Docs", "supplemental_docs"]]) {
      const row = attachValidation(stringListField(label, working[key], (v) => (working[key] = v), "Names of documents above, comma-separated."), docListCheck);
      revalidateOnEdit(wrap, row);
      wrap.appendChild(row);
    }
    return wrap;
  },

  datasets(working) {
    const wrap = el("div", {});

    // General dataset metadata - collapses to a one-line summary so the variables list
    // below gets the room. Collapse state is module-level, so it stays put across
    // autosaves and carries to the next dataset you open.
    const meta = el("div", { hidden: datasetMetaCollapsed || null });
    meta.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v), { validate: requiredField("Name") }),
      textField("Label", working.label, (v) => (working.label = v), {
        validate: (v) => requiredField("Label")(v) || maxLenField("Label", 40)(v),
        hint: "Dataset labels are capped at 40 characters in xpt v5.",
      }),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      selectField("Class", working.class, enumOptions(ENUMS.item_group_classes, working.class), (v) => (working.class = v), {
        validate: (v) => requiredField("Class")(v) || enumCheck("dataset class", () => ENUMS.item_group_classes)(v),
      }),
      textField("Structure", working.structure, (v) => (working.structure = v), { validate: requiredField("Structure") }),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      selectField("Purpose", working.purpose, ["Analysis", "Tabulation"], (v) => (working.purpose = v)),
      textField("Domain (SDTM)", working.domain, (v) => (working.domain = v)),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      textField("SAS Dataset Name", working.sas_dataset_name, (v) => (working.sas_dataset_name = v), { hint: "Defaults to Name. Set only when the transport file's dataset name differs.", placeholder: working.name || "" }),
      el("div", {}),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      checkboxField("Repeating", working.repeating, (v) => (working.repeating = v)),
      checkboxField("Is Reference Data", working.is_reference_data, (v) => (working.is_reference_data = v)),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      yesOnlyField("Non-standard dataset", working, "is_non_standard", "def:IsNonStandard - a sponsor-defined dataset that isn't part of the standard."),
      yesOnlyField("Has no data", working, "has_no_data", "def:HasNoData - the dataset is described but submitted with no records."),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      refField("Standard", working.standard, (v) => (working.standard = v), { hint: "The implementation guide, by its name in Standards.", suggestions: standardNames("IG") }),
      refField("Comment", working.comment, (v) => (working.comment = v), { hint: "Double-click to search existing comments or create a new one.", onPicker: openCommentPicker }),
    ]));
    const keysRow = attachValidation(stringListField("Keys", working.keys, (v) => (working.keys = v), "Comma-separated key variables, in sort order."), (v) => {
      const names = new Set((working.variables || []).map((x) => x.name));
      const missing = splitList(v).filter((k) => !names.has(k));
      return missing.length ? { warn: true, msg: `Not variables of this dataset: ${missing.join(", ")}` } : null;
    });
    meta.appendChild(keysRow);
    const subclasses = optionalList(working, "subclasses");
    const subBox = el("div", {});
    commitOnEdit(subBox, subclasses.commit);
    meta.appendChild(subBox);
    subBox.appendChild(el("h4", { class: "sub-heading" }, "Subclasses (def:SubClass)"));
    subBox.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "ADaM only - e.g. OCCURRENCE DATA STRUCTURE › ADVERSE EVENT."));
    subBox.appendChild(toggleableListEditor("datasets.subclasses", subclasses.list, [
      { key: "name", label: "Subclass", kind: "select", options: SUBCLASS_NAMES, required: true },
      { key: "parent_class", label: "Parent class", kind: "text", hint: "Optional: the class or subclass this one sits under.", suggest: () => [...ENUMS.item_group_classes, ...SUBCLASS_NAMES] },
    ], { newItem: () => ({ name: SUBCLASS_NAMES[1] }), addLabel: "+ Add subclass" }));
    meta.appendChild(aliasesField(working));

    const leafBox = el("div", {});
    function renderLeaf() {
      clear(leafBox);
      if (!working.leaf) {
        leafBox.appendChild(el("button", { class: "row-add", type: "button", onclick: () => { working.leaf = { href: "" }; notifyDirty(); renderLeaf(); } }, "+ Add file (leaf)"));
        return;
      }
      leafBox.appendChild(el("div", { class: "two-col" }, [
        textField("Href", working.leaf.href, (v) => (working.leaf.href = v)),
        textField("Title", working.leaf.title, (v) => (working.leaf.title = v), { hint: "Defaults to the href basename." }),
      ]));
      leafBox.appendChild(el("button", { class: "row-remove", type: "button", onclick: () => { working.leaf = null; notifyDirty(); renderLeaf(); } }, "✕ remove file"));
    }
    renderLeaf();
    meta.appendChild(el("fieldset", {}, [el("legend", {}, "File (def:leaf)"), leafBox]));

    const metaSummary = () => {
      const bits = [];
      if (working.class) bits.push(working.class);
      if (working.structure) bits.push(working.structure);
      if (working.purpose) bits.push(working.purpose);
      if (working.domain) bits.push("domain " + working.domain);
      if (refToText(working.standard)) bits.push(refToText(working.standard));
      if (working.keys && working.keys.length) bits.push("keys: " + working.keys.join(", "));
      if (working.leaf && working.leaf.href) bits.push(working.leaf.href);
      return bits.join("  ·  ") || "no metadata set yet";
    };
    const chevron = el("span", {}, datasetMetaCollapsed ? "▸" : "▾");
    const summarySpan = el("span", { class: "section-collapse-summary" }, datasetMetaCollapsed ? metaSummary() : "");
    wrap.appendChild(el("button", {
      class: "section-collapse", type: "button", title: "Show/hide dataset metadata",
      onclick: () => {
        datasetMetaCollapsed = !datasetMetaCollapsed;
        meta.hidden = datasetMetaCollapsed;
        chevron.textContent = datasetMetaCollapsed ? "▸" : "▾";
        summarySpan.textContent = datasetMetaCollapsed ? metaSummary() : "";
      },
    }, [chevron, el("span", {}, "Dataset metadata"), summarySpan]));
    wrap.appendChild(meta);

    if (!working.variables) working.variables = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:18px 0 4px;" }, "Variables"));
    const varsHost = el("div", {});
    wrap.appendChild(varsHost);
    renderDatasetVariables(varsHost, working);

    const actionRow = el("div", { style: "margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;" });
    actionRow.appendChild(
      el("button", {
        class: "secondary", type: "button",
        onclick: () => openAddVariablesFromStandardsModal(
          new Set(working.variables.map((v) => v.name)),
          (added) => {
            for (const v of added) working.variables.push(v);
            notifyDirty();
            renderDatasetVariables(varsHost, working);
          }
        ),
      }, "+ Add variable(s) from standards")
    );
    // Copying writes straight to disk server-side (webui/copy_variables.py), so the
    // in-memory `working` here would go stale the instant it succeeds - re-fetching via
    // selectItem() rather than patching `working` locally is what picks up the result.
    actionRow.appendChild(
      copyVariablesButton(
        state.selection.key,
        () => new Set(working.variables.map((v) => v.name)),
        () => selectItem("datasets", state.selection.key)
      )
    );
    wrap.appendChild(actionRow);
    return wrap;
  },

  codelists(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v)),
      textField("Label", working.label, (v) => (working.label = v)),
    ]));
    wrap.appendChild(selectField("Data Type", working.type, ["text", "integer", "float"], (v) => (working.type = v)));

    // Define-XML's three CodeList shapes. The model discriminates the first two purely on
    // whether the terms carry Decode (EnumeratedCodeList._check_decode_uniform); "external"
    // is the ExternalCodeListDef branch (has `external:`, no terms).
    const KIND_LABELS = {
      decoded: "Coded values with Decode (CodeListItem)",
      enumerated: "Coded values only, no Decode (EnumeratedItem)",
      external: "External dictionary reference (ExternalCodeList)",
    };
    const KIND_BY_LABEL = Object.fromEntries(Object.entries(KIND_LABELS).map(([k, v]) => [v, k]));
    const currentKind = () => {
      if (working.external != null) return "external";
      const t = working.terms || [];
      return t.length ? (t[0].decode != null ? "decoded" : "enumerated") : "decoded";
    };

    async function switchKind(next) {
      const cur = currentKind();
      if (next === cur) return;
      const losingTerms = cur !== "external" && next === "external" && (working.terms || []).length;
      const losingDecodes = cur === "decoded" && next === "enumerated" && (working.terms || []).some((t) => t.decode);
      const lose = (msg) => uiConfirm(msg, { title: "Change codelist kind", danger: true });
      if (losingTerms && !(await lose("Switching to an external dictionary discards this codelist's terms."))) return renderEditor();
      if (losingDecodes && !(await lose("Switching to EnumeratedItem drops every term's Decode value."))) return renderEditor();
      if (next === "external") {
        for (const k of ["terms", "extended", "standard", "sas_format_name", "comment", "nci_code", "aliases"]) delete working[k];
        working.external = { dictionary: "", version: "" };
      } else {
        delete working.external;
        working.terms = working.terms || [];
        for (const t of working.terms) {
          if (next === "decoded" && t.decode == null) t.decode = "";
          if (next === "enumerated") delete t.decode;
        }
      }
      notifyDirty();
      renderShape();
    }
    wrap.appendChild(
      selectField("Codelist kind", KIND_LABELS[currentKind()], Object.values(KIND_LABELS), (v) => switchKind(KIND_BY_LABEL[v]), {
        required: true,
        hint: "CodeListItem carries a human-readable Decode per code; EnumeratedItem is bare codes; External points at a dictionary (MedDRA, LOINC, …).",
      })
    );

    let dictNames = externalDictNamesCache || [];
    const shapeBox = el("div", {});
    function renderShape() {
      clear(shapeBox);
      if (currentKind() === "external") {
        if (!working.external) working.external = { dictionary: "", version: "" };
        shapeBox.appendChild(el("div", { class: "two-col" }, [
          textField("Dictionary", working.external.dictionary, (v) => (working.external.dictionary = v), {
            suggestions: dictNames,
            hint: dictNames.length
              ? "CDISC CT C66788 'CodeList Dictionary Name' - pick one or type your own (the codelist is extensible; a free-text value doesn't add a separate CT to define.xml)."
              : "e.g. MedDRA, LOINC, SNOMED CT, WHODrug. Attach a CT standard for a picklist.",
          }),
          textField("Version", working.external.version, (v) => (working.external.version = v)),
        ]));
      } else {
        if (!working.terms) working.terms = [];
        shapeBox.appendChild(el("div", { class: "two-col" }, [
          checkboxField("Non-standard codelist (def:IsNonStandard)", working.extended, (v) => (working.extended = v)),
          textField("NCI Code", working.nci_code, (v) => (working.nci_code = v)),
        ]));
        shapeBox.appendChild(el("div", { class: "two-col" }, [
          refField("Standard (CT version)", working.standard, (v) => (working.standard = v), { hint: "The CT standard its terms come from, by name in Standards.", suggestions: standardNames("CT") }),
          textField("SAS Format Name", working.sas_format_name, (v) => (working.sas_format_name = v)),
        ]));
        shapeBox.appendChild(el("div", { class: "two-col" }, [
          refField("Comment", working.comment, (v) => (working.comment = v), { hint: "Double-click to search existing comments or create a new one.", onPicker: openCommentPicker }),
          aliasesField(working, {}, { noNci: true, hint: "Sponsor aliases (e.g. Context Sponsor). The NCI C-code goes in NCI Code, not here." }),
        ]));
        shapeBox.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Terms"));
        const termsHost = el("div", {});
        shapeBox.appendChild(termsHost);
        renderCodelistTerms(termsHost, working, { withDecode: currentKind() === "decoded" });
      }
    }
    renderShape();
    wrap.appendChild(shapeBox);
    // Fill the Dictionary picklist once the C66788 lookup lands (only matters if external).
    ensureExternalDictNames().then((names) => {
      if (names && names.length && names !== dictNames) {
        dictNames = names;
        if (currentKind() === "external") renderShape();
      }
    });
    return wrap;
  },

  methods(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v)),
      selectField("Type", working.type, ["Computation", "Imputation", "Other"], (v) => (working.type = v)),
    ]));
    wrap.appendChild(textareaField("Description", working.description, (v) => (working.description = v), { hint: "Required whenever expressions: are present." }));
    const expressions = optionalList(working, "expressions");
    commitOnEdit(wrap, expressions.commit);
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Formal Expressions"));
    wrap.appendChild(
      toggleableListEditor(
        "methods.expressions",
        expressions.list,
        [
          { key: "context", label: "Context", kind: "text", hint: 'e.g. "SAS 9.4" - must be unique per method.' },
          { key: "code", label: "Code", kind: "textarea", code: true },
        ],
        { newItem: () => ({ context: "", code: "" }), addLabel: "+ Add expression" }
      )
    );
    const mdocs = optionalList(working, "documents");
    commitOnEdit(wrap, mdocs.commit);
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Documentation references"));
    wrap.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "Documents (with optional PDF page references) where this method is specified - e.g. an ADRG section."));
    wrap.appendChild(documentRefListEditor("methods.documents", mdocs.list));
    return wrap;
  },

  comments(working) {
    const wrap = el("div", {});
    wrap.appendChild(textareaField("Description", working.description, (v) => (working.description = v)));
    const cdocs = optionalList(working, "documents");
    commitOnEdit(wrap, cdocs.commit);
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Documents"));
    wrap.appendChild(documentRefListEditor("comments.documents", cdocs.list));
    return wrap;
  },

  whereclauses(working) {
    const wrap = el("div", {});
    if (!working.conditions) working.conditions = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:0 0 4px;" }, "Conditions"));
    wrap.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "All conditions must hold (AND)."));
    wrap.appendChild(whereConditionsEditor("whereclauses.conditions", working.conditions));
    const comment = refField("Join comment", working.comment, (v) => (working.comment = v), { hint: JOIN_COMMENT_HINT, validate: joinCommentCheck(() => working.conditions), onPicker: openCommentPicker });
    comment.style.marginTop = "14px";
    wrap.appendChild(comment);
    revalidateOnEdit(wrap, comment);
    return wrap;
  },

  valuelists(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Dataset", working.dataset, (v) => (working.dataset = v), { suggestions: datasetNameList(), validate: requiredField("Dataset") }),
      textField("Variable", working.variable, (v) => (working.variable = v), {
        suggestions: variablesOf(working.dataset), validate: (v) => requiredField("Variable")(v) ||
          (v && variablesOf(working.dataset).length && !variablesOf(working.dataset).includes(v) ? { warn: true, msg: `${working.dataset} has no saved variable ${v}` } : null),
        hint: "The variable whose values this list describes; its valuelist: field must point back here.",
      }),
    ]));
    if (!working.entries) working.entries = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Entries"));
    wrap.appendChild(
      toggleableListEditor(
        "valuelists.entries",
        working.entries,
        [{ key: "name", label: "Entry Name", kind: "text" }],
        {
          newItem: () => ({ name: "", where: "", item: { name: "", label: "", type: "text", mandatory: false } }),
          addLabel: "+ Add entry",
          extra: (item) => {
            const box = el("div", {});
            box.appendChild(whereEditor(item, { viewKey: "valuelists.entries.where", commentKey: "comment" }));
            box.appendChild(el("fieldset", {}, [el("legend", {}, "Item"), ...variableFieldSpecs().map((spec) => buildFieldFromSpec(spec, item.item))]));
            return box;
          },
        }
      )
    );
    return wrap;
  },

  analysis_results(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v)),
      textField("Title", working.title, (v) => (working.title = v)),
    ]));
    wrap.appendChild(el("h4", { class: "sub-heading" }, "Output document"));
    wrap.appendChild(documentRefFields(working, "document", { hint: "The submitted output (table, figure or listing), from documents.yaml, by name.", validate: requiredField("Document") }));
    if (!working.results) working.results = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Results"));
    wrap.appendChild(
      toggleableListEditor(
        "analysis_results.results",
        working.results,
        [
          { key: "name", label: "Name", kind: "text", validate: requiredField("Name") },
          { key: "description", label: "Description", kind: "textarea", validate: requiredField("Description") },
          { key: "parameter", label: "Parameter", kind: "ref", hint: "The parameter variable, if any: DATASET.VARIABLE, e.g. ADLB.PARAMCD.", suggest: () => itemRefList(), validate: itemRefCheck },
          { key: "reason", label: "Analysis Reason", kind: "text", suggest: () => ENUMS.analysis_reasons, hint: "Pick one, or type your own (the list is extensible).", validate: requiredField("Analysis Reason") },
          { key: "purpose", label: "Analysis Purpose", kind: "text", suggest: () => ENUMS.analysis_purposes, hint: "Pick one, or type your own (the list is extensible).", validate: requiredField("Analysis Purpose") },
          { key: "oid", label: "OID override", kind: "oid" },
        ],
        {
          newItem: () => ({ name: "", description: "", reason: "", purpose: "", datasets: [] }),
          addLabel: "+ Add result",
          extra: (item) => armResultDetails(item),
        }
      )
    );
    return wrap;
  },
};

// ---------------------------------------------------------------------------
// "Used by" / orphan panel
// ---------------------------------------------------------------------------

function kindLabel(kind) {
  const meta = state.kinds.find((k) => k.kind === kind);
  return meta ? meta.label : kind;
}

function renderUsagesPanel(usagesData) {
  if (!usagesData) {
    return el("div", { class: "field-hint", style: "margin-bottom:14px;" }, "Usages unavailable.");
  }
  if (usagesData.used_by.length === 0) {
    return el("div", { class: "usages-panel usages-empty" }, [
      el("span", { class: "orphan-badge" }, "unused"),
      " Nothing else in the tree references this - best-effort (a literal {oid: ...} reference wouldn't be detected).",
    ]);
  }
  // Group by referencing kind so e.g. five variables in the same dataset show once,
  // not as five separate lines.
  const byKind = {};
  for (const u of usagesData.used_by) {
    (byKind[u.kind] = byKind[u.kind] || []).push(u);
  }
  const rows = [];
  for (const [k, us] of Object.entries(byKind)) {
    const byObject = {};
    for (const u of us) {
      const key = `${u.key} ${u.label}`;
      (byObject[key] = byObject[key] || { key: u.key, label: u.label, fields: new Set() }).fields.add(u.field);
    }
    for (const obj of Object.values(byObject)) {
      rows.push(
        el("div", { class: "usage-row" }, [
          el("span", { class: "usage-kind" }, kindLabel(k)),
          el("button", { class: "usage-link", type: "button", onclick: () => selectItem(k, obj.key) }, obj.label),
          el("span", { class: "usage-field" }, `via ${[...obj.fields].join(", ")}`),
        ])
      );
    }
  }
  return el("div", { class: "usages-panel" }, [el("div", { class: "usages-title" }, `Used by ${usagesData.used_by.length === 1 ? "1 object" : `${rows.length} object(s)`}:`), ...rows]);
}

// ---------------------------------------------------------------------------
// Modal dialogs. `bodyBuilder(close)` builds the modal's content; `close()` tears the
// overlay down (also wired to Escape and clicking outside the modal). Modals stack:
// Escape only closes the topmost one. The app never uses the browser's own
// alert()/confirm()/prompt() - uiAlert/uiConfirm/uiPrompt below are the in-page
// replacements, each a Promise. (The one native dialog left is beforeunload's, which
// browsers don't let a page replace.)
// ---------------------------------------------------------------------------

function openModal(title, bodyBuilder, onClose, opts = {}) {
  const overlay = el("div", { class: "modal-overlay", onclick: (e) => { if (e.target === overlay) close(); } });
  let closed = false;
  function close() {
    if (closed) return;
    closed = true;
    overlay.remove();
    document.removeEventListener("keydown", onKeydown);
    if (onClose) onClose();
  }
  function onKeydown(e) {
    if (e.key !== "Escape") return;
    const all = document.querySelectorAll(".modal-overlay");
    if (all[all.length - 1] !== overlay) return;
    e.stopPropagation();
    close();
  }
  document.addEventListener("keydown", onKeydown);
  const modal = el("div", { class: `modal${opts.small ? " modal-small" : ""}` }, [
    el("div", { class: "modal-header" }, [el("div", { class: "modal-title" }, title), el("button", { class: "modal-close", type: "button", onclick: close }, "✕")]),
    el("div", { class: "modal-body" }, [bodyBuilder(close)]),
  ]);
  overlay.appendChild(modal);
  document.body.appendChild(overlay);
  return close;
}

// The shared shape of the three small dialogs: a message, an optional text input, and
// OK/Cancel. Resolves to the input's value (prompt), true (confirm/alert OK), or null
// when dismissed. `validate(value)` returns an error string to show inline (the dialog
// stays open), or null.
function smallDialog({ title, message, input, okLabel = "OK", cancelLabel = "Cancel", danger = false, validate }) {
  return new Promise((resolve) => {
    let result = null;
    openModal(
      title,
      (close) => {
        const field = input ? el("input", { type: "text", class: "dialog-input" }) : null;
        if (field) field.value = input.value || "";
        const err = el("div", { class: "dialog-error", hidden: true });
        const ok = el("button", { class: danger ? "danger" : "primary", type: "button" }, okLabel);
        const submit = () => {
          const value = field ? field.value.trim() : true;
          const problem = validate ? validate(value) : null;
          if (problem) {
            err.textContent = problem;
            err.hidden = false;
            if (field) field.focus();
            return;
          }
          result = value;
          close();
        };
        ok.onclick = submit;
        const onEnter = (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            submit();
          }
        };
        if (field) field.addEventListener("keydown", onEnter);
        else ok.addEventListener("keydown", onEnter);
        setTimeout(() => {
          if (field) {
            field.focus();
            field.select();
          } else ok.focus();
        }, 0);
        return el("div", { class: "dialog" }, [
          message ? el("div", { class: "dialog-message" }, message) : null,
          field,
          err,
          el("div", { class: "dialog-buttons" }, [
            cancelLabel ? el("button", { class: "secondary", type: "button", onclick: close }, cancelLabel) : null,
            ok,
          ]),
        ]);
      },
      () => resolve(result),
      { small: true }
    );
  });
}

async function uiAlert(message, title = "Note") {
  await smallDialog({ title, message, cancelLabel: null });
}

// Resolves true only on OK - Escape, ✕, Cancel and a click outside are all "no".
async function uiConfirm(message, { title = "Confirm", okLabel = "Continue", danger = false } = {}) {
  return (await smallDialog({ title, message, okLabel, danger })) === true;
}

// Resolves to the trimmed text, or null when cancelled. Blank is refused inline unless
// `allowBlank`.
function uiPrompt(message, value = "", { title = "Enter a value", okLabel = "OK", validate, allowBlank = false } = {}) {
  return smallDialog({
    title,
    message,
    okLabel,
    input: { value },
    validate: (v) => (!allowBlank && !v ? "This can't be blank." : validate ? validate(v) : null),
  });
}

// The recurring "unsaved changes will be lost" gate.
function confirmDiscard(message = "You have unsaved changes that will be lost. Continue?") {
  return state.dirty ? uiConfirm(message, { title: "Unsaved changes", okLabel: "Discard changes", danger: true }) : Promise.resolve(true);
}

// ---------------------------------------------------------------------------
// "Copy variables from..." - datasets only, next to the variables list's own
// "+ Add variable". Orchestrated server-side (webui/copy_variables.py): one copy can
// touch several files (the target dataset, plus any duplicated methods/comments/
// value lists/where-clauses), which a single POST keeps atomic-ish in a way a
// sequence of separate frontend calls wouldn't be.
// ---------------------------------------------------------------------------

function copyVariablesButton(targetDatasetKey, getExistingVariableNames, onCopied) {
  return el(
    "button",
    {
      class: "secondary",
      type: "button",
      style: "margin-top:8px;margin-left:8px;",
      // Read the current name set fresh on click, not once at render time - the user
      // may have added/removed variables since this button was drawn.
      onclick: () => openCopyVariablesModal(targetDatasetKey, getExistingVariableNames(), onCopied),
    },
    "Copy variables from..."
  );
}

function openCopyVariablesModal(targetDatasetKey, existingVariableNames, onCopied) {
  // openModal hands the real close() to its bodyBuilder callback, but this function
  // builds its body as one long sequence up front rather than as that callback itself
  // (easier to follow than nesting the whole thing) - so `close` starts as a no-op and
  // gets replaced with the real one below, before openModal ever shows the dialog to
  // the user (and therefore before any handler referencing it can possibly fire).
  let close = () => {};
  const otherDatasets = (state.itemsByKind.datasets || []).filter((i) => i.key !== targetDatasetKey);
  const form = { sourceKey: "", referenceMode: "share", setPredecessor: false, selected: new Set() };

  const body = el("div", {});
  const sourceSelect = el("select", {}, [
    el("option", { value: "" }, "Select a dataset…"),
    ...otherDatasets.map((i) => el("option", { value: i.key }, i.label)),
  ]);
  const varListBox = el("div", { style: "margin:10px 0;max-height:260px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;padding:8px 10px;" }, [
    el("div", { class: "field-hint" }, "Pick a source dataset above first."),
  ]);
  const selectAllRow = el("div", { hidden: true, style: "margin-bottom:6px;" }, [
    el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;margin-right:6px;", onclick: () => { form.selected = new Set(currentCopyableNames()); renderVarList(); } }, "Select all"),
    el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;", onclick: () => { form.selected.clear(); renderVarList(); } }, "Select none"),
  ]);
  let currentSourceVariables = [];

  function currentCopyableNames() {
    return currentSourceVariables.filter((v) => !existingVariableNames.has(v.name)).map((v) => v.name);
  }

  function renderVarList() {
    clear(varListBox);
    if (!currentSourceVariables.length) {
      varListBox.appendChild(el("div", { class: "field-hint" }, "This dataset has no variables."));
      return;
    }
    for (const v of currentSourceVariables) {
      const alreadyExists = existingVariableNames.has(v.name);
      const checkbox = el("input", {
        type: "checkbox",
        disabled: alreadyExists ? "" : null,
        onchange: (e) => {
          if (e.target.checked) form.selected.add(v.name);
          else form.selected.delete(v.name);
          updateConfirmState();
        },
      });
      checkbox.checked = form.selected.has(v.name);
      varListBox.appendChild(
        el("label", { style: `display:flex;align-items:baseline;gap:6px;padding:2px 0;font-size:13px;${alreadyExists ? "color:var(--text-dim);" : ""}` }, [
          checkbox,
          v.name,
          v.label ? el("span", { style: "color:var(--text-dim);font-size:11px;" }, `- ${v.label}`) : null,
          alreadyExists ? el("span", { class: "orphan-badge", style: "background:var(--bg-alt);color:var(--text-dim);" }, "already exists") : null,
        ])
      );
    }
  }

  sourceSelect.addEventListener("change", async () => {
    form.sourceKey = sourceSelect.value;
    form.selected.clear();
    predecessorCheckbox.parentElement.querySelector("span") && (predecessorCheckbox.parentElement.querySelector("span").textContent = ` Set origin to Predecessor from ${form.sourceKey || "…"}`);
    if (!form.sourceKey) {
      currentSourceVariables = [];
      selectAllRow.hidden = true;
      renderVarList();
      return;
    }
    clear(varListBox);
    varListBox.appendChild(el("div", { class: "field-hint" }, "Loading…"));
    try {
      const { data } = await API.get("datasets", form.sourceKey);
      currentSourceVariables = data.variables || [];
    } catch (err) {
      currentSourceVariables = [];
      showStatus(false, describeError(err));
    }
    selectAllRow.hidden = currentSourceVariables.length === 0;
    renderVarList();
    updateConfirmState();
  });

  const predecessorCheckbox = el("input", { type: "checkbox", onchange: (e) => (form.setPredecessor = e.target.checked) });

  const confirmBtn = el("button", { class: "primary", type: "button", disabled: "" }, "Copy variables");
  function updateConfirmState() {
    confirmBtn.disabled = form.selected.size === 0;
    confirmBtn.textContent = form.selected.size ? `Copy ${form.selected.size} variable${form.selected.size === 1 ? "" : "s"}` : "Copy variables";
  }

  body.appendChild(fieldRow("Source dataset", sourceSelect));
  body.appendChild(selectAllRow);
  body.appendChild(varListBox);
  body.appendChild(
    el("div", { class: "field-row" }, [
      el("label", {}, "Referenced comments, methods, value lists and where clauses"),
      el("div", { style: "display:flex;flex-direction:column;gap:6px;margin-top:4px;" }, [
        el("label", { style: "display:flex;align-items:center;gap:6px;font-weight:400;font-size:13px;" }, [
          el("input", { type: "radio", name: "ref-mode", checked: "", onchange: () => (form.referenceMode = "share") }),
          "Share - copied variables keep pointing at the source's objects",
        ]),
        el("label", { style: "display:flex;align-items:center;gap:6px;font-weight:400;font-size:13px;" }, [
          el("input", { type: "radio", name: "ref-mode", onchange: () => (form.referenceMode = "duplicate") }),
          "Duplicate - give this dataset its own independent copies",
        ]),
      ]),
      el("div", { class: "field-hint" }, "Codelists are always shared, regardless of this choice - they're controlled terminology, meant to be reused, not owned by one dataset."),
    ])
  );
  body.appendChild(
    el("div", { class: "field-row" }, [
      el("label", { style: "display:flex;align-items:center;gap:6px;font-weight:400;font-size:13px;color:var(--text);" }, [predecessorCheckbox, el("span", {}, " Set origin to Predecessor from …")]),
      el("div", { class: "field-hint" }, "Replaces each copied variable's origin: with {type: Predecessor, source: \"<source dataset>.<variable>\"}, discarding whatever origin it had."),
    ])
  );

  const errorBox = el("div", {});
  body.appendChild(errorBox);
  body.appendChild(
    el("div", { style: "display:flex;justify-content:flex-end;gap:8px;margin-top:16px;" }, [
      el("button", { class: "secondary", type: "button", onclick: () => close() }, "Cancel"),
      confirmBtn,
    ])
  );

  confirmBtn.addEventListener("click", async () => {
    confirmBtn.disabled = true;
    clear(errorBox);
    try {
      const result = await apiSend("POST", `/api/kinds/datasets/items/${encodeKey(targetDatasetKey)}/copy-variables`, {
        source_key: form.sourceKey,
        variable_names: [...form.selected],
        reference_mode: form.referenceMode,
        set_predecessor: form.setPredecessor,
      });
      close();
      const parts = [`Copied ${result.copied.length} variable${result.copied.length === 1 ? "" : "s"}.`];
      if (result.skipped.length) parts.push(`Skipped: ${result.skipped.map((s) => `${s.name} (${s.reason})`).join(", ")}.`);
      if (result.created.length) parts.push(`Created ${result.created.length} new file${result.created.length === 1 ? "" : "s"}.`);
      showStatus(true, parts.join(" "));
      onCopied();
    } catch (err) {
      errorBox.innerHTML = "";
      errorBox.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
      confirmBtn.disabled = false;
    }
  });

  return openModal("Copy variables from another dataset", (c) => {
    close = c;
    return body;
  });
}

function rawJsonEditor(working, onParsed) {
  const ta = el("textarea", { class: "code", style: "min-height:400px;", oninput: (e) => { ta.dataset.text = e.target.value; notifyDirty(); } });
  ta.value = JSON.stringify(working, null, 2);
  ta.dataset.text = ta.value;
  ta.parse = () => {
    try {
      return JSON.parse(ta.dataset.text);
    } catch (err) {
      throw new Error(`invalid JSON: ${err.message}`);
    }
  };
  return ta;
}

function renderEmptyState(text) {
  const editorEl = document.getElementById("editor");
  if (!editorEl) return; // setup screen replaced the two-pane layout
  clear(editorEl);
  editorEl.appendChild(el("div", { id: "empty-state" }, text || "Pick an object on the left to edit it."));
}

// `define` with no arguments starts the server with no tree (server.py's /api/setup/*).
// Replace the two-pane layout with a launcher: reopen a recent tree, browse to one, or
// scaffold a new one - then reload once the server has adopted the choice.
async function renderSetup() {
  document.title = "Open a define tree - define edit";
  const appEl = document.getElementById("app");
  clear(appEl);

  // If a tree is already open (this is "Open another tree", not first-run), offer a
  // way back to it - reloading returns here since the server's root is unchanged.
  let currentSource = null;
  try {
    currentSource = (await API.info()).source;
  } catch {
    /* first run - no tree open */
  }

  const errLine = el("div", { class: "setup-error", hidden: true });

  function fail(err) {
    const msg = describeError(err);
    errLine.textContent = msg;
    errLine.hidden = false;
    showStatus(false, msg);
  }
  function fieldRow(label, input) {
    return el("div", { class: "field-row" }, [el("label", {}, label), input]);
  }
  async function adopt(promise, btn) {
    errLine.hidden = true;
    if (btn) btn.disabled = true;
    try {
      await promise;
      location.reload();
    } catch (err) {
      if (btn) btn.disabled = false;
      fail(err);
    }
  }

  // --- recently opened trees (server already dropped any that moved/vanished) ---
  let recent = [];
  try {
    recent = (await API.setupRecent()).recent || [];
  } catch {
    /* no recents endpoint / none recorded */
  }
  const recentBox = el("div", { class: "setup-recent" });
  if (recent.length) {
    recentBox.appendChild(el("div", { class: "setup-section-title" }, "Recent"));
    for (const r of recent) {
      recentBox.appendChild(el("button", { class: "setup-recent-row", type: "button", title: r.path, onclick: (e) => adopt(API.setupOpen(r.path), e.currentTarget) }, [
        el("div", { class: "setup-recent-head" }, [
          el("span", { class: "setup-recent-name" }, r.name),
          r.protocol ? el("span", { class: "setup-recent-proto" }, r.protocol) : null,
        ]),
        el("div", { class: "setup-recent-path" }, r.path),
      ]));
    }
  }

  // --- browse + create (one folder context drives both) ---
  const pathLine = el("div", { class: "setup-path" });
  const listBox = el("div", { class: "setup-list" });
  const openRow = el("div", { class: "setup-actions" });
  const cFolder = el("input", { type: "text", value: "define" });
  const cStudy = el("input", { type: "text", placeholder: "e.g. ABC-101" });
  const cProto = el("input", { type: "text", placeholder: "defaults to the study name" });
  const cHint = el("div", { class: "setup-note" });
  const cBtn = el("button", { class: "primary", type: "button" }, "Create & open");
  let folderPath = null;

  async function go(path) {
    errLine.hidden = true;
    try {
      renderBrowser(await API.setupBrowse(path));
    } catch (err) {
      fail(err);
    }
  }

  function renderBrowser(data) {
    folderPath = data.path;
    clear(pathLine);
    pathLine.appendChild(el("span", { class: "setup-path-label" }, "Location"));
    pathLine.appendChild(el("code", {}, data.path));
    if (!data.writable) pathLine.appendChild(el("span", { class: "setup-tag warn" }, "read-only"));

    clear(listBox);
    if (data.parent) {
      listBox.appendChild(el("button", { class: "setup-row up", type: "button", onclick: () => go(data.parent) }, "↑  parent folder"));
    }
    for (const e of data.entries) {
      listBox.appendChild(el("button", { class: "setup-row", type: "button", onclick: () => go(e.path) }, [
        el("span", { class: "setup-row-name" }, e.name),
        e.is_tree ? el("span", { class: "setup-tag" }, "define tree") : null,
      ]));
    }
    if (!data.entries.length) {
      listBox.appendChild(el("div", { class: "setup-note" }, "no sub-folders here"));
    }

    clear(openRow);
    if (data.is_tree) {
      openRow.appendChild(el("button", { class: "primary", type: "button", onclick: (e) => adopt(API.setupOpen(data.path), e.currentTarget) }, "Open this folder"));
    } else {
      openRow.appendChild(el("div", { class: "setup-note" }, "open a folder that contains study.yaml, or create one below"));
    }
    cHint.textContent = `A new folder is created inside ${data.path}`;
    cBtn.disabled = !data.writable;
  }

  cBtn.onclick = (e) => {
    if (!cStudy.value.trim()) {
      cStudy.focus();
      return;
    }
    adopt(
      API.setupInit({
        parent: folderPath,
        name: cFolder.value.trim() || "define",
        study_name: cStudy.value.trim(),
        protocol_name: cProto.value.trim(),
      }),
      e.currentTarget,
    );
  };

  const folderPanel = el("details", { class: "setup-folder", open: recent.length ? null : "" }, [
    el("summary", {}, recent.length ? "Open another folder, or create a new tree" : "Choose a folder"),
    el("div", { class: "setup-browser" }, [pathLine, listBox]),
    openRow,
    el("div", { class: "setup-divider" }, "or create a new tree"),
    el("div", { class: "setup-create" }, [
      fieldRow("New folder name", cFolder),
      fieldRow("Study name", cStudy),
      fieldRow("Protocol name", cProto),
      cHint,
      cBtn,
    ]),
  ]);

  appEl.appendChild(el("div", { class: "setup-wrap" }, [
    currentSource
      ? el("button", { class: "setup-back", type: "button", onclick: () => location.reload() }, "← Back to the current tree")
      : null,
    el("h1", { class: "setup-title" }, "Open a define tree"),
    el("p", { class: "setup-intro" }, recent.length
      ? "Reopen one you've worked on, browse to another folder, or start a new tree."
      : "Choose a folder for your define YAML files - browse to a tree you already have, or create a new one."),
    errLine,
    recentBox,
    folderPanel,
  ]));

  await go(null);
}

function renderEditor() {
  const editorEl = document.getElementById("editor");
  clear(editorEl);
  const { kind, key } = state.selection;
  const isNew = state.isNew;

  const header = el("div", { class: "editor-header" }, [
    el("div", {}, [el("div", { class: "editor-title" }, isNew ? `New ${kind} - ${key}` : key), el("div", { class: "editor-subtitle" }, `${kind}/${key}.yaml`)]),
  ]);

  const actions = el("div", { class: "editor-actions" });
  actions.appendChild(el("span", { id: "dirty-indicator", style: "font-size:12px;color:var(--text-dim);align-self:center;margin-right:4px;" }, ""));
  const autosaveToggle = el("input", {
    type: "checkbox",
    onchange: (e) => {
      state.autosave = e.target.checked;
      API.putEditorState({ autosave: state.autosave }).catch(() => {});
      if (state.autosave && state.dirty) currentSave({ keepName: true });
    },
  });
  autosaveToggle.checked = state.autosave;
  actions.appendChild(
    el("label", { style: "display:flex;align-items:center;gap:5px;font-size:12px;color:var(--text-dim);align-self:center;margin-right:4px;cursor:pointer;" }, [autosaveToggle, "Autosave"])
  );
  const rawBtn = el("button", { class: "secondary", type: "button", onclick: () => { state.raw = !state.raw; renderEditor(); } }, state.raw ? "Structured" : "Raw JSON");
  actions.appendChild(rawBtn);
  if (!SINGLETON_KINDS[kind] && !isNew) {
    actions.appendChild(el("button", { class: "secondary", type: "button", title: "Rename or move this object, updating every reference to it", onclick: openRenameDialog }, "Rename…"));
    actions.appendChild(el("button", { class: "secondary", type: "button", title: "Start a new object as a copy of this one", onclick: duplicateObject }, "Duplicate…"));
  }
  if (!SINGLETON_KINDS[kind]) {
    actions.appendChild(
      el(
        "button",
        {
          class: "danger",
          type: "button",
          onclick: async () => {
            const n = state.usages ? state.usages.used_by.length : 0;
            const warn = n ? ` ${n} object(s) reference it - those references will break.` : "";
            if (!(await uiConfirm(`Delete ${kind}/${key}.yaml?${warn}`, { title: "Delete", okLabel: "Delete", danger: true }))) return;
            try {
              await API.remove(kind, key);
              delete state.itemsByKind[kind];
              state.selection = null;
              await loadKindItems(kind);
              renderSidebar();
              renderEmptyState("Deleted. Pick another object on the left.");
            } catch (err) {
              showStatus(false, describeError(err));
            }
          },
        },
        "Delete"
      )
    );
  }
  const saveBtn = el("button", { class: "primary", type: "button", onclick: () => doSave() }, "Save");
  actions.appendChild(saveBtn);
  header.appendChild(actions);
  editorEl.appendChild(header);

  if (!isNew && !SINGLETON_KINDS[kind]) {
    editorEl.appendChild(renderUsagesPanel(state.usages));
  }

  const errorBox = el("div", { id: "error-box" });
  editorEl.appendChild(errorBox);

  const body = el("div", { id: "editor-body" });
  editorEl.appendChild(body);

  let rawTa = null;
  if (state.raw) {
    rawTa = rawJsonEditor(state.working);
    body.appendChild(rawTa);
  } else {
    const builder = EDITORS[kind];
    if (builder) {
      body.appendChild(builder(state.working));
      if (!SINGLETON_KINDS[kind]) body.appendChild(oidOverrideSection(state.working));
    } else {
      body.appendChild(el("div", { class: "field-hint" }, "No structured editor for this kind yet - use Raw JSON."));
    }
  }

  // A changed Name on a saved dataset/codelist is a rename: references resolve by name,
  // so writing name: alone would break every one of them. The rest of the object saves
  // under the old name, then rename.py renames it and rewrites the references (and
  // moves the file when its name followed the old one). `keepName` (autosave, and the
  // pre-save of a tree operation) saves everything but the name - renaming mid-typing
  // would rewrite the whole tree on every pause. Returns true when the disk is current
  // (a kept name change aside).
  async function doSave({ keepName = false } = {}) {
    let payload = pruneNulls(state.working);
    if (state.raw) {
      try {
        state.working = rawTa.parse();
        payload = pruneNulls(state.working);
      } catch (err) {
        showStatus(false, err.message);
        return false;
      }
    }
    const oldName = state.savedName;
    const newName = typeof payload.name === "string" ? payload.name.trim() : payload.name;
    const renaming = !state.isNew && NAME_KINDS.has(kind) && typeof oldName === "string" && newName !== oldName;
    if (renaming) {
      if (!newName) {
        showStatus(false, "Name can't be blank.");
        return false;
      }
      payload = { ...payload, name: oldName };
    }
    saveBtn.disabled = true;
    clear(errorBox);
    try {
      await API.save(kind, key, payload);
      if (renaming && !keepName) {
        const body = { new_name: newName };
        const newKey = followingKey(key, oldName, newName);
        if (newKey && newKey !== key) body.new_key = newKey;
        let r;
        try {
          r = await API.rename(kind, key, body);
        } catch (err) {
          renderErrors(errorBox, err);
          showStatus(false, `Saved, but not renamed: ${describeError(err)}`);
          return false;
        }
        resetEditingState();
        await reloadAfterTreeOperation(kind, r.key);
        showStatus(true, `Saved and renamed ${oldName} to ${newName}${describeUpdated(r.updated)}.`);
        return true;
      }
      state.pendingRename = renaming;
      if (!renaming) state.savedName = payload.name;
      showStatus(true, renaming ? "Saved - the Name change waits for Save, which renames every reference." : "Saved.");
      if (kind === "standards") refreshStandardsCache();
      if (kind === "documents") refreshDocumentsCache();
      if (kind === "datasets" || kind === "valuelists") refreshRefsCache();
      state.isNew = false;
      state.dirty = renaming;
      updateDirtyIndicator();
      await loadKindItems(kind);
      renderSidebar();
      return true;
    } catch (err) {
      renderErrors(errorBox, err);
      showStatus(false, "Not saved - see errors above.");
      return false;
    } finally {
      saveBtn.disabled = false;
    }
  }

  currentSave = doSave;
}

function renderErrors(box, err) {
  clear(box);
  const detail = err.body && err.body.detail;
  if (!detail) {
    box.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
    return;
  }
  const items = Array.isArray(detail) ? detail.map((d) => `${(d.loc || []).join(".")}: ${d.msg}`) : [String(detail)];
  box.appendChild(el("div", { class: "error-list" }, items.map((t) => el("div", {}, t))));
}

function describeError(err) {
  if (err && err.body && err.body.detail) return typeof err.body.detail === "string" ? err.body.detail : JSON.stringify(err.body.detail);
  return err && err.message ? err.message : String(err);
}

let statusTimer = null;
function showStatus(ok, text) {
  let bar = document.getElementById("status-bar");
  if (!bar) {
    bar = el("div", { id: "status-bar", class: "status-bar" });
    document.body.appendChild(bar);
  }
  bar.className = `status-bar ${ok ? "ok" : "error"}`;
  bar.textContent = text;
  clearTimeout(statusTimer);
  statusTimer = setTimeout(() => (bar.className = "status-bar"), 4000);
}

// ---------------------------------------------------------------------------
// Sidebar / navigation
// ---------------------------------------------------------------------------

async function loadKindItems(kind) {
  state.itemsByKind[kind] = await API.items(kind);
}

// Which top-level sidebar kind-groups are collapsed. In-memory only (unlike the
// server-persisted last-view/autosave state) - resets on reload, same as any
// ordinary tree-view expand state.
const sidebarCollapsed = new Set();

function renderSidebar() {
  const tree = document.getElementById("sidebar-tree");
  clear(tree);
  tree.appendChild(
    el("div", { class: "sidebar-toolbar" }, [
      el(
        "button",
        {
          class: "secondary",
          type: "button",
          style: "font-size:11px;padding:3px 8px;margin-right:6px;",
          onclick: () => { sidebarCollapsed.clear(); renderSidebar(); },
        },
        "Expand all"
      ),
      el(
        "button",
        {
          class: "secondary",
          type: "button",
          style: "font-size:11px;padding:3px 8px;",
          onclick: () => { for (const meta of state.kinds) sidebarCollapsed.add(meta.kind); renderSidebar(); },
        },
        "Collapse all"
      ),
    ])
  );
  for (const meta of state.kinds) {
    const items = state.itemsByKind[meta.kind] || [];
    // Never render a group collapsed if it contains the current selection - the
    // selected item should always stay visible in the sidebar.
    const containsSelection = state.selection && state.selection.kind === meta.kind;
    const collapsed = sidebarCollapsed.has(meta.kind) && !containsSelection;

    const group = el("div", { class: "kind-group" });
    const itemsBox = el("div", { class: "kind-items", hidden: collapsed || null });
    const chevron = el("span", { style: "display:inline-block;width:12px;" }, collapsed ? "▸" : "▾");
    const header = el(
      "div",
      {
        class: "kind-group-header",
        onclick: () => {
          if (sidebarCollapsed.has(meta.kind)) sidebarCollapsed.delete(meta.kind);
          else sidebarCollapsed.add(meta.kind);
          renderSidebar();
        },
      },
      [
        el("span", {}, [chevron, meta.label]),
        meta.singleton ? null : el("button", { class: "kind-add", type: "button", title: `New ${meta.label}`, onclick: (e) => { e.stopPropagation(); newItem(meta.kind); } }, "+"),
      ]
    );
    group.appendChild(header);
    if (items.length === 0) {
      itemsBox.appendChild(el("div", { class: "kind-empty" }, meta.singleton ? "not created yet" : "none"));
      if (meta.singleton) {
        itemsBox.appendChild(el("button", { class: "row-add", type: "button", onclick: () => newItem(meta.kind) }, `+ Create ${meta.label.toLowerCase()}.yaml`));
      }
    }
    // Datasets are the one kind whose sequence is real content - the ItemGroupDef
    // order define.html is read top-to-bottom in (CLAUDE.md's study.yaml
    // dataset_order:) - so they're the only kind that gets reorder controls here.
    // Every other kind's document order is cosmetic (each object is independently
    // OID-referenced), so reordering there would just be UI for its own sake.
    const reorderable = meta.kind === "datasets";
    function moveDatasetItem(fromIdx, toIdx) {
      if (fromIdx === toIdx || fromIdx < 0 || fromIdx >= items.length || toIdx < 0 || toIdx >= items.length) return;
      const [moved] = items.splice(fromIdx, 1);
      items.splice(toIdx, 0, moved);
      API.putDatasetOrder(items.map((i) => i.name).filter(Boolean)).catch(() => {});
      renderSidebar();
    }
    let dragFromIdx = null;
    items.forEach((item, idx) => {
      const selected = state.selection && state.selection.kind === meta.kind && state.selection.key === item.key;
      const label = item.orphan ? [item.label, el("span", { class: "orphan-badge", title: "Nothing else references this" }, "unused")] : item.label;
      const button = el("button", { class: `kind-item${selected ? " selected" : ""}`, type: "button", onclick: () => selectItem(meta.kind, item.key) }, label);
      if (!reorderable) {
        itemsBox.appendChild(button);
        return;
      }
      const row = el("div", {
        class: "kind-item-row",
        ondragover: (e) => { e.preventDefault(); row.classList.add("drag-over"); },
        ondragleave: () => row.classList.remove("drag-over"),
        ondrop: (e) => {
          e.preventDefault();
          row.classList.remove("drag-over");
          if (dragFromIdx !== null) moveDatasetItem(dragFromIdx, idx);
          dragFromIdx = null;
        },
      });
      row.appendChild(el("span", { class: "drag-handle", draggable: "true", title: "Drag to reorder", ondragstart: (e) => { dragFromIdx = idx; e.dataTransfer.effectAllowed = "move"; }, ondragend: () => (dragFromIdx = null) }, "⠿"));
      row.appendChild(button);
      row.appendChild(
        el("span", { class: "kind-item-move" }, [
          el("button", { class: "row-move", type: "button", title: "Move up", disabled: idx === 0 ? "" : null, onclick: () => moveDatasetItem(idx, idx - 1) }, "▲"),
          el("button", { class: "row-move", type: "button", title: "Move down", disabled: idx === items.length - 1 ? "" : null, onclick: () => moveDatasetItem(idx, idx + 1) }, "▼"),
        ])
      );
      itemsBox.appendChild(row);
    });
    group.appendChild(itemsBox);
    tree.appendChild(group);
  }
}

// Cancel any pending autosave debounced against the *previous* selection - otherwise
// switching objects mid-debounce would save the new working copy under the old key,
// or vice versa.
function resetEditingState() {
  clearTimeout(autosaveTimer);
  state.dirty = false;
  state.pendingRename = false;
  updateDirtyIndicator();
}

async function selectItem(kind, key) {
  const editorEl = document.getElementById("editor");
  clear(editorEl);
  editorEl.appendChild(loadingBlock(`Loading ${key}…`));
  try {
    const { data, usages } = await API.get(kind, key);
    resetEditingState();
    state.selection = { kind, key };
    state.working = data;
    state.savedName = data && typeof data.name === "string" ? data.name : null;
    state.usages = usages || null;
    state.isNew = false;
    state.raw = false;
    renderSidebar();
    renderEditor();
    API.putEditorState({ kind, key }).catch(() => {});
  } catch (err) {
    showStatus(false, describeError(err));
    // Put the pane back the way it was - the previous object, or the empty state.
    if (state.selection) renderEditor();
    else renderEmptyState();
  }
}

const NEW_ITEM_SKELETONS = {
  study: { odm: { file_oid: "" }, study: { oid: "", name: "", protocol_name: "" }, metadata_version: { oid: "", name: "" } },
  standards: { standards: [] },
  documents: { documents: [] },
  datasets: { name: "", label: "", class: "", structure: "", variables: [] },
  codelists: { name: "", label: "", type: "text", terms: [] },
  methods: { name: "", type: "Computation" },
  comments: { description: "" },
  whereclauses: { conditions: [] },
  valuelists: { dataset: "", variable: "", entries: [] },
  analysis_results: { name: "", title: "", document: { ref: "" }, results: [] },
};

function newItem(kind) {
  if (kind === "datasets") return openNewDatasetDialog();
  if (kind === "codelists") return openNewCodelistDialog();
  newBlankItem(kind);
}

async function newBlankItem(kind, presetKey, presetPatch) {
  let key = presetKey || kind;
  if (!SINGLETON_KINDS[kind] && !presetKey) {
    const taken = (state.itemsByKind[kind] || []).map((i) => i.key);
    key = await uiPrompt(`File name for the new ${kind} entry (no .yaml, "/" for a subdirectory):`, "", {
      title: "New file",
      validate: (v) => (taken.includes(v) ? `${kind}/${v}.yaml already exists.` : null),
    });
    if (!key) return;
  }
  resetEditingState();
  state.selection = { kind, key };
  state.working = JSON.parse(JSON.stringify(NEW_ITEM_SKELETONS[kind] || {}));
  if (presetPatch) Object.assign(state.working, presetPatch);
  state.savedName = null;
  state.usages = null; // nothing can reference an object that doesn't exist on disk yet
  state.isNew = true;
  state.raw = false;
  renderSidebar();
  renderEditor();
}

// A standards.yaml entry with standards_file: set (CLAUDE.md §9.2) can scaffold a whole
// dataset (all standard variables of a domain / ADaM structure) or codelists straight
// from the CDISC CSV export. Both dialogs fall back to the plain blank-object path.

async function scaffoldStandardsByKind(fileKind) {
  try {
    return (await apiGet("/api/standards/scaffold/standards")).filter((s) => s.kind === fileKind);
  } catch {
    return [];
  }
}

function openNewDatasetDialog() {
  let close = () => {};
  const body = el("div", {});
  body.appendChild(
    el("div", { style: "margin-bottom:14px;" }, [
      el("button", { class: "secondary", type: "button", onclick: () => { close(); newBlankItem("datasets"); } }, "Blank dataset"),
    ])
  );
  const section = el("div", {});
  body.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "…or scaffold from a standard:"));
  body.appendChild(section);

  scaffoldStandardsByKind("ig").then((standards) => {
    clear(section);
    if (!standards.length) {
      section.appendChild(el("div", { class: "field-hint" }, "No standard has an IG CSV attached. Add one in Standards → Local CSV."));
      return;
    }
    const stdSelect = el("select", {}, [el("option", { value: "" }, "Select a standard…"), ...standards.map((s) => el("option", { value: s.name }, `${s.name} (${s.file})`))]);
    const unitSelect = el("select", { disabled: "" }, [el("option", { value: "" }, "…")]);
    const nameInput = el("input", { type: "text", placeholder: "Dataset name, e.g. AE or ADAE" });
    const keyInput = el("input", { type: "text", placeholder: "File name (optional - defaults from the name)" });
    const errorBox = el("div", {});
    const createBtn = el("button", { class: "primary", type: "button", disabled: "" }, "Create dataset");

    function refreshCreate() {
      createBtn.disabled = !(stdSelect.value && unitSelect.value && nameInput.value.trim());
    }
    stdSelect.onchange = async () => {
      unitSelect.innerHTML = "";
      unitSelect.appendChild(el("option", { value: "" }, "Loading…"));
      unitSelect.disabled = true;
      refreshCreate();
      if (!stdSelect.value) return;
      try {
        const { units } = await apiGet(`/api/standards/scaffold/units?standard=${encodeURIComponent(stdSelect.value)}`);
        unitSelect.innerHTML = "";
        unitSelect.appendChild(el("option", { value: "" }, "Select a dataset / structure…"));
        for (const u of units) unitSelect.appendChild(el("option", { value: u.unit }, `${u.unit} - ${u.variable_count} variables`));
        unitSelect.disabled = false;
      } catch (err) {
        unitSelect.innerHTML = "";
        unitSelect.appendChild(el("option", { value: "" }, "-"));
        errorBox.textContent = describeError(err);
      }
      refreshCreate();
    };
    unitSelect.onchange = () => { if (unitSelect.value && !nameInput.value.trim() && !/\s/.test(unitSelect.value)) nameInput.value = unitSelect.value; refreshCreate(); };
    nameInput.oninput = refreshCreate;
    createBtn.onclick = async () => {
      createBtn.disabled = true;
      clear(errorBox);
      try {
        const res = await apiSend("POST", "/api/standards/scaffold/dataset", {
          standard: stdSelect.value, unit: unitSelect.value, name: nameInput.value.trim(), key: keyInput.value.trim() || null,
        });
        close();
        await loadKindItems("datasets");
        renderSidebar();
        showStatus(true, `Created dataset ${res.key} with ${res.variable_count} variables - fill in label/structure, then review types.`);
        selectItem("datasets", res.key);
      } catch (err) {
        errorBox.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
        createBtn.disabled = false;
      }
    };

    section.appendChild(fieldRow("Standard", stdSelect));
    section.appendChild(fieldRow("Dataset / structure", unitSelect));
    section.appendChild(fieldRow("Dataset name", nameInput));
    section.appendChild(fieldRow("File name", keyInput));
    section.appendChild(errorBox);
    section.appendChild(el("div", { style: "display:flex;justify-content:flex-end;margin-top:12px;" }, [createBtn]));
  });

  close = openModal("New dataset", () => body);
}

// Start a blank codelist file, optionally pre-naming it (and deriving its file key from
// that name) - used both by the "Blank codelist" button and by the codelist picker's
// "create this name" path.
async function startNewBlankCodelist(name) {
  if (!(await confirmDiscard("You have unsaved changes that will be lost. Continue to the new codelist?"))) return;
  const clean = (name || "").trim();
  const slug = clean.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
  newBlankItem("codelists", slug || undefined, clean ? { name: clean } : undefined);
}

function openNewCodelistDialog(presetName) {
  let close = () => {};
  const body = el("div", {});
  body.appendChild(
    el("div", { style: "margin-bottom:14px;" }, [
      el("button", { class: "secondary", type: "button", onclick: () => { close(); startNewBlankCodelist(presetName); } }, "Blank codelist"),
    ])
  );

  const missingBox = el("div", { style: "margin-bottom:14px;" });
  body.appendChild(missingBox);
  apiGet("/api/standards/scaffold/missing-codelists").then((res) => {
    const resolvable = res.missing.filter((m) => m.standard);
    if (!resolvable.length) return;
    const btn = el("button", { class: "primary", type: "button" }, `Add ${resolvable.length} referenced-but-missing codelist${resolvable.length === 1 ? "" : "s"}`);
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        const r = await apiSend("POST", "/api/standards/scaffold/missing-codelists", {});
        close();
        await loadKindItems("codelists");
        renderSidebar();
        showStatus(true, `Created ${r.created.length} codelist${r.created.length === 1 ? "" : "s"}.`);
      } catch (err) {
        showStatus(false, describeError(err));
        btn.disabled = false;
      }
    };
    missingBox.appendChild(btn);
    const unresolved = res.missing.filter((m) => !m.standard).map((m) => m.ref);
    if (unresolved.length) missingBox.appendChild(el("div", { class: "field-hint" }, `Not in any attached CT file: ${unresolved.join(", ")}`));
  }).catch(() => {});

  const section = el("div", {});
  body.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "…or pick from a standard's CT:"));
  body.appendChild(section);

  scaffoldStandardsByKind("ct").then((standards) => {
    clear(section);
    if (!standards.length) {
      section.appendChild(el("div", { class: "field-hint" }, "No standard has a CT CSV attached. Add one in Standards → Local CSV."));
      return;
    }
    const stdSelect = el("select", {}, [el("option", { value: "" }, "Select a CT standard…"), ...standards.map((s) => el("option", { value: s.name }, s.name))]);
    const searchInput = el("input", { type: "text", placeholder: "Filter codelists by submission value or name…" });
    if (presetName) searchInput.value = presetName;
    const listBox = el("div", { style: "margin:8px 0;max-height:200px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;padding:8px 10px;" });
    const configBox = el("div", { style: "margin:8px 0;" });
    const createBtn = el("button", { class: "primary", type: "button", disabled: "" }, "Create codelists");
    const errorBox = el("div", {});
    // value -> { label, term_count, extensible, name, codes: Set|null (null = all), terms: [] | null }
    const selected = new Map();

    function refresh() {
      createBtn.disabled = selected.size === 0;
      createBtn.textContent = selected.size ? `Create ${selected.size} codelist${selected.size === 1 ? "" : "s"}` : "Create codelists";
    }

    function renderConfig() {
      clear(configBox);
      if (!selected.size) return;
      configBox.appendChild(el("div", { class: "field-hint", style: "margin-bottom:4px;" }, "Rename each codelist and/or keep only a subset of its terms (a subset is a sponsor codelist - tick “Non-standard” on it afterwards if your validator needs it):"));
      for (const [value, e] of selected) {
        const card = el("div", { class: "expr-block", style: "padding:8px 10px;" });
        card.appendChild(el("div", { class: "expr-block-header" }, [
          el("b", {}, value),
          el("button", { class: "row-remove", type: "button", onclick: () => { selected.delete(value); loadList(); renderConfig(); refresh(); } }, "✕"),
        ]));
        const nameInput = el("input", { type: "text", value: e.name, oninput: (ev) => (e.name = ev.target.value) });
        card.appendChild(fieldRow("Name", nameInput));

        const termsHost = el("div", {});
        card.appendChild(termsHost);
        const renderTerms = () => {
          clear(termsHost);
          if (e.terms === null) { termsHost.appendChild(el("div", { class: "field-hint" }, "Loading terms…")); return; }
          const total = e.terms.length;
          const kept = e.codes ? e.codes.size : total;
          termsHost.appendChild(el("div", { style: "display:flex;gap:8px;align-items:baseline;margin:4px 0;" }, [
            el("span", { class: "field-hint" }, `${kept} of ${total} terms`),
            el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:2px 6px;", onclick: () => { e.codes = null; renderTerms(); } }, "All"),
            el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:2px 6px;", onclick: () => { e.codes = new Set(); renderTerms(); } }, "None"),
          ]));
          const grid = el("div", { style: "max-height:150px;overflow-y:auto;border:1px solid var(--border);border-radius:4px;padding:6px 8px;" });
          for (const t of e.terms) {
            const on = !e.codes || e.codes.has(t.code);
            const cb = el("input", { type: "checkbox", onchange: (ev) => {
              if (!e.codes) e.codes = new Set(e.terms.map((x) => x.code));
              ev.target.checked ? e.codes.add(t.code) : e.codes.delete(t.code);
              if (e.codes.size === e.terms.length) e.codes = null;
              renderTerms();
            } });
            cb.checked = on;
            grid.appendChild(el("label", { style: "display:flex;gap:6px;font-size:12px;padding:1px 0;" }, [
              cb, el("span", { style: "font-family:var(--mono);" }, t.code),
              t.decode ? el("span", { style: "color:var(--text-dim);" }, `- ${t.decode}`) : null,
            ]));
          }
          termsHost.appendChild(grid);
        };
        renderTerms();
        if (e.terms === null) {
          apiGet(`/api/standards/scaffold/ct-codelist-terms?standard=${encodeURIComponent(stdSelect.value)}&value=${encodeURIComponent(value)}`)
            .then((d) => { e.terms = d.terms || []; renderTerms(); })
            .catch((err) => { e.terms = []; termsHost.textContent = describeError(err); });
        }
        configBox.appendChild(card);
      }
    }

    async function loadList() {
      clear(listBox);
      if (!stdSelect.value) { listBox.appendChild(el("div", { class: "field-hint" }, "Pick a CT standard first.")); return; }
      listBox.appendChild(el("div", { class: "field-hint" }, "Loading…"));
      try {
        const { codelists } = await apiGet(`/api/standards/scaffold/ct-codelists?standard=${encodeURIComponent(stdSelect.value)}&q=${encodeURIComponent(searchInput.value.trim())}`);
        clear(listBox);
        if (!codelists.length) { listBox.appendChild(el("div", { class: "field-hint" }, "No matches - keep typing to narrow it down.")); return; }
        for (const c of codelists) {
          const cb = el("input", { type: "checkbox", onchange: (ev) => {
            if (ev.target.checked) selected.set(c.value, { label: c.label, term_count: c.term_count, extensible: c.extensible, name: c.value, codes: null, terms: null });
            else selected.delete(c.value);
            renderConfig(); refresh();
          } });
          cb.checked = selected.has(c.value);
          listBox.appendChild(el("label", { style: "display:flex;align-items:baseline;gap:6px;padding:2px 0;font-size:13px;" }, [
            cb, el("b", {}, c.value),
            el("span", { style: "color:var(--text-dim);font-size:11px;" }, `- ${c.label} (${c.term_count} terms${c.extensible ? ", extensible" : ""})`),
          ]));
        }
      } catch (err) {
        clear(listBox);
        listBox.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
      }
    }
    stdSelect.onchange = () => { selected.clear(); renderConfig(); refresh(); loadList(); };
    let deb;
    searchInput.oninput = () => { clearTimeout(deb); deb = setTimeout(loadList, 250); };
    createBtn.onclick = async () => {
      createBtn.disabled = true;
      clear(errorBox);
      const items = [...selected].map(([value, e]) => {
        const it = { value, name: (e.name || "").trim() || value };
        if (e.codes) it.codes = [...e.codes];
        return it;
      });
      try {
        const r = await apiSend("POST", "/api/standards/scaffold/codelists", { standard: stdSelect.value, items });
        close();
        await loadKindItems("codelists");
        renderSidebar();
        const parts = [`Created ${r.created.length} codelist${r.created.length === 1 ? "" : "s"}.`];
        if (r.skipped.length) parts.push(`Skipped: ${r.skipped.map((s) => `${s.value} (${s.reason})`).join(", ")}.`);
        showStatus(true, parts.join(" "));
      } catch (err) {
        errorBox.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
        createBtn.disabled = false;
      }
    };

    section.appendChild(fieldRow("CT standard", stdSelect));
    section.appendChild(searchInput);
    section.appendChild(listBox);
    section.appendChild(configBox);
    section.appendChild(errorBox);
    section.appendChild(el("div", { style: "display:flex;justify-content:flex-end;margin-top:8px;" }, [createBtn]));
  });

  close = openModal("New codelist", () => body);
}

// Double-clicking a variable's Codelist / Method / Comment field opens this generic
// picker: a search box (pre-filled with whatever's already typed) over every object of
// that kind in the tree, matched case-insensitively; an empty box lists them all.
// Picking one writes its reference value into the field. If the box holds a value that
// no object has, an "add it" action confirms and then opens that kind's create flow
// pre-named - so a variable can point at an object that doesn't exist yet and be
// followed straight into creating it.
//
// Matching is two-tier: name/label/file-key matches show first (bold, from the
// already-loaded sidebar list, so they're instant); then a debounced call to
// /api/kinds/{kind}/search adds objects the query only turned up *inside* the file
// (searching "male" finds the SEX codelist via its term) - those render italic with a
// snippet of the field that matched.
//
// `cfg`: {
//   kind, title, findLabel, placeholder, emptyText,
//   refValue(item) -> the string written into the field (a codelist's name; a
//     method/comment file key, since those resolve by path),
//   matchText(item) -> the haystack the query is tested against for the instant tier,
//   createLabel(raw), createConfirm  -> the "not found, create it" affordance,
//   onCreate(raw)  -> opens the create flow,
// }
function openRefPicker(cfg, currentText, setValue) {
  let close = () => {};
  const all = state.itemsByKind[cfg.kind] || [];
  let contentHits = []; // [{key, name, label, snippet}] from the last server search
  let contentHitsFor = null; // the query string contentHits belongs to

  const search = el("input", { type: "text", placeholder: cfg.placeholder });
  search.value = (currentText || "").trim();
  const listBox = el("div", { style: "margin:8px 0;max-height:300px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;" });
  const footer = el("div", { style: "margin-top:8px;" });

  const exactMatch = (raw) => {
    const lc = raw.trim().toLowerCase();
    return all.find((i) => cfg.refValue(i).toLowerCase() === lc);
  };

  function row(val, label, { italic, snippet } = {}) {
    return el(
      "button",
      {
        type: "button",
        style: `display:block;width:100%;text-align:left;border:none;background:none;padding:6px 10px;cursor:pointer;font-size:13px;border-bottom:1px solid var(--border);${italic ? "font-style:italic;" : ""}`,
        onclick: () => { setValue(val); close(); },
      },
      [
        el("b", { style: italic ? "font-weight:600;" : "" }, val),
        label && label !== val ? el("span", { style: "color:var(--text-dim);font-style:normal;" }, `  -  ${label}`) : null,
        snippet ? el("div", { class: "field-hint", style: "font-style:normal;margin-top:1px;" }, `matched: ${snippet}`) : null,
      ]
    );
  }

  function render() {
    const raw = search.value.trim();
    const q = raw.toLowerCase();
    clear(listBox);
    const nameMatches = q ? all.filter((i) => cfg.matchText(i).toLowerCase().includes(q)) : all.slice();
    const nameKeys = new Set(nameMatches.map((i) => i.key));
    const extras = contentHitsFor === raw ? contentHits.filter((h) => !nameKeys.has(h.key)) : [];

    if (!nameMatches.length && !extras.length) {
      listBox.appendChild(el("div", { class: "field-hint", style: "padding:10px;" }, all.length ? "No matches." : cfg.emptyText));
    }
    for (const i of nameMatches) listBox.appendChild(row(cfg.refValue(i), i.label));
    for (const h of extras) listBox.appendChild(row(cfg.refValue(h), h.label, { italic: true, snippet: h.snippet }));

    clear(footer);
    if (raw && !exactMatch(raw)) {
      footer.appendChild(
        el(
          "button",
          {
            class: "primary",
            type: "button",
            onclick: async () => {
              close();
              if (await uiConfirm(`"${raw}" ${cfg.createConfirm}`, { title: "Create", okLabel: "Create" })) {
                setValue(raw);
                cfg.onCreate(raw);
              }
            },
          },
          cfg.createLabel(raw)
        )
      );
    }
  }

  let deb = null;
  function scheduleContentSearch() {
    clearTimeout(deb);
    const raw = search.value.trim();
    if (!raw || raw === contentHitsFor) return;
    deb = setTimeout(async () => {
      try {
        const hits = await apiGet(`/api/kinds/${cfg.kind}/search?q=${encodeURIComponent(raw)}`);
        contentHits = hits.filter((h) => h.match === "content");
        contentHitsFor = raw;
        if (search.value.trim() === raw) render();
      } catch {
        /* keep the instant name-match list */
      }
    }, 220);
  }

  search.addEventListener("input", () => { render(); scheduleContentSearch(); });
  const body = el("div", {}, [fieldRow(cfg.findLabel, search), listBox, footer]);
  render();
  scheduleContentSearch();
  close = openModal(cfg.title, () => body);
  setTimeout(() => search.focus(), 0);
}

// Start a blank one-file-per-object entry (method/comment), keyed by the path the user
// typed in the picker (which is exactly how the reference resolves - CLAUDE.md §3).
async function startNewBlankRef(kind, key) {
  if (!(await confirmDiscard(`You have unsaved changes that will be lost. Continue to the new ${kind.replace(/s$/, "")}?`))) return;
  const clean = (key || "").trim().replace(/^\/+|\/+$/g, "");
  newBlankItem(kind, clean || undefined);
}

function openCodelistPicker(currentText, setValue) {
  openRefPicker(
    {
      kind: "codelists",
      title: "Choose codelist",
      findLabel: "Find or create a codelist",
      placeholder: "Search codelists, or type a new name…",
      emptyText: "This tree has no codelists yet.",
      refValue: (c) => c.name || c.key,
      matchText: (c) => `${c.name || ""} ${c.label || ""} ${c.key}`,
      createLabel: (raw) => `＋ Add "${raw}" as a new codelist`,
      createConfirm: "isn't an existing codelist. Add it now?",
      onCreate: (raw) => openNewCodelistDialog(raw),
    },
    currentText,
    setValue
  );
}

function openMethodPicker(currentText, setValue) {
  openRefPicker(
    {
      kind: "methods",
      title: "Choose method",
      findLabel: "Find or create a method",
      placeholder: "Search methods, or type a new path (e.g. adsl/trtsdt)…",
      emptyText: "This tree has no methods yet.",
      refValue: (m) => m.key,
      matchText: (m) => `${m.key} ${m.label || ""} ${m.name || ""}`,
      createLabel: (raw) => `＋ Add "${raw}" as a new method`,
      createConfirm: "isn't an existing method. Add it now?",
      onCreate: (raw) => startNewBlankRef("methods", raw),
    },
    currentText,
    setValue
  );
}

function openCommentPicker(currentText, setValue) {
  openRefPicker(
    {
      kind: "comments",
      title: "Choose comment",
      findLabel: "Find or create a comment",
      placeholder: "Search comments, or type a new path (e.g. adsl__usubjid)…",
      emptyText: "This tree has no comments yet.",
      refValue: (c) => c.key,
      matchText: (c) => `${c.key} ${c.label || ""}`,
      createLabel: (raw) => `＋ Add "${raw}" as a new comment`,
      createConfirm: "isn't an existing comment. Add it now?",
      onCreate: (raw) => startNewBlankRef("comments", raw),
    },
    currentText,
    setValue
  );
}

function openWhereClausePicker(currentText, setValue) {
  openRefPicker(
    {
      kind: "whereclauses",
      title: "Choose where clause",
      findLabel: "Find or create a where clause",
      placeholder: "Search where clauses, or type a new path (e.g. alt-week4)…",
      emptyText: "This tree has no named where clauses yet.",
      refValue: (w) => w.key,
      matchText: (w) => `${w.key} ${w.label || ""}`,
      createLabel: (raw) => `＋ Add "${raw}" as a new where clause`,
      createConfirm: "isn't an existing where clause. Add it now?",
      onCreate: (raw) => startNewBlankRef("whereclauses", raw),
    },
    currentText,
    setValue
  );
}

// ---------------------------------------------------------------------------
// Rename / duplicate
// ---------------------------------------------------------------------------

// Pending edits go to disk first: a rename works on the saved files (server-side
// rename.py rewrites every reference across the tree), so an unsaved edit would be lost
// when the object reloads. Returns false when the save didn't go through.
async function saveBeforeTreeOperation() {
  if (!state.dirty) return true;
  if (!currentSave) return false;
  if (!(await currentSave({ keepName: true }))) {
    showStatus(false, "Save failed - fix the errors before renaming.");
    return false;
  }
  return true;
}

async function reloadAfterTreeOperation(kind, key) {
  for (const meta of state.kinds) await loadKindItems(meta.kind);
  await Promise.all([refreshRefsCache(), refreshDocumentsCache()]);
  await selectItem(kind, key);
}

function describeUpdated(updated) {
  const others = (updated || []).filter((u) => !(u.kind === state.selection.kind && u.key === state.selection.key));
  const n = others.reduce((a, u) => a + u.count, 0);
  return n ? ` - ${n} reference(s) updated in ${others.length} other file(s)` : " - nothing else referenced it";
}

// The object's identity is its name: (datasets, codelists) or its file path (methods,
// comments, where clauses - references use the path; analysis results and value lists
// aren't referenced by path, so for them it's just the file name). Either way every
// reference to it is rewritten so the tree still builds.
// The file name follows the name when it was derived from it (adsl.yaml for ADSL, NY.yaml
// for NY): returns the new file name, or null when it doesn't follow.
function followingKey(key, oldName, newName) {
  if (!oldName || ![oldName, oldName.toLowerCase()].includes(key)) return null;
  return key === oldName ? newName : newName.toLowerCase();
}

function openRenameDialog() {
  const { kind, key } = state.selection;
  const byName = NAME_KINDS.has(kind);
  // The name on disk is what references use; a Name edited but not yet saved is the
  // proposed new one.
  const oldName = state.savedName ?? (state.working.name || "");
  const follows = byName && followingKey(key, oldName, oldName) !== null;
  const nUsers = state.usages ? state.usages.used_by.length : 0;
  openModal(`Rename ${key}`, (close) => {
    const nameInput = el("input", { type: "text" });
    nameInput.value = state.working.name || oldName;
    const keyInput = el("input", { type: "text" });
    keyInput.value = follows ? followingKey(key, oldName, nameInput.value.trim()) || key : key;
    if (follows) nameInput.addEventListener("input", () => (keyInput.value = followingKey(key, oldName, nameInput.value.trim())));
    const err = el("div", { class: "error-list", hidden: true });
    const go = el("button", { class: "primary", type: "button" }, "Rename");
    go.onclick = async () => {
      if (!(await saveBeforeTreeOperation())) return;
      const body = { new_key: keyInput.value.trim() };
      if (byName) body.new_name = nameInput.value.trim();
      go.disabled = true;
      try {
        const r = await API.rename(kind, key, body);
        resetEditingState();
        close();
        await reloadAfterTreeOperation(kind, r.key);
        showStatus(true, `Renamed${describeUpdated(r.updated)}.`);
      } catch (e) {
        go.disabled = false;
        err.hidden = false;
        err.textContent = describeError(e);
      }
    };
    const pathHint = {
      methods: "References (method:) use this path, e.g. adsl/trtsdt.",
      comments: "References (comment:, join_comment:) use this path, e.g. adsl__usubjid.",
      whereclauses: "References (where:) use this path, e.g. alt-week4.",
    }[kind] || "\"/\" makes a subdirectory.";
    return el("div", {}, [
      el("div", { class: "field-hint", style: "margin-bottom:10px;" },
        nUsers ? `${nUsers} object(s) reference this - their references are updated to match.` : "Nothing references this yet."),
      byName ? fieldRow("Name", nameInput, kind === "datasets" ? "The dataset name - DATASET.VARIABLE references, value lists, analysis results and dataset_order follow it. Its OIDs change with it." : "The codelist name - every codelist: reference follows it. Its OID changes with it.") : null,
      fieldRow("File", keyInput, `${kind}/<file>.yaml. ${pathHint}`),
      err,
      el("div", { style: "display:flex;gap:8px;margin-top:12px;" }, [go, el("button", { class: "secondary", type: "button", onclick: close }, "Cancel")]),
    ]);
  });
}

// Every oid: override in a copied object would collide with the original's, so they're
// dropped. A {oid: ...} *reference* (a mapping holding only oid:) points elsewhere and stays.
function stripOidOverrides(value) {
  if (Array.isArray(value)) return value.map(stripOidOverrides);
  if (value && typeof value === "object") {
    const keys = Object.keys(value);
    if (keys.length === 1 && keys[0] === "oid") return value;
    const out = {};
    for (const [k, v] of Object.entries(value)) if (k !== "oid") out[k] = stripOidOverrides(v);
    return out;
  }
  return value;
}

// A new, unsaved object pre-filled from the open one. Datasets and codelists need a new
// name (references resolve by it); a value list needs a different dataset/variable.
async function duplicateObject() {
  const { kind, key } = state.selection;
  const copy = stripOidOverrides(JSON.parse(JSON.stringify(state.working)));
  const existing = (state.itemsByKind[kind] || []).map((i) => i.key);
  if (kind === "datasets" || kind === "codelists") {
    const taken = (state.itemsByKind[kind] || []).map((i) => i.name).filter(Boolean);
    const name = await promptUniqueValue(`Name for the copy of ${copy.name}:`, `${copy.name}2`, taken, "Duplicate");
    if (name == null) return;
    copy.name = name;
  }
  if (kind === "valuelists") {
    const variable = await uiPrompt(`The copy describes which variable of ${copy.dataset}?`, copy.variable, { title: "Duplicate" });
    if (!variable) return;
    copy.variable = variable;
  }
  const suggested = kind === "datasets" || kind === "codelists" ? copy.name.toLowerCase() : `${key}-copy`;
  const newKey = await promptUniqueValue("File name for the copy (no .yaml):", suggested, existing, "Duplicate");
  if (newKey == null) return;
  if (!(await confirmDiscard("You have unsaved changes to this object that will be lost. Continue?"))) return;
  newBlankItem(kind, newKey, copy);
}

// "Rename everywhere" for one dataset variable: the server renames it and rewrites
// DATASET.VARIABLE refs, keys:, value lists, ARM variables: and Predecessor origins.
async function renameVariableEverywhere(item) {
  if (state.isNew) return showStatus(false, "Save the dataset first.");
  if (!(await saveBeforeTreeOperation())) return;
  const oldName = item.name;
  const taken = (state.working.variables || []).map((v) => v.name).filter((n) => n && n !== oldName);
  const newName = await promptUniqueValue(`Rename ${oldName} - and every reference to ${state.working.name}.${oldName} - to:`, oldName, taken, "Rename variable");
  if (newName == null || newName === oldName) return;
  const { key } = state.selection;
  try {
    const r = await API.renameVariable(key, oldName, newName);
    await reloadAfterTreeOperation("datasets", key);
    showStatus(true, `Renamed ${oldName} to ${newName}${describeUpdated(r.updated)}.`);
  } catch (e) {
    showStatus(false, describeError(e));
  }
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

async function applyTreeIdentity() {
  // The only way to tell two `define edit` tabs on different studies apart - both the
  // browser tab title and the in-page sidebar header otherwise just say "define edit".
  // Best-effort throughout: an old server without /api/info, or a study.yaml that
  // hasn't been filled in yet, just falls back to the generic title rather than erroring.
  let source = null;
  try {
    source = (await API.info()).source;
  } catch {
    /* no-op */
  }
  let studyName = null;
  let protocolName = null;
  try {
    const study = await API.get("study", "study");
    const s = study.data && study.data.study;
    studyName = s && s.name;
    protocolName = s && s.protocol_name;
  } catch {
    /* no-op */
  }

  const label = [studyName, protocolName].filter(Boolean).join(" - ");
  document.title = label ? `${label} - define edit` : "define edit";

  const header = document.getElementById("sidebar-header");
  if (!header) return;
  clear(header);
  header.appendChild(el("div", { class: "sidebar-header-title" }, label || "define edit"));
  if (source) {
    header.appendChild(el("div", { class: "sidebar-header-path", title: source }, source));
  }
}

// Plain links, not fetch()-driven buttons: /api/render/xml and /api/render/html each
// return the whole rendered document directly (Content-Type: application/xml or
// text/html), so target="_blank" is the entire implementation - the browser's own tab
// renders or downloads it, right-click/middle-click "open in new tab" both work for
// free, and a build failure (LinkError -> 422) shows up as the browser's own error
// page in that tab rather than needing to be caught and displayed here.
function renderSidebarActions() {
  const box = document.getElementById("sidebar-actions");
  if (!box) return;
  clear(box);
  box.appendChild(el("a", { class: "sidebar-action-link", href: "/api/render/xml", target: "_blank", title: "Build define.xml from the current tree and open it" }, "View define.xml"));
  const htmlLink = el("a", { class: "sidebar-action-link", href: "/api/render/html", target: "_blank", title: "Build define.xml and render define.html from it" }, "View define.html");
  box.appendChild(htmlLink);
  box.appendChild(el("a", {
    class: "sidebar-action-link", href: "#",
    title: "Lint the tree, build define.xml and validate it against the Define-XML 2.1 schema",
    onclick: (e) => { e.preventDefault(); openCheckPanel(); },
  }, "Check define.xml"));

  // The stylesheet picker only appears when defineyaml/stylesheets/ holds more than
  // one *.xsl (a house variant dropped in beside the bundled one). Fetched after the
  // links are already up, so a slow/failed call just leaves the plain "View
  // define.html" link pointing at the default stylesheet.
  apiGet("/api/render/stylesheets")
    .then((sheets) => {
      if (!Array.isArray(sheets) || sheets.length < 2) return;
      const sel = el("select", {
        class: "sidebar-action-select",
        title: "Which XSLT stylesheet renders define.html",
        onchange: () => {
          htmlLink.href = `/api/render/html?stylesheet=${encodeURIComponent(sel.value)}`;
        },
      }, sheets.map((s) => el("option", { value: s.name }, `${s.label}${s.default ? " - default" : ""}`)));
      const initial = (sheets.find((s) => s.default) || sheets[0]).name;
      sel.value = initial;
      htmlLink.href = `/api/render/html?stylesheet=${encodeURIComponent(initial)}`;
      htmlLink.after(sel);
    })
    .catch(() => {});
  // A separate window, not a tab in this one: CT / standards lookup is independent of
  // any one define/ tree (NCI EVS downloads and the local standards folder are global,
  // per-machine), and a statistician plausibly wants it open alongside more than one
  // `define edit` window.
  box.appendChild(
    el(
      "a",
      { class: "sidebar-action-link", href: "/cdisc-viewer", target: "cdisc-standards-viewer", title: "Browse Controlled Terminology (NCI EVS) and a local folder of CDISC standards CSVs" },
      "Standards Viewer"
    )
  );

  // Switch to a different define tree without restarting the server - the launcher
  // (renderSetup) opens over the editor; picking a tree reloads onto it.
  box.appendChild(
    el(
      "a",
      {
        class: "sidebar-action-link",
        href: "#",
        title: "Open a different define tree, or create one",
        onclick: async (e) => {
          e.preventDefault();
          if (!(await confirmDiscard("Leave this tree? Unsaved changes will be lost."))) return;
          clearTimeout(autosaveTimer);
          state.dirty = false;
          currentSave = null;
          renderSetup();
        },
      },
      "Open another tree",
    ),
  );
}

// "Check define.xml": GET /api/check - lint findings, the build, then XSD validation of
// the built document. Saved files only, so unsaved edits are saved (or flagged) first.
async function openCheckPanel() {
  if (state.dirty && currentSave) await currentSave();
  const body = el("div", {}, [loadingBlock("Building and validating…")]);
  const close = openModal("Check define.xml", () => body);
  let r;
  try {
    r = await apiGet("/api/check");
  } catch (err) {
    clear(body);
    body.appendChild(el("div", { class: "error-list" }, describeError(err)));
    return;
  }
  clear(body);
  const go = (kind, key) => async () => {
    if (!(await confirmDiscard())) return;
    close();
    await selectItem(kind, key);
  };
  const errors = r.findings.filter((f) => f.severity === "error");
  const xsdErrors = r.xsd || [];
  let verdict;
  if (r.build_error) verdict = ["error", "define.xml can't be built - fix the error below first."];
  else if (!r.xsd_available) verdict = ["warn", "define.xml builds, but schema validation didn't run: the Define-XML schemas weren't found (set DEFINEYAML_SCHEMA_DIR to the define-xml/schema folder)."];
  else if (xsdErrors.length) verdict = ["error", `define.xml builds but is not schema-valid: ${xsdErrors.length} error(s).`];
  else verdict = ["ok", "define.xml builds and is valid against the Define-XML 2.1 / ARM 1.0 schema."];
  body.appendChild(el("div", { class: `check-verdict ${verdict[0]}` }, verdict[1]));
  if (verdict[0] === "ok" && errors.length) body.appendChild(el("div", { class: "field-hint" }, "Lint still reports errors below - rules the schema can't express."));

  const section = (title, rows) => {
    if (!rows.length) return;
    body.appendChild(el("h4", { class: "sub-heading" }, `${title} (${rows.length})`));
    body.appendChild(el("div", { class: "check-list" }, rows));
  };
  if (r.build_error) section("Build", [el("div", { class: "check-row error" }, r.build_error)]);
  section("Schema (XSD)", xsdErrors.map((e) => el("div", { class: "check-row error" }, [
    el("div", {}, e.message.replace(/\{https?:[^}]*\}/g, "")),
    el("div", { class: "field-hint" }, `${e.context ? e.context + " · " : ""}define.xml line ${e.line}`),
  ])));
  const order = { error: 0, warning: 1, info: 2 };
  const findings = [...r.findings].sort((a, b) => order[a.severity] - order[b.severity]);
  section("Lint", findings.map((f) => el("div", { class: `check-row ${f.severity}` }, [
    el("div", {}, [el("b", {}, `${f.severity} · ${f.rule}`), "  ", f.message]),
    f.kind ? el("a", { href: "#", class: "field-hint", onclick: (e) => { e.preventDefault(); go(f.kind, f.key)(); } }, `open ${f.kind}/${f.key}`) : null,
  ])));
  body.appendChild(el("div", { style: "margin-top:10px;display:flex;gap:8px;" }, [
    el("button", { class: "secondary", type: "button", onclick: () => { close(); openCheckPanel(); } }, "Re-check"),
    el("button", { class: "secondary", type: "button", onclick: () => window.open("/api/render/xml", "_blank") }, "View define.xml"),
  ]));
}

async function boot() {
  // First run (bare `define`, no remembered tree): the server is up but has no tree -
  // show the folder picker instead of the editor, then this page reloads once a tree
  // is chosen.
  let setup = { needs_setup: false };
  try {
    setup = await API.setupStatus();
  } catch {
    /* old server without the route - assume a tree is open */
  }
  if (setup.needs_setup) {
    await renderSetup();
    return;
  }

  await applyTreeIdentity();
  try {
    Object.assign(ENUMS, await apiGet("/api/schema/enums"));
  } catch {
    /* older server - enum selects fall back to showing the current value only */
  }
  await Promise.all([refreshStandardsCache(), refreshDocumentsCache(), refreshRefsCache()]);
  renderSidebarActions();
  state.kinds = await API.kinds();
  for (const meta of state.kinds) {
    await loadKindItems(meta.kind);
  }
  renderSidebar();

  // Restore autosave preference and the last-opened object, per source tree
  // (server.py's /api/state, persisted to ~/.config/defineyaml/editor-state.json -
  // see webui/state.py). Best-effort: a missing/unreadable object just leaves the
  // editor on the empty state, same as a fresh install.
  try {
    const saved = await API.getEditorState();
    state.autosave = !!saved.autosave;
    Object.assign(listViewState, saved.list_views || {});
    if (saved.kind && saved.key) {
      const items = state.itemsByKind[saved.kind] || [];
      if (items.some((i) => i.key === saved.key)) {
        await selectItem(saved.kind, saved.key);
      }
    }
  } catch {
    // no saved state yet - nothing to restore
  }
  if (!state.selection) renderEmptyState();
}

boot().catch((err) => {
  showStatus(false, describeError(err));
  renderEmptyState("Couldn't load this tree - check the server, then reload.");
});
