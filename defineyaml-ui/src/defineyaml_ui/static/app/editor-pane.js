// Editor pane: raw-JSON fallback, setup screen, renderEditor(), errors and status bar.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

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
  renderOverview(text);
}

// The landing page when nothing is open: what's in the tree, what needs attention, and
// the few whole-tree actions - so a first-time user has somewhere to start.
function renderOverview(notice) {
  const editorEl = document.getElementById("editor");
  if (!editorEl) return; // setup screen replaced the two-pane layout
  clear(editorEl);
  document.title = treeTitle || "define edit";
  const wrap = el("div", { class: "overview" });
  if (notice) wrap.appendChild(el("div", { class: "overview-notice", role: "alert" }, notice));
  wrap.appendChild(el("h1", { class: "overview-title" }, treeTitle || "Define tree"));
  if (treeSource) wrap.appendChild(el("div", { class: "overview-path" }, treeSource));

  const actionRow = el("div", { class: "overview-actions" }, [
    el("button", { class: "primary", type: "button", onclick: openCheckPanel }, "✓ Check define.xml"),
    el("button", { class: "secondary", type: "button", onclick: () => window.open(currentHtmlHref(), "_blank") }, "View define.html ↗"),
    el("button", { class: "secondary", type: "button", onclick: () => window.open("/api/render/xml", "_blank") }, "View define.xml ↗"),
    el("button", { class: "secondary", type: "button", onclick: openVcsSettings }, "Version control…"),
  ]);
  wrap.appendChild(actionRow);
  const summary = el("div", { id: "check-summary" });
  wrap.appendChild(summary);

  const tiles = el("div", { class: "overview-grid" });
  for (const meta of state.kinds) {
    const items = state.itemsByKind[meta.kind] || [];
    if (meta.singleton) {
      const exists = items.length > 0;
      tiles.appendChild(el("button", {
        class: `overview-tile${exists ? "" : " missing"}`,
        type: "button",
        onclick: () => (exists ? navigateTo(meta.kind, meta.kind) : newItem(meta.kind)),
      }, [
        el("div", { class: "tile-label" }, meta.label),
        el("div", { class: "tile-value small" }, exists ? `${meta.kind}.yaml` : "not created"),
        el("div", { class: "tile-sub" }, exists ? "Open →" : "+ Create"),
      ]));
      continue;
    }
    const unused = items.filter((i) => i.orphan).length;
    tiles.appendChild(el("button", {
      class: "overview-tile",
      type: "button",
      title: `Show ${meta.label.toLowerCase()} in the sidebar`,
      onclick: () => revealGroup(meta.kind),
    }, [
      el("div", { class: "tile-label" }, meta.label),
      el("div", { class: "tile-value" }, String(items.length)),
      el("div", { class: "tile-sub" }, unused ? el("span", { class: "orphan-badge" }, `${unused} unused`) : !items.length ? "none yet" : TOP_LEVEL_KINDS.has(meta.kind) ? "" : "all referenced"),
    ]));
  }
  wrap.appendChild(el("h2", { class: "overview-h2" }, "Contents"));
  wrap.appendChild(tiles);

  wrap.appendChild(el("h2", { class: "overview-h2" }, "Shortcuts"));
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform);
  const mod = isMac ? "⌘" : "Ctrl";
  wrap.appendChild(el("div", { class: "shortcut-list" }, [
    [[mod, "K"], "Find an object (also /)"],
    [[mod, "S"], "Save the open object"],
    [["Alt", "←"], "Back to the previous object"],
    [["Esc"], "Close a dialog / clear the filter"],
  ].map(([keys, what]) => el("div", { class: "shortcut" }, [el("span", {}, keys.map((k) => el("kbd", {}, k))), el("span", {}, what)]))));
  wrap.appendChild(el("div", { id: "helpers-restore" }));
  editorEl.appendChild(wrap);
  renderCheckSummary();
  renderHelpersRestore();
  scheduleHelpers();
}

function revealGroup(kind) {
  setSidebarOpen(true);
  sidebarCollapsed.delete(kind);
  if (sidebarFilter) sidebarFilter = "";
  renderSidebar();
  const g = document.querySelector(`#sidebar-tree [data-group="${kind}"]`);
  if (!g) return;
  g.scrollIntoView({ block: "start", behavior: "smooth" });
  const first = g.querySelector(".kind-item");
  if (first) first.focus({ preventScroll: true });
}

// Global shortcuts. Ctrl/⌘+S saves (instead of the browser's "save page"); Ctrl/⌘+K, or
// "/" outside a text field, jumps to the sidebar filter.
document.addEventListener("keydown", (e) => {
  const mod = e.ctrlKey || e.metaKey;
  const key = e.key.toLowerCase();
  if (mod && key === "s") {
    e.preventDefault();
    if (document.querySelector(".modal-overlay")) return; // a dialog owns the keyboard
    if (currentSave && state.selection) {
      // Fields write on `input`, but a few commit side effects on `change` (CT
      // auto-fill) - fire it for the focused field so the save includes them.
      const ae = document.activeElement;
      if (ae && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName)) ae.dispatchEvent(new Event("change", { bubbles: true }));
      currentSave();
    }
    return;
  }
  const inField = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target && e.target.tagName) || "") || (e.target && e.target.isContentEditable);
  if ((mod && key === "k") || (key === "/" && !inField && !mod)) {
    if (document.querySelector(".modal-overlay")) return;
    e.preventDefault();
    focusSidebarFilter();
  }
});

// `define` with no arguments starts the server with no tree (server.py's /api/setup/*).
// Replace the two-pane layout with a launcher: reopen a recent tree, browse to one,
// scaffold a new one, or import a define.xml - then reload once the server has adopted
// the choice.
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
  const iFile = el("input", { type: "file", accept: ".xml,application/xml,text/xml" });
  const iFolder = el("input", { type: "text", value: "define" });
  const iLang = el("input", { type: "checkbox" });
  const iHint = el("div", { class: "setup-note" });
  const iBtn = el("button", { class: "primary", type: "button", disabled: "" }, "Import & open");
  const iReport = el("div", { class: "setup-report", hidden: true });
  let folderPath = null;
  let folderWritable = false;
  const syncImportBtn = () => {
    iBtn.disabled = !(folderWritable && iFile.files.length);
  };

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
      openRow.appendChild(el("div", { class: "setup-note" }, "open a folder that contains study.yaml, or create or import one below"));
    }
    cHint.textContent = `A new folder is created inside ${data.path}`;
    iHint.textContent = `The tree is written to a new folder inside ${data.path}`;
    cBtn.disabled = !data.writable;
    folderWritable = data.writable;
    syncImportBtn();
  }

  iFile.onchange = () => {
    syncImportBtn();
    iReport.hidden = true;
  };
  // An import can report content it didn't model (e.g. a dropped SoftHard); show
  // that before opening the tree, since the reload would lose it.
  iBtn.onclick = async () => {
    errLine.hidden = true;
    iBtn.disabled = true;
    try {
      const r = await API.setupImport({
        parent: folderPath,
        name: iFolder.value.trim() || "define",
        force_lang_en: iLang.checked ? "true" : "false",
      }, iFile.files[0]);
      if (!r.report.length) {
        location.reload();
        return;
      }
      clear(iReport);
      iReport.appendChild(el("div", { class: "setup-section-title" }, `Imported to ${r.source} - the importer reported:`));
      iReport.appendChild(el("pre", {}, r.report.join("\n")));
      iReport.appendChild(el("button", { class: "primary", type: "button", onclick: () => location.reload() }, "Open the tree"));
      iReport.hidden = false;
    } catch (err) {
      syncImportBtn();
      fail(err);
    }
  };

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
    el("summary", {}, recent.length ? "Open another folder, or create or import a tree" : "Choose a folder"),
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
    el("div", { class: "setup-divider" }, "or import a define.xml"),
    el("div", { class: "setup-create" }, [
      fieldRow("define.xml", iFile),
      fieldRow("New folder name", iFolder),
      el("label", { class: "toggle", title: "Otherwise a text missing from the file's language, or a repeated language, stops the import" }, [iLang, "Drop TranslatedText that stops the import"]),
      iHint,
      iBtn,
      iReport,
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

function kindSingular(kind) {
  const label = kindLabel(kind);
  return SINGLETON_KINDS[kind] ? label : label.replace(/s$/, "");
}

// "DM - Demographics" for a saved object (the sidebar's label), else the file key.
function selectionLabel(kind, key) {
  const item = (state.itemsByKind[kind] || []).find((i) => i.key === key);
  return item && item.label ? item.label : key;
}

function renderEditor() {
  const editorEl = document.getElementById("editor");
  clear(editorEl);
  const { kind, key } = state.selection;
  const isNew = state.isNew;

  const label = isNew ? `New ${kindSingular(kind).toLowerCase()}` : SINGLETON_KINDS[kind] ? kindLabel(kind) : selectionLabel(kind, key);
  const cut = label.indexOf(" - ");
  const fileName = SINGLETON_KINDS[kind] ? `${kind}.yaml` : `${kind}/${key}.yaml`;
  document.title = `${label} · ${treeTitle || "define edit"}`;
  const header = el("div", { class: "editor-header" }, [
    el("div", { class: "editor-heading" }, [
      el("div", { class: "editor-crumbs" }, [
        el("span", { class: "crumb-kind" }, kindLabel(kind)),
        el("span", {}, "›"),
        el("code", { title: "File in the define tree" }, fileName),
        isNew ? el("span", { class: "dirty-pill" }, "not saved yet") : null,
      ]),
      el("div", { class: "editor-title", title: label }, cut > 0 ? [label.slice(0, cut), el("span", { class: "item-desc" }, label.slice(cut))] : label),
    ]),
  ]);

  const actions = el("div", { class: "editor-actions" });
  actions.appendChild(el("span", { id: "dirty-indicator", class: "dirty-pill", "aria-live": "polite" }, ""));
  const autosaveToggle = el("input", {
    type: "checkbox",
    role: "switch",
    onchange: (e) => {
      state.autosave = e.target.checked;
      API.putEditorState({ autosave: state.autosave }).catch(() => {});
      if (state.autosave && state.dirty) currentSave({ keepName: true });
    },
  });
  autosaveToggle.checked = state.autosave;
  actions.appendChild(el("label", { class: "toggle", title: "Save automatically ~1s after each edit (a Name change still waits for Save)" }, [autosaveToggle, "Autosave"]));

  // Form / JSON: the raw-JSON fallback is a view of the same working copy.
  const setRaw = (raw) => {
    if (state.raw === raw) return;
    if (state.raw && rawTa) {
      try {
        state.working = rawTa.parse();
      } catch (err) {
        showStatus(false, err.message);
        return;
      }
    }
    state.raw = raw;
    renderEditor();
  };
  actions.appendChild(el("div", { class: "segmented", role: "group", "aria-label": "Editor view" }, [
    el("button", { type: "button", class: state.raw ? "" : "active", title: "Structured form", onclick: () => setRaw(false) }, "Form"),
    el("button", { type: "button", class: state.raw ? "active" : "", title: "Edit the object as raw JSON - for anything the form doesn't cover", onclick: () => setRaw(true) }, "JSON"),
  ]));

  if (!SINGLETON_KINDS[kind]) {
    const menu = el("details", { class: "menu" });
    const closeMenu = () => menu.removeAttribute("open");
    const item = (text, title, onclick, cls) => el("button", { type: "button", title, class: cls || "", onclick: () => { closeMenu(); onclick(); } }, text);
    const list = el("div", { class: "menu-list", role: "menu" });
    if (!isNew) {
      list.appendChild(item("Rename…", "Rename or move this object, updating every reference to it", openRenameDialog));
      list.appendChild(item("Duplicate…", "Start a new object as a copy of this one", duplicateObject));
      list.appendChild(el("hr"));
    }
    list.appendChild(item(isNew ? "Discard" : "Delete…", isNew ? "Drop this unsaved object" : "Delete this file", async () => {
      if (isNew) {
        if (!(await confirmDiscard())) return;
        resetEditingState();
        state.selection = null;
        state.isNew = false;
        renderSidebar();
        renderOverview();
        return;
      }
      const n = state.usages ? state.usages.used_by.length : 0;
      const warn = n ? ` ${n} reference(s) to it will break.` : "";
      if (!(await uiConfirm(`Delete ${fileName}?${warn}`, { title: "Delete", okLabel: "Delete", danger: true }))) return;
      try {
        await API.remove(kind, key, { seen: state.seen });
        resetEditingState();
        state.selection = null;
        await loadKindItems(kind);
        setHash(null, null, { replace: true });
        renderSidebar();
        renderOverview();
        showStatus(true, `Deleted ${fileName}.`);
      } catch (err) {
        showStatus(false, describeError(err));
      }
    }, "danger-item"));
    menu.appendChild(el("summary", { class: "secondary icon-summary", title: "More actions", "aria-label": "More actions" }, "⋯"));
    menu.appendChild(list);
    // Close on outside click.
    menu.addEventListener("toggle", () => {
      if (!menu.open) return;
      const off = (e) => { if (!menu.contains(e.target)) { closeMenu(); document.removeEventListener("mousedown", off); } };
      setTimeout(() => document.addEventListener("mousedown", off), 0);
    });
    actions.appendChild(menu);
  }
  if (!isNew) actions.appendChild(vcsHistoryButton(kind, key));
  const saveBtn = el("button", { class: "primary", type: "button", title: `Save (${CTRL}+S)`, onclick: () => doSave() }, "Save");
  actions.appendChild(saveBtn);
  header.appendChild(actions);
  editorEl.appendChild(header);

  editorEl.appendChild(el("div", { id: "disk-bar-host" }));
  vcsRenderHeld();
  editorEl.appendChild(el("div", { id: "problems-host" }));
  renderProblemsPanel();
  if (!isNew && !SINGLETON_KINDS[kind]) {
    const panel = renderUsagesPanel(state.usages);
    if (panel) editorEl.appendChild(panel);
  }

  let rawTa = null;
  const errorBox = el("div", { id: "error-box" });
  editorEl.appendChild(errorBox);

  const body = el("div", { id: "editor-body" });
  editorEl.appendChild(body);

  if (state.raw) {
    rawTa = rawJsonEditor(state.working);
    body.appendChild(el("div", { class: "field-hint", style: "margin-bottom:8px;" }, "The whole object as JSON - what Save writes back (comments in the YAML are kept for unchanged keys)."));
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

  // One at a time, or the second would seem to save over the first.
  function doSave(options) {
    const run = savesRunning.then(() => saveNow(options));
    savesRunning = run.catch(() => {});
    return run;
  }

  // A changed Name on a saved dataset/codelist is a rename: references resolve by name,
  // so writing name: alone would break every one of them. The rest of the object saves
  // under the old name, then rename.py renames it and rewrites the references (and
  // moves the file when its name followed the old one). `keepName` (autosave, and the
  // pre-save of a tree operation) saves everything but the name - renaming mid-typing
  // would rewrite the whole tree on every pause. Returns true when the disk is current
  // (a kept name change aside).
  async function saveNow({ keepName = false, autosave = false } = {}) {
    const open = state.selection;
    if (!open || open.kind !== kind || open.key !== key) return true; // left while an earlier save ran: discarding was confirmed
    if (vcsHeld()) {
      showStatus(false, "Not saved: the file changed on disk. Choose Reload or Keep mine first.");
      return false;
    }
    let payload = pruneNulls(state.working, state.loaded);
    if (state.raw) {
      try {
        state.working = rawTa.parse();
        payload = pruneNulls(state.working, state.loaded);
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
    const { edits, working } = state;
    try {
      const saved = await API.save(kind, key, payload, { seen: state.seen, autosave: autosave ? 1 : null });
      if (state.working !== working) return true; // left, or reloaded, meanwhile
      state.seen = saved.seen;
      const more = state.edits !== edits; // typed while it was saving: still unsaved
      if (renaming && !keepName && !more) {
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
      const folderChanged = kind === "standards" && (state.loaded || {}).standards_folder !== payload.standards_folder;
      state.loaded = JSON.parse(JSON.stringify(payload));
      showStatus(true, renaming ? "Saved - the Name change waits for Save, which renames every reference." : "Saved.");
      if (kind === "standards") refreshStandardsCache();
      // The folder status / "Create this folder" reflect the saved standards.yaml - redraw
      // them now rather than on the next reload (UAT F4).
      if (folderChanged) renderEditor();
      if (kind === "documents") refreshDocumentsCache();
      if (kind === "datasets" || kind === "valuelists" || kind === "codelists") refreshRefsCache();
      state.isNew = false;
      state.dirty = renaming || more;
      updateDirtyIndicator();
      await loadKindItems(kind);
      renderSidebar();
      return true;
    } catch (err) {
      if (err.body && err.body.changed_on_disk) {
        vcsHold(kind, key);
        showStatus(false, "Not saved: the file changed on disk. Choose Reload or Keep mine first.");
        return false;
      }
      renderErrors(errorBox, err);
      showStatus(false, "Not saved - see errors above.");
      return false;
    } finally {
      saveBtn.disabled = false;
    }
  }

  currentSave = doSave;
  scheduleHelpers();
}

function renderErrors(box, err) {
  clear(box);
  const detail = err.body && err.body.detail;
  if (!detail) {
    box.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
    return;
  }
  // A model-level validator has no location (pydantic loc []), and its message carries
  // pydantic's "Value error, " lead-in - don't show ": Value error, terms: ..." (UAT F6).
  const line = (d) => {
    const loc = (d.loc || []).filter((p) => p !== "body").join(".");
    const msg = String(d.msg || "").replace(/^Value error, /, "");
    return loc ? `${loc}: ${msg}` : msg;
  };
  const items = Array.isArray(detail) ? detail.map(line) : [String(detail)];
  box.appendChild(el("div", { class: "error-list" }, items.map((t) => el("div", {}, t))));
}

function describeError(err) {
  if (err && err.body && err.body.detail) return typeof err.body.detail === "string" ? err.body.detail : JSON.stringify(err.body.detail);
  return err && err.message ? err.message : String(err);
}

let statusTimer = null;
// A message a follow-on status should lead with - e.g. Unlink's, when reopening the codelist
// then reports a CT alignment. Valid for a few seconds, used once.
let statusPrefix = null;
function setStatusPrefix(text) {
  statusPrefix = { text, until: Date.now() + 5000 };
}
function takeStatusPrefix() {
  const p = statusPrefix && Date.now() < statusPrefix.until ? `${statusPrefix.text} ` : "";
  statusPrefix = null;
  return p;
}

function showStatus(ok, text) {
  // What the write just made came to under version control goes with its "Saved.".
  const note = ok ? vcsTakeNote() : null;
  if (note) {
    ok = note.ok;
    text = `${text} ${note.text}`;
  }
  let bar = document.getElementById("status-bar");
  if (!bar) {
    bar = el("div", { id: "status-bar", class: "status-bar" });
    document.body.appendChild(bar);
  }
  bar.className = "status-bar";
  void bar.offsetWidth; // restart the entry animation for back-to-back messages
  bar.className = `status-bar ${ok ? "ok" : "error"}`;
  bar.textContent = text;
  bar.title = "Click to dismiss";
  bar.onclick = () => (bar.className = "status-bar");
  clearTimeout(statusTimer);
  // Errors stay up longer - they usually need reading.
  statusTimer = setTimeout(() => (bar.className = "status-bar"), ok ? 3500 : 9000);
}
