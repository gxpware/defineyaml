// "Used by" panel and modal dialogs (uiAlert/uiConfirm/uiPrompt).
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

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
    if (!usagesData.orphan) return null;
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
          el("button", { class: "usage-link", type: "button", onclick: () => navigateTo(k, obj.key) }, obj.label),
          el("span", { class: "usage-field" }, `via ${[...obj.fields].join(", ")}`),
        ])
      );
    }
  }
  // A long list (DM is used by every SDTM domain's STUDYID) starts collapsed to a one-line
  // summary so it doesn't push the form below the fold.
  const n = rows.length;
  const names = Object.values(byKind).flat().map((u) => u.label.split(" - ")[0]);
  const preview = [...new Set(names)].slice(0, 4).join(", ") + (n > 4 ? ", …" : "");
  return el("details", { class: "usages-panel", open: n <= 4 ? "" : null }, [
    el("summary", {}, [
      el("span", { class: "usages-title" }, `Used by ${n} object${n === 1 ? "" : "s"}`),
      el("span", { class: "usages-preview field-hint" }, preview),
    ]),
    ...rows,
  ]);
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
  const modal = el("div", { class: `modal${opts.small ? " modal-small" : ""}${opts.wide ? " modal-wide" : ""}` }, [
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
