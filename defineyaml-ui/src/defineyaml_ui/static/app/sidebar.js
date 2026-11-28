// Sidebar/navigation, new-item dialogs, reference pickers.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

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

