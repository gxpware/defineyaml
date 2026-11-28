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
      if (kind === "datasets" || kind === "valuelists" || kind === "codelists") refreshRefsCache();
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
