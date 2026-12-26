// Larger per-kind editor parts: standards from folder, CT-aware codelist terms, dataset variables.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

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
      // After a tree operation that reopened this codelist (Unlink), say both what it did and
      // why the codelist now has unsaved changes - not just the latter (UAT F5).
      showStatus(true, `${takeStatusPrefix()}Aligned ${changed} field(s) to ${ref.standard} CT - review, then save.`);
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
    { key: "aliases", label: "Aliases", kind: "custom", render: (item, ctx) => aliasesField(item, ctx, { noNci: true, hint: "Sponsor aliases for this term. Its NCI C-code goes in NCI Code, not here." }) },
    // A column only once some term has one; card view and ⚙ Columns get to it before that.
    {
      key: "translations", label: "Translations", kind: "custom", hidden: !working.terms.some((t) => t.translations),
      render: (item, ctx) => translationsField(item, withDecode ? [["decode", "Decode"], ["description", "Description"]] : [["description", "Description"]], ctx),
    }
  );

  host.appendChild(
    toggleableListEditor("codelists.terms", working.terms, specs, {
      newItem: () => (withDecode ? { code: "", decode: "" } : { code: "" }),
      addLabel: "+ Add term",
      sortable: true,
      toolbar: (rerender) => {
        const anyRank = working.terms.some((t) => t.rank !== null && t.rank !== undefined && t.rank !== "");
        const setRanks = (fn) => { working.terms.forEach(fn); notifyDirty(); rerender(); };
        return [
          el("button", {
            class: "secondary", type: "button",
            title: "Set Rank to 1, 2, 3… in the current row order (sort or drag the rows first). Rank is the terms' significance (e.g. severity), separate from display order.",
            onclick: () => setRanks((t, i) => (t.rank = i + 1)),
          }, "Rank = row order"),
          anyRank && el("button", {
            class: "secondary", type: "button", title: "Remove Rank from every term (it's optional, but all-or-none)",
            onclick: () => setRanks((t) => delete t.rank),
          }, "Clear ranks"),
        ];
      },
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
        details: { title: (v) => `Variable ${v.name || "(new)"}${v.label ? " - " + v.label : ""}` },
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
