// Standards window - opened from the editor sidebar, independent of the editor's app/*.js
// (it never touches the define/ tree's objects). Two tabs:
//   ct     - NCI EVS Controlled Terminology (defineyaml_editor/cdisc/nci_evs.py)
//   folder - the tree's local folder of CDISC CSV exports (local_standards.py / csv_db.py)
// Location lives in the hash - #ct/STD/VERSION/OID or #folder/PATH - so a reload or a
// shared link returns to the same view.

function el(tag, props, children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v);
  }
  for (const c of [].concat(children ?? [])) {
    if (c === null || c === undefined || c === false) continue;
    e.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
  }
  return e;
}

function fill(node, ...children) {
  node.replaceChildren(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
}

const note = (text, cls = "sv-note") => el("div", { class: cls }, text);
const errorNote = (err) => {
  const d = document.createElement("div");
  d.className = "sv-note sv-error";
  d.textContent = String(err?.message || err);
  return d;
};

async function request(method, url, data) {
  const opts = { method };
  if (data !== undefined) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(data);
  }
  const r = await fetch(url, opts);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${r.status}`);
  return body;
}

const q = encodeURIComponent;
const API = {
  ctStandards: () => request("GET", "/api/cdisc/nci-evs/standards"),
  ctVersions: (s, force) => request("GET", `/api/cdisc/nci-evs/${s}/versions?force=${!!force}`),
  ctDownload: (s, v) => request("POST", `/api/cdisc/nci-evs/${s}/download?version=${q(v)}`),
  ctCodelists: (s, v) => request("GET", `/api/cdisc/nci-evs/${s}/codelists?version=${q(v)}`),
  ctTerms: (s, v, oid) => request("GET", `/api/cdisc/nci-evs/${s}/codelists/${q(oid)}?version=${q(v)}`),
  ctSave: (s, v) => request("POST", `/api/cdisc/nci-evs/${s}/save-to-folder?version=${q(v)}`),
  folderConfig: () => request("GET", "/api/standards/config"),
  setFolder: (folder) => request("PUT", "/api/standards/config", { folder }),
  createFolder: () => request("POST", "/api/standards/config/create-folder"),
  files: () => request("GET", "/api/standards/files"),
  file: (path, filter, limit, offset) =>
    request("GET", `/api/standards/file?path=${q(path)}&q=${q(filter || "")}&limit=${limit}&offset=${offset}`),
  search: (text, limit) => request("GET", `/api/standards/search?q=${q(text)}&limit=${limit}`),
};

function formatBytes(n) {
  if (!n && n !== 0) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function debounce(fn, ms) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}

function filterInput(placeholder, onInput, value = "") {
  const input = el("input", { type: "search", class: "sv-filter", placeholder, value });
  input.addEventListener("input", () => onInput(input.value));
  return input;
}

// A plain data table. Cells clamp to 3 lines; clicking a row expands it. `dropEmpty`
// hides columns blank in every row (CDISC CSVs carry many). `wrap` gives it its own
// horizontal scroller (search hits); otherwise the pane scrolls it, so the header stays sticky.
function rowsTable(rows, { columns, dropEmpty = false, wrap = false } = {}) {
  let cols = columns || Object.keys(rows[0] || {});
  if (dropEmpty) cols = cols.filter((c) => rows.some((r) => (r[c] ?? "") !== ""));
  const table = el("table", { class: "sv-table" }, [
    el("thead", {}, [el("tr", {}, cols.map((c) => el("th", {}, c)))]),
    el("tbody", {}, rows.map((r) => el("tr", {}, cols.map((c) => el("td", {}, el("div", { class: "sv-cell" }, r[c] ?? "")))))),
  ]);
  table.addEventListener("click", (e) => {
    if (!getSelection().isCollapsed) return; // selecting text, not expanding
    e.target.closest("tbody tr")?.classList.toggle("sv-open");
  });
  return wrap ? el("div", { class: "sv-table-wrap" }, table) : table;
}

const shared = { folder: null }; // folder config, shared by both tabs (CT "Save to folder")

// --- routing -----------------------------------------------------------------------

function parseHash() {
  const [tab, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  return { tab: tab === "folder" ? "folder" : "ct", rest: rest.map(decodeURIComponent) };
}

function setHash(parts) {
  const h = "#" + parts.filter(Boolean).map(q).join("/");
  if (location.hash !== h) history.replaceState(null, "", h);
}

const loadedTabs = new Set();

function showTab(tab, rest = []) {
  for (const b of document.querySelectorAll(".sv-tabs button")) b.setAttribute("aria-selected", String(b.dataset.tab === tab));
  for (const name of ["ct", "folder"]) document.getElementById(`tab-${name}`).hidden = name !== tab;
  if (!loadedTabs.has(tab)) {
    loadedTabs.add(tab);
    (tab === "ct" ? CT.init(rest) : Folder.init(rest)).catch((err) => console.error(err));
  } else {
    (tab === "ct" ? CT : Folder).syncHash();
  }
}

// --- Controlled Terminology tab ----------------------------------------------------

const CT = {
  standards: [], // [{standard, downloaded: [version...]}]
  remote: {}, // standard -> [{version, size, downloaded}] once listed
  standard: null,
  version: null,
  codelists: [],
  oid: null,
  listFilter: "",
  termsCache: new Map(), // `${std}@${ver}#${oid}` -> result

  syncHash() {
    setHash(["ct", this.standard, this.version, this.oid]);
  },

  async init([std, ver, oid]) {
    try {
      this.standards = await API.ctStandards();
    } catch (err) {
      fill(document.getElementById("ct-toolbar"), errorNote(err));
      return;
    }
    const known = this.standards.map((s) => s.standard);
    await this.selectStandard(known.includes(std) ? std : known[0], ver, oid);
  },

  downloaded(std = this.standard) {
    return this.standards.find((s) => s.standard === std)?.downloaded || [];
  },

  async selectStandard(std, ver, oid) {
    if (this.standard && std !== this.standard) this.listFilter = ""; // kept across releases only
    this.standard = std;
    this.version = null;
    this.renderToolbar();
    const local = this.downloaded();
    const pick = ver || local[0];
    if (pick) {
      this.loadVersion(pick, oid);
    } else {
      fill(document.getElementById("ct-list"));
      fill(document.getElementById("ct-terms"), note(`Listing ${std} releases…`));
    }
    await this.listRemote(false);
    if (!this.version && !pick) this.renderNothingOnDisk();
  },

  async listRemote(force) {
    const std = this.standard;
    const btn = document.getElementById("ct-refresh");
    if (btn) btn.disabled = true;
    try {
      this.remote[std] = await API.ctVersions(std, force);
    } catch (err) {
      if (std === this.standard) this.toolbarMessage(`Could not list releases: ${err.message || err}`, true);
    } finally {
      if (btn) btn.disabled = false;
    }
    if (std === this.standard) this.renderToolbar();
  },

  renderNothingOnDisk() {
    const newest = this.remote[this.standard]?.[0];
    fill(document.getElementById("ct-list"));
    fill(
      document.getElementById("ct-terms"),
      newest
        ? el("div", { class: "sv-empty" }, [
            el("p", {}, `No ${this.standard} release on disk yet.`),
            el("button", { class: "primary", type: "button", onclick: () => this.loadVersion(newest.version) },
              `Download ${newest.version} (${formatBytes(newest.size)})`),
            el("p", { class: "sv-dim" }, "Downloaded once from NCI EVS, then cached."),
          ])
        : note(`No ${this.standard} releases listed - check your connection, then ↻.`)
    );
  },

  renderToolbar() {
    const bar = document.getElementById("ct-toolbar");
    const seg = el("div", { class: "sv-seg", role: "group", "aria-label": "Standard" },
      this.standards.map((s) =>
        el("button", {
          type: "button",
          "aria-pressed": String(s.standard === this.standard),
          onclick: () => s.standard !== this.standard && this.selectStandard(s.standard),
        }, s.standard)
      ));

    const local = new Set(this.downloaded());
    const remote = this.remote[this.standard];
    const select = el("select", { "aria-label": "Release", class: "sv-version" });
    const onDisk = el("optgroup", { label: "On disk" });
    for (const v of [...local].sort().reverse()) onDisk.appendChild(el("option", { value: v }, v));
    if (onDisk.children.length) select.appendChild(onDisk);
    if (remote) {
      const more = el("optgroup", { label: "Download from NCI EVS" });
      for (const r of remote) if (!local.has(r.version)) more.appendChild(el("option", { value: r.version }, `${r.version}  ·  ${formatBytes(r.size)}`));
      if (more.children.length) select.appendChild(more);
    }
    if (!select.options.length) select.appendChild(el("option", { value: "" }, remote ? "No releases" : "Listing…"));
    if (this.version) select.value = this.version;
    else select.selectedIndex = -1;
    select.addEventListener("change", () => select.value && this.loadVersion(select.value));

    const refresh = el("button", {
      id: "ct-refresh", type: "button", class: "secondary sv-icon",
      title: "Check NCI EVS for new releases", "aria-label": "Check for new releases",
      onclick: () => this.listRemote(true),
    }, "↻");

    const newest = remote?.[0]?.version;
    const behind = newest && this.version && newest > this.version && !local.has(newest)
      ? el("button", { type: "button", class: "sv-chip", onclick: () => this.loadVersion(newest) }, `${newest} available`)
      : null;

    const save = shared.folder?.exists && this.version
      ? el("button", {
          type: "button", class: "secondary",
          title: `Write terminology/${this.standard.toLowerCase()}/${this.standard}_CT_${this.version}.csv into ${shared.folder.resolved}`,
          onclick: (e) => this.saveToFolder(e.currentTarget),
        }, "Save to standards folder")
      : null;

    fill(bar, seg, select, refresh, behind, el("span", { class: "sv-spacer" }), el("span", { id: "ct-msg", class: "sv-msg" }), save);
  },

  toolbarMessage(text, isError) {
    const m = document.getElementById("ct-msg");
    if (!m) return;
    m.textContent = text;
    m.classList.toggle("sv-error", !!isError);
  },

  async saveToFolder(btn) {
    btn.disabled = true;
    this.toolbarMessage("Saving…");
    try {
      const r = await API.ctSave(this.standard, this.version);
      this.toolbarMessage(`${r.existed ? "Overwrote" : "Saved"} ${r.path} (${formatBytes(r.bytes)})`);
      Folder.invalidate();
    } catch (err) {
      this.toolbarMessage(err.message || String(err), true);
    } finally {
      btn.disabled = false;
    }
  },

  async loadVersion(version, oid) {
    const std = this.standard;
    const isLocal = this.downloaded().includes(version);
    this.version = version;
    this.oid = null;
    this.renderToolbar();
    this.syncHash();
    fill(document.getElementById("ct-list"));
    const size = this.remote[std]?.find((r) => r.version === version)?.size;
    fill(document.getElementById("ct-terms"),
      note(isLocal ? `Loading ${std} ${version}…` : `Downloading ${std} ${version}${size ? ` (${formatBytes(size)})` : ""} - first time only…`));
    let codelists;
    try {
      if (!isLocal) await API.ctDownload(std, version);
      codelists = await API.ctCodelists(std, version);
    } catch (err) {
      if (std === this.standard && version === this.version) fill(document.getElementById("ct-terms"), errorNote(err));
      return;
    }
    if (std !== this.standard || version !== this.version) return; // user moved on
    if (!isLocal) {
      const entry = this.standards.find((s) => s.standard === std);
      entry.downloaded = [...new Set([version, ...entry.downloaded])].sort().reverse();
      this.renderToolbar();
    }
    this.codelists = codelists.map((c) => ({
      ...c,
      _hay: [c.submission_value, c.name, c.nci_code].join(" ").toLowerCase(),
    }));
    this.renderList();
    const target = oid && this.codelists.find((c) => c.oid === oid);
    if (target) this.openCodelist(target);
    else fill(document.getElementById("ct-terms"), note(`${this.codelists.length} codelists - pick one.`, "sv-note sv-placeholder"));
  },

  renderList() {
    const pane = document.getElementById("ct-list");
    const items = el("div", { class: "sv-list", role: "listbox" });
    const count = el("div", { class: "sv-count" });
    const render = (text) => {
      this.listFilter = text;
      const needle = text.trim().toLowerCase();
      // Exact submission value / C-code first, then prefix, then anywhere - so "NY" + Enter opens NY.
      const rank = (c) => {
        const sv = (c.submission_value || "").toLowerCase();
        if (sv === needle || (c.nci_code || "").toLowerCase() === needle) return 0;
        return sv.startsWith(needle) ? 1 : 2;
      };
      const hits = needle
        ? this.codelists.filter((c) => c._hay.includes(needle)).sort((a, b) => rank(a) - rank(b))
        : this.codelists;
      count.textContent = needle ? `${hits.length} of ${this.codelists.length}` : `${this.codelists.length} codelists`;
      fill(items, hits.map((c) =>
        el("button", {
          type: "button", class: "sv-item", role: "option", "data-oid": c.oid,
          "aria-selected": String(c.oid === this.oid), title: c.name,
          onclick: () => this.openCodelist(c),
        }, [
          el("span", { class: "sv-item-main" }, [el("b", {}, c.submission_value || c.oid), el("span", { class: "sv-dim" }, c.name)]),
          el("span", { class: "sv-item-side" }, [c.extensible ? el("span", { class: "sv-badge", title: "Extensible" }, "ext") : null, c.nci_code]),
        ])
      ));
    };
    const input = filterInput("Filter by value, name or C-code", render, this.listFilter);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") items.querySelector(".sv-item")?.click();
    });
    fill(pane, el("div", { class: "sv-pane-head" }, [input, count]), items);
    render(this.listFilter);
  },

  async openCodelist(meta) {
    const std = this.standard, ver = this.version;
    this.oid = meta.oid;
    this.syncHash();
    for (const b of document.querySelectorAll("#ct-list .sv-item")) b.setAttribute("aria-selected", String(b.dataset.oid === meta.oid));
    const pane = document.getElementById("ct-terms");
    const key = `${std}@${ver}#${meta.oid}`;
    let result = this.termsCache.get(key);
    if (!result) {
      fill(pane, note("Loading terms…"));
      try {
        result = await API.ctTerms(std, ver, meta.oid);
      } catch (err) {
        if (this.oid === meta.oid) fill(pane, errorNote(err));
        return;
      }
      this.termsCache.set(key, result);
    }
    if (this.oid !== meta.oid || this.version !== ver) return;
    const rows = result.terms.map((t) => ({
      Code: t.code || "",
      "Preferred term": t.decode || t.preferred_term || "",
      Synonyms: t.synonym || "",
      "C-code": t.nci_code || "",
      Definition: t.definition || "",
    }));
    const tableBox = el("div", { class: "sv-scroll" });
    const count = el("div", { class: "sv-count" });
    const render = (text) => {
      const needle = text.trim().toLowerCase();
      const hits = needle ? rows.filter((r) => Object.values(r).join(" ").toLowerCase().includes(needle)) : rows;
      count.textContent = needle ? `${hits.length} of ${rows.length} terms` : `${rows.length} terms`;
      fill(tableBox, hits.length ? rowsTable(hits) : note("No matching terms."));
    };
    fill(pane,
      el("div", { class: "sv-detail-head" }, [
        el("h2", {}, [meta.submission_value || meta.oid, el("span", { class: "sv-dim" }, result.name)]),
        el("div", { class: "sv-meta" }, [
          meta.nci_code && el("span", { class: "sv-mono" }, meta.nci_code),
          el("span", {}, result.extensible ? "Extensible" : "Not extensible"),
          meta.data_type && el("span", {}, meta.data_type),
        ]),
      ]),
      el("div", { class: "sv-pane-head" }, [filterInput("Filter terms", render), count]),
      tableBox,
    );
    render("");
  },
};

// --- Local folder tab --------------------------------------------------------------

const FILE_PAGE = 500;

const Folder = {
  files: null, // categories from /api/standards/files
  path: null, // open file
  fileFilter: "",
  editing: false,
  stale: false,

  syncHash() {
    if (this.stale) {
      this.stale = false;
      this.loadFiles();
    }
    setHash(["folder", this.path]);
  },

  invalidate() {
    this.stale = true; // CT saved a file into the folder - refresh when next shown
  },

  async init([path]) {
    await this.renderToolbar();
    if (shared.folder?.exists) await this.loadFiles(path);
  },

  async renderToolbar() {
    const bar = document.getElementById("folder-toolbar");
    try {
      shared.folder = await API.folderConfig();
    } catch (err) {
      fill(bar, errorNote(err));
      return;
    }
    const cfg = shared.folder;
    const ok = cfg.exists && !this.editing;
    if (ok) {
      const search = el("input", { type: "search", class: "sv-filter sv-global", placeholder: "Search every CSV (variable, codelist, term…)" });
      search.addEventListener("input", debounce(() => this.runSearch(search.value), 300));
      search.addEventListener("keydown", (e) => e.key === "Escape" && ((search.value = ""), this.runSearch("")));
      fill(bar,
        search,
        el("span", { class: "sv-spacer" }),
        el("span", { class: "sv-path", title: cfg.resolved }, cfg.resolved),
        el("button", { type: "button", class: "secondary", onclick: () => ((this.editing = true), this.renderToolbar()) }, "Change…"),
      );
      return;
    }
    // Not set, missing, or being changed: the folder form is the whole toolbar.
    const input = el("input", { type: "text", class: "sv-folder-input", placeholder: "/path/to/standards/csv/folder", value: cfg.folder || "" });
    const msg = el("span", { class: "sv-msg" }, cfg.folder && !cfg.exists ? `⚠ ${cfg.error || "does not exist"}` : "");
    const after = async () => {
      this.editing = false;
      await this.renderToolbar();
      await this.loadFiles();
      if (loadedTabs.has("ct")) CT.renderToolbar(); // "Save to standards folder" depends on it
    };
    const save = async () => {
      msg.textContent = "Saving…";
      try {
        await API.setFolder(input.value.trim());
        await after();
      } catch (err) {
        msg.textContent = err.message || String(err);
      }
    };
    input.addEventListener("keydown", (e) => e.key === "Enter" && save());
    fill(bar,
      el("label", { class: "sv-label" }, "Standards folder"),
      input,
      el("button", { type: "button", class: "primary", onclick: save }, "Save"),
      cfg.creatable && el("button", {
        type: "button", class: "secondary",
        onclick: async () => {
          msg.textContent = "Creating…";
          try {
            await API.createFolder();
            await after();
          } catch (err) {
            msg.textContent = err.message || String(err);
          }
        },
      }, "Create this folder"),
      this.editing && el("button", { type: "button", class: "secondary", onclick: () => ((this.editing = false), this.renderToolbar()) }, "Cancel"),
      msg,
    );
    if (!cfg.exists) {
      fill(document.getElementById("folder-files"));
      fill(document.getElementById("folder-main"), el("div", { class: "sv-empty" }, [
        el("p", {}, "Point this tree at a folder of CDISC CSV exports - variable tables (SDTMIG, ADaMIG, …) and CT term lists."),
        el("p", { class: "sv-dim" }, "Stored in this tree's standards.yaml; absolute, or relative to the define/ tree. Drop new versions in as CDISC publishes them - this only reads what's there."),
      ]));
    }
  },

  async loadFiles(open) {
    const pane = document.getElementById("folder-files");
    try {
      this.files = (await API.files()).categories;
    } catch (err) {
      fill(pane, errorNote(err));
      return;
    }
    this.renderFiles();
    const all = this.files.flatMap((g) => g.files);
    const target = open || this.path;
    if (target && all.some((f) => f.path === target)) this.openFile(target, "");
    else fill(document.getElementById("folder-main"),
      note(all.length ? `${all.length} CSV files - pick one, or search them all above.` : "No CSV files in this folder yet.", "sv-note sv-placeholder"));
  },

  renderFiles() {
    const pane = document.getElementById("folder-files");
    const list = el("div", { class: "sv-list" });
    const render = (text) => {
      this.fileFilter = text;
      const needle = text.trim().toLowerCase();
      const out = [];
      for (const g of this.files) {
        const hits = needle ? g.files.filter((f) => f.path.toLowerCase().includes(needle)) : g.files;
        if (!hits.length) continue;
        out.push(el("div", { class: "sv-group" }, g.category || "(top level)"));
        for (const f of hits)
          out.push(el("button", {
            type: "button", class: "sv-item", "data-path": f.path, title: f.path,
            "aria-selected": String(f.path === this.path),
            onclick: () => this.openFile(f.path, ""),
          }, [
            el("span", { class: "sv-item-main" }, [el("b", {}, f.name.replace(/\.csv$/i, ""))]),
            el("span", { class: "sv-item-side" }, formatBytes(f.size)),
          ]));
      }
      fill(list, out.length ? out : [note("No matching files.")]);
    };
    fill(pane, el("div", { class: "sv-pane-head" }, [filterInput("Filter files", render, this.fileFilter)]), list);
    render(this.fileFilter);
  },

  async openFile(path, filterText) {
    this.path = path;
    setHash(["folder", path]);
    for (const b of document.querySelectorAll("#folder-files .sv-item")) b.setAttribute("aria-selected", String(b.dataset.path === path));
    const pane = document.getElementById("folder-main");
    const filter = filterInput("Filter rows (any column)", debounce(() => load(true), 250), filterText);
    const count = el("div", { class: "sv-count" });
    const tableBox = el("div", { class: "sv-scroll" });
    fill(pane,
      el("div", { class: "sv-detail-head" }, [
        el("h2", {}, path.split("/").pop()),
        el("div", { class: "sv-meta" }, [
          el("span", { class: "sv-mono" }, path),
          el("a", { href: `/api/standards/raw?path=${q(path)}`, target: "_blank" }, "Raw CSV ↗"),
        ]),
      ]),
      el("div", { class: "sv-pane-head" }, [filter, count]),
      tableBox,
    );
    let rows = [], offset = 0, columns = [];
    const load = async (reset) => {
      if (reset) {
        rows = [];
        offset = 0;
      }
      let data;
      try {
        data = await API.file(path, filter.value.trim(), FILE_PAGE, offset);
      } catch (err) {
        fill(tableBox, errorNote(err));
        return;
      }
      if (this.path !== path) return;
      columns = data.columns;
      rows = rows.concat(data.rows);
      offset += data.rows.length;
      count.textContent = `${rows.length} of ${data.total_matched} rows`;
      fill(tableBox,
        rows.length ? rowsTable(rows, { columns }) : note("No matching rows."),
        data.truncated && el("button", { type: "button", class: "secondary sv-more", onclick: () => load(false) }, `Load ${FILE_PAGE} more`),
      );
    };
    await load(true);
  },

  async runSearch(text) {
    const pane = document.getElementById("folder-main");
    const needle = text.trim();
    if (needle.length < 2) {
      if (this.path) this.openFile(this.path, "");
      else fill(pane, note("Type at least 2 characters.", "sv-note sv-placeholder"));
      return;
    }
    fill(pane, note("Searching…"));
    let data;
    try {
      data = await API.search(needle, 200);
    } catch (err) {
      fill(pane, errorNote(err));
      return;
    }
    const byFile = new Map();
    for (const m of data.matches) {
      if (!byFile.has(m.file)) byFile.set(m.file, []);
      byFile.get(m.file).push(m.row);
    }
    fill(pane,
      el("div", { class: "sv-detail-head" }, [
        el("h2", {}, [`“${needle}”`, el("span", { class: "sv-dim" }, `${data.matches.length}${data.truncated ? "+" : ""} rows in ${byFile.size} of ${data.files_scanned} files`)]),
      ]),
      el("div", { class: "sv-scroll" }, [...byFile].map(([file, rows]) =>
        el("section", { class: "sv-hit" }, [
          el("button", { type: "button", class: "sv-hit-head", title: "Open this file filtered", onclick: () => this.openFile(file, needle) },
            [el("b", {}, file), el("span", { class: "sv-dim" }, rows.length > 8 ? `8 of ${rows.length} - open all →` : `${rows.length} - open →`)]),
          rowsTable(rows.slice(0, 8), { dropEmpty: true, wrap: true }),
        ])
      )),
    );
  },
};

// --- boot --------------------------------------------------------------------------

for (const b of document.querySelectorAll(".sv-tabs button")) b.addEventListener("click", () => showTab(b.dataset.tab));
document.addEventListener("keydown", (e) => {
  if (e.key !== "/" || e.target.closest("input, select, textarea")) return;
  const tab = document.querySelector(".sv-tab:not([hidden])");
  const input = tab?.querySelector(".sv-global") || tab?.querySelector(".sv-filter");
  if (input) {
    e.preventDefault();
    input.focus();
  }
});

(async () => {
  try {
    shared.folder = await API.folderConfig();
  } catch {
    shared.folder = null;
  }
  const { tab, rest } = parseHash();
  showTab(tab, rest);
})();
