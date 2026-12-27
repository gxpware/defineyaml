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
// Submission content in its own right: nothing has to reference these, so "unused" (and
// an empty "Used by") means nothing for them.
const TOP_LEVEL_KINDS = new Set(["datasets", "analysis_results"]);
// Kinds whose references resolve by `name:` (the rest by file path) - a Name edit is a rename.
const NAME_KINDS = new Set(["datasets", "codelists"]);

const state = {
  kinds: [],
  itemsByKind: {},
  selection: null, // {kind, key}
  working: null,
  loaded: null, // the object as last read from / written to disk (pruneNulls' baseline)
  usages: null, // {used_by: [{kind,key,label,field}], orphan} for the current selection
  raw: false,
  autosave: false,
  dirty: false,
  edits: 0, // counts them, so a save knows whether more came while it ran
  seen: "", // the version of the object on disk that `working` started from ("" = none)
};

// Set by renderEditor() to its doSave() closure, so field widgets (which don't have
// access to that closure) can trigger a save via notifyDirty() when autosave is on.
let currentSave = null;
let autosaveTimer = null;
let savesRunning = Promise.resolve(); // the last save asked for
const AUTOSAVE_DEBOUNCE_MS = 900;
// What the page calls the modifier key; the shortcuts themselves take either.
const CTRL = /Mac|iPhone|iPad/.test(navigator.platform) ? "Cmd" : "Ctrl";

function notifyDirty() {
  state.dirty = true;
  state.edits++;
  updateDirtyIndicator();
  if (!state.autosave || !currentSave) return;
  clearTimeout(autosaveTimer);
  autosaveTimer = setTimeout(() => currentSave({ keepName: true, autosave: true }), AUTOSAVE_DEBOUNCE_MS);
}

function updateDirtyIndicator() {
  const el = document.getElementById("dirty-indicator");
  if (state.dirty !== helperDirty) scheduleHelpers();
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
  // These rewrite files and then reload the open object: nothing typed meanwhile (a
  // commit to a server takes seconds) could survive that.
  const pane = method === "POST" && /^\/api\/(kinds|codelist-links)\//.test(url) ? document.getElementById("editor") : null;
  if (pane) pane.inert = true;
  requestStarted();
  try {
    const r = await fetch(url, {
      method,
      headers: data !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: data !== undefined ? JSON.stringify(data) : undefined,
    });
    const body = await r.json();
    if (!r.ok) throw { status: r.status, body };
    // Everything sent this way except editor preferences and opening a tree writes files.
    // /api/vcs/ reports its own writes (versioning.js).
    if (url !== "/api/state" && url !== "/api/preferences" && !url.startsWith("/api/setup/") && !url.startsWith("/api/vcs/")) {
      markCheckStale();
      vcsAfterWrite(url, r.headers.get("X-Vcs"));
    }
    return body;
  } finally {
    if (pane) pane.inert = false;
    requestFinished();
  }
}

// A centered spinner + label, for a pane whose content is still being fetched.
function loadingBlock(text) {
  return el("div", { class: "loading-block" }, [el("span", { class: "spinner" }), text || "Loading…"]);
}

// "?a=1" from the defined entries of `params`.
function query(params) {
  const given = Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== null && v !== false);
  return given.length ? `?${new URLSearchParams(given)}` : "";
}

const API = {
  info: () => apiGet("/api/info"),
  kinds: () => apiGet("/api/kinds"),
  items: (kind) => apiGet(`/api/kinds/${kind}/items`),
  get: (kind, key) => apiGet(`/api/kinds/${kind}/items/${encodeKey(key)}`),
  save: (kind, key, data, params) => apiSend("PUT", `/api/kinds/${kind}/items/${encodeKey(key)}${query(params)}`, data),
  remove: (kind, key, params) => apiSend("DELETE", `/api/kinds/${kind}/items/${encodeKey(key)}${query(params)}`),
  rename: (kind, key, body) => apiSend("POST", `/api/kinds/${kind}/items/${encodeKey(key)}/rename`, body),
  renameVariable: (key, oldName, newName) => apiSend("POST", `/api/kinds/datasets/items/${encodeKey(key)}/rename-variable`, { old: oldName, new: newName }),
  renameValue: (key, oldName, newName) => apiSend("POST", `/api/kinds/valuelists/items/${encodeKey(key)}/rename-value`, { old: oldName, new: newName }),
  renameEntry: (kind, oldName, newName) => apiSend("POST", `/api/kinds/${kind}/rename-entry`, { old: oldName, new: newName }),
  refs: () => apiGet("/api/refs"),
  getEditorState: () => apiGet("/api/state"),
  putEditorState: (data) => apiSend("PUT", "/api/state", data),
  getPreferences: () => apiGet("/api/preferences"),
  putPreferences: (data) => apiSend("PUT", "/api/preferences", data),
  stylesheets: () => apiGet("/api/render/stylesheets"),
  manual: (plain) => apiGet(`/api/manual${plain ? "?plain=1" : ""}`),
  putDatasetOrder: (order) => apiSend("PUT", "/api/datasets/order", { order }),
  setupStatus: () => apiGet("/api/setup/status"),
  setupRecent: () => apiGet("/api/setup/recent"),
  setupBrowse: (path) => apiGet(`/api/setup/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`),
  setupOpen: (path) => apiSend("POST", "/api/setup/open", { path }),
  setupInit: (body) => apiSend("POST", "/api/setup/init", body),
  setupImport: (params, file) => apiUpload(`/api/setup/import?${new URLSearchParams(params)}`, file),
};

// POST a File as the raw request body (no multipart: the server reads it as bytes).
async function apiUpload(url, file) {
  requestStarted();
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/xml" }, body: file });
    const body = await r.json();
    if (!r.ok) throw { status: r.status, body };
    return body;
  } finally {
    requestFinished();
  }
}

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
