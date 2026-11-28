// "Copy variables from..." dialog.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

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

