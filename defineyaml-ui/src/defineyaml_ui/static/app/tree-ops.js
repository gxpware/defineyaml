// Rename / duplicate across the tree.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

// ---------------------------------------------------------------------------
// Rename / duplicate
// ---------------------------------------------------------------------------

// Pending edits go to disk first: a rename works on the saved files (server-side
// rename.py rewrites every reference across the tree), so an unsaved edit would be lost
// when the object reloads. Returns false when the save didn't go through.
async function saveBeforeTreeOperation() {
  while (state.dirty) { // again if more was typed while it saved
    if (!currentSave) return false;
    if (!(await currentSave({ keepName: true }))) {
      showStatus(false, "Save failed - fix the errors before renaming.");
      return false;
    }
    if (state.pendingRename) break; // only the kept name change is left
  }
  return true;
}

async function reloadAfterTreeOperation(kind, key) {
  await Promise.all([...state.kinds.map((meta) => loadKindItems(meta.kind)), refreshRefsCache(), refreshDocumentsCache()]);
  // The old key no longer exists - replace its history entry rather than leaving a
  // Back step that would 404.
  await selectItem(kind, key, { replace: true });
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

// The same for one value of a value list: DATASET.VARIABLE.VALUE refs follow.
async function renameValueEverywhere(item) {
  if (!(await saveBeforeTreeOperation())) return;
  const oldName = item.name;
  const taken = (state.working.entries || []).map((e) => e.name).filter((n) => n && n !== oldName);
  const newName = await promptUniqueValue(`Rename value ${oldName} - and every reference to it - to:`, oldName, taken, "Rename value");
  if (newName == null || newName === oldName) return;
  const { key } = state.selection;
  try {
    const r = await API.renameValue(key, oldName, newName);
    await reloadAfterTreeOperation("valuelists", key);
    showStatus(true, `Renamed ${oldName} to ${newName}${describeUpdated(r.updated)}.`);
  } catch (e) {
    showStatus(false, describeError(e));
  }
}

// ✎ on a saved documents.yaml / standards.yaml entry: rename it and every reference
// (`document:`/`ref:`, annotated_crf, `standard:`) - editing Name in the row would only
// change the entry and break them.
async function renameEntryEverywhere(kind, item) {
  if (!(await saveBeforeTreeOperation())) return;
  const oldName = item.name;
  const taken = (state.working[kind] || []).map((e) => e.name).filter((n) => n && n !== oldName);
  const what = kind === "documents" ? "document" : "standard";
  const newName = await promptUniqueValue(`Rename ${what} ${oldName} - and every reference to it - to:`, oldName, taken, `Rename ${what}`);
  if (newName == null || newName === oldName) return;
  try {
    const r = await API.renameEntry(kind, oldName, newName);
    await reloadAfterTreeOperation(kind, kind);
    if (kind === "standards") refreshStandardsCache();
    showStatus(true, `Renamed ${oldName} to ${newName}${describeUpdated(r.updated)}.`);
  } catch (e) {
    showStatus(false, describeError(e));
  }
}
