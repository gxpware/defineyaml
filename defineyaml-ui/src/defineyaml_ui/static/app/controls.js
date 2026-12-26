// Bare *Control widgets and their *Field (label + hint) wrappers.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.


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
  if (opts.onCommit) input.addEventListener("change", () => opts.onCommit(input.value || null, input));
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
  // Entries may be literal references ({oid: ...}), shown and typed as oid:LITERAL.
  const input = el("input", { type: "text", placeholder: opts.placeholder || "", oninput: (e) => onChange(e.target.value ? e.target.value.split(",").map((s) => s.trim()).filter(Boolean).map(textToRef) : []) });
  input.value = (value || []).map(refToText).join(", ");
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

// def:PDFPageRef/@Type, written only when set: normally it follows from the pages
// (numbers and ranges are PhysicalRef, names NamedDestination). item[key] holds it.
const PAGE_TYPES = ["PhysicalRef", "NamedDestination"];
function pageTypeField(item, key, ctx = {}) {
  const control = selectControl(item[key], PAGE_TYPES, (v) => {
    if (v) item[key] = v;
    else delete item[key];
  }, { placeholder: "auto" });
  if (ctx.cell) return control;
  return fieldRow("Page type", control, "Only when the pages don't say: e.g. a bookmark named “12”.");
}

// A list-of-DocumentRef editor ({ref, pages, title}) - used wherever the model nests
// `list[DocumentRef]` (MethodDef.documents, CommentDef.documents). `pages`/`title` map to
// the optional def:PDFPageRef child.
function documentRefListEditor(viewKey, list) {
  return toggleableListEditor(viewKey, list, [
    { key: "ref", label: "Document", kind: "ref", hint: "A document from documents.yaml, by name.", suggest: () => documentNames() },
    { key: "pages", label: "Pages", kind: "custom", render: (item, ctx) => pageRefsCell(item, ctx) },
    { key: "title", label: "Page-link title", kind: "text", hint: "def:PDFPageRef/@Title - an optional, more descriptive label for the page link." },
    { key: "type", label: "Page type", kind: "custom", hidden: true, render: (item, ctx) => pageTypeField(item, "type", ctx) },
  ], {
    newItem: () => ({ ref: null }),
    addLabel: "+ Add document reference",
    summary: (item) => `${refToText(item.ref) || "(no document)"}${item.pages != null ? "  ·  p. " + pagesToText(item.pages) : ""}${item.page_refs ? `  ·  ${item.page_refs.length} page refs` : ""}`,
  });
}

// A DocumentRef's pages: the one-PDFPageRef shorthand (pages:/title:) inline, or - once
// "+ several" is used - `page_refs: [{pages, title}]` (def:PDFPageRef is unbounded),
// edited in a dialog. Never both: converting moves pages/title into the first entry,
// and a list that drops back to one entry converts back.
function pageRefsCell(item, ctx = {}) {
  const box = el("div", ctx.cell ? {} : { class: "field-row" });
  const render = () => {
    clear(box);
    if (!ctx.cell) box.appendChild(el("label", {}, "Pages"));
    if (!item.page_refs) {
      box.appendChild(pagesControl(item, "pages", { cell: ctx.cell }));
      box.appendChild(el("button", {
        class: "link-btn", style: "margin-left:6px;font-size:11px;", type: "button", title: "Several page references (e.g. a page range and a bookmark)",
        onclick: () => {
          item.page_refs = [{ pages: item.pages ?? null, ...(item.title ? { title: item.title } : {}), ...(item.type ? { type: item.type } : {}) }, { pages: null }];
          delete item.pages; delete item.title; delete item.type;
          notifyDirty();
          openEditor();
        },
      }, "+ several"));
      return;
    }
    box.appendChild(el("button", { class: "origin-chip", type: "button", title: "Edit page references", onclick: openEditor },
      item.page_refs.map((r) => pagesToText(r.pages) || "?").join(" | ")));
  };
  const openEditor = () => openModal("Page references (def:PDFPageRef)", () => toggleableListEditor("documents.page_refs", item.page_refs, [
    { key: "pages", label: "Pages", kind: "custom", render: (r, c) => pagesField(r, "pages", c) },
    { key: "title", label: "Title", kind: "text" },
    { key: "type", label: "Page type", kind: "custom", render: (r, c) => pageTypeField(r, "type", c) },
  ], { newItem: () => ({ pages: null }), addLabel: "+ Add page reference" }), () => {
    const refs = (item.page_refs || []).filter((r) => r.pages != null && r.pages !== "");
    if (refs.length > 1) item.page_refs = refs;
    else {
      delete item.page_refs;
      if (refs.length) {
        item.pages = refs[0].pages;
        if (refs[0].title) item.title = refs[0].title;
        if (refs[0].type) item.type = refs[0].type;
      }
    }
    notifyDirty();
    render();
  });
  render();
  return box;
}

// `document:` + `documents:` on one parent (ARM ResultDisplay, Documentation,
// ProgrammingCode): one list editor, written back as document: for one reference and
// documents: for several - the model accepts either, never both.
function documentRefsField(parent, viewKey, opts = {}) {
  const list = parent.documents ? [...parent.documents] : parent.document ? [parent.document] : [];
  const commit = () => {
    const filled = list.filter((d) => d && (refToText(d.ref) || d.pages != null || d.page_refs));
    delete parent.document; delete parent.documents;
    if (filled.length === 1) parent.document = filled[0];
    else if (filled.length > 1) parent.documents = filled;
  };
  const box = el("div", {}, [
    opts.hint ? el("div", { class: "field-hint", style: "margin-bottom:6px;" }, opts.hint) : null,
    documentRefListEditor(viewKey, list),
  ]);
  commitOnEdit(box, commit);
  return box;
}
