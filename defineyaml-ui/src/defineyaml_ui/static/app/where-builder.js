// Where clause builder: the Values cell of a condition row and the clause preview.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.
//
// The values a condition can test come from GET /api/where/values (where_values.py):
// the variable's codelist in this tree (a linked one's source decodes), else the CT
// codelist its attached standard names for it, else free text. CodedValue matching is
// case-sensitive, as in ODM.

const MULTI_COMPARATORS = { EQ: "IN", NE: "NOTIN" }; // single -> its several-values form
const ORDERING_COMPARATORS = ["LT", "LE", "GT", "GE"];
const COMPARATOR_WORDS = { EQ: "=", NE: "≠", LT: "<", LE: "≤", GT: ">", GE: "≥", IN: "in", NOTIN: "not in" };

// variable text -> Promise of the /api/where/values answer. Cleared each time a
// condition list is built, so a codelist edited meanwhile is picked up.
let whereValuesCache = new Map();
function whereValues(variable) {
  const key = (variable || "").trim();
  if (!key || key.startsWith("oid:")) return Promise.resolve(null);
  if (!whereValuesCache.has(key)) {
    whereValuesCache.set(key, apiGet(`/api/where/values?variable=${encodeURIComponent(key)}`).catch(() => null));
  }
  return whereValuesCache.get(key);
}

// The checks the builder shows on one condition: values outside the codelist (amber),
// several values with a single-value comparator (red - the model rejects it), an
// ordering comparator on a coded text variable (amber).
function conditionProblems(cond, info) {
  const values = cond.values || [];
  const out = [];
  if (values.length > 1 && !["IN", "NOTIN"].includes(cond.comparator)) {
    out.push({ msg: `${values.length} values need IN or NOT IN`, warn: false });
  }
  if (info && info.terms && info.terms.length) {
    const codes = new Set(info.terms.map((t) => t.code));
    const off = values.filter((v) => !codes.has(v));
    if (off.length) {
      const where = info.codelist.source === "standard" ? `CT ${info.codelist.name}` : `codelist ${info.codelist.name}`;
      out.push({ msg: `Not in ${where}: ${off.join(", ")} (codes are case-sensitive)`, warn: true });
    }
  }
  if (info && info.type === "text" && ORDERING_COMPARATORS.includes(cond.comparator) && info.terms && info.terms.length) {
    out.push({ msg: `${cond.comparator} on coded text compares spellings, not order`, warn: true });
  }
  if (info && !info.found && info.message) out.push({ msg: info.message, warn: true });
  return out;
}

// The comparator <select> of the same table row, so switching EQ -> IN shows at once.
function syncComparatorControl(box, cond) {
  const row = box.closest("tr");
  const select = row && row.querySelector("td[data-col=comparator] select");
  if (select && select.value !== cond.comparator) select.value = cond.comparator;
}

// One condition's Values: the chosen values as chips (✕ removes), an input suggesting
// the variable's codes (with decodes), and "☰" to tick values from the whole list.
// Adding a second value to EQ/NE switches the comparator to IN/NOT IN.
function whereValuesCell(cond, ctx = {}) {
  const box = el("div", { class: `where-values${ctx.cell ? "" : " field-row"}` });
  const listId = `wv-${Math.random().toString(36).slice(2)}`;
  let info = null;
  if (!Array.isArray(cond.values)) cond.values = [];

  const setValues = (values) => {
    cond.values = [...new Set(values.map((v) => String(v).trim()).filter((v) => v !== ""))];
    if (cond.values.length > 1 && MULTI_COMPARATORS[cond.comparator]) {
      cond.comparator = MULTI_COMPARATORS[cond.comparator];
      syncComparatorControl(box, cond);
    }
    notifyDirty();
    render();
    // Tell the clause preview (and anything else around) that the condition changed.
    box.dispatchEvent(new Event("where-change", { bubbles: true }));
  };
  const decodeOf = (code) => {
    const t = info && info.terms && info.terms.find((x) => x.code === code);
    return t && t.decode && t.decode !== code ? t.decode : null;
  };

  const input = el("input", {
    type: "text", class: "where-values-input", list: listId, placeholder: ctx.cell ? "Values" : "Add a value",
    onkeydown: (e) => {
      if (e.key === "Enter" || e.key === ",") {
        e.preventDefault();
        if (input.value.trim()) setValues([...cond.values, ...input.value.split(",")]);
        input.value = "";
        input.focus();
      } else if (e.key === "Backspace" && !input.value && cond.values.length) {
        setValues(cond.values.slice(0, -1));
        input.focus();
      }
    },
    // Picking from the datalist fires `change` with a whole code - take it.
    onchange: () => {
      if (input.value.trim()) setValues([...cond.values, ...input.value.split(",")]);
      input.value = "";
    },
  });
  const datalist = el("datalist", { id: listId });
  const pickBtn = el("button", { class: "secondary where-values-pick", type: "button", title: "Pick values from the codelist", onclick: () => openWhereValuesPicker(cond, info, setValues) }, "☰");
  const chips = el("span", { class: "where-values-chips" });
  const note = el("div", { class: "field-error where-values-note" });
  const source = el("div", { class: "field-hint where-values-source" });

  function render() {
    clear(chips);
    for (const v of cond.values) {
      const d = decodeOf(v);
      chips.appendChild(el("span", { class: "value-chip", title: d || v }, [
        el("span", {}, d ? `${v} · ${d}` : v),
        el("button", { type: "button", class: "value-chip-x", title: `Remove ${v}`, onclick: () => setValues(cond.values.filter((x) => x !== v)) }, "✕"),
      ]));
    }
    clear(datalist);
    for (const t of (info && info.terms) || []) {
      if (!cond.values.includes(t.code)) datalist.appendChild(el("option", { value: t.code }, t.decode && t.decode !== t.code ? t.decode : null));
    }
    pickBtn.disabled = !(info && info.terms && info.terms.length) || null;
    const problems = conditionProblems(cond, info);
    const hard = problems.some((p) => !p.warn);
    box.classList.toggle("has-error", hard);
    box.classList.toggle("has-warn", !hard && problems.length > 0);
    note.textContent = problems.map((p) => p.msg).join(" · ");
    source.textContent = !info
      ? ""
      : info.terms && info.terms.length
        ? `${info.terms.length} values from ${info.codelist.source === "standard" ? `CT ${info.codelist.name} (${info.codelist.standard || "standard"} - not yet a codelist in this tree)` : `codelist ${info.codelist.name}`}`
        : info.message || "";
    box.title = source.textContent;
  }

  async function load() {
    const variable = refToText(cond.variable);
    info = await whereValues(variable);
    if (refToText(cond.variable) === variable) render(); // ignore a stale answer
  }

  if (!ctx.cell) box.appendChild(el("label", {}, "Values"));
  box.appendChild(el("div", { class: "where-values-line" }, [chips, input, pickBtn, datalist]));
  box.appendChild(note);
  if (!ctx.cell) box.appendChild(source);
  render();
  load();
  // Re-read the options when this row's variable or comparator changes.
  setTimeout(() => {
    const row = box.closest("tr") || box.closest(".card") || box.parentElement;
    if (!row) return;
    row.addEventListener("change", (e) => {
      if (box.contains(e.target)) return;
      load();
      render();
    });
  }, 0);
  return box;
}

// Tick values from the variable's whole list (filterable) - for IN / NOT IN.
function openWhereValuesPicker(cond, info, setValues) {
  if (!info || !info.terms || !info.terms.length) return;
  const chosen = new Set(cond.values);
  const offList = cond.values.filter((v) => !info.terms.some((t) => t.code === v));
  const where = info.codelist.source === "standard" ? `CT ${info.codelist.name}` : info.codelist.name;
  openModal(`Values - ${refToText(cond.variable)} (${where})`, (close) => {
    const body = el("div", { class: "where-values-picker" });
    const rows = el("div", { class: "where-values-picker-rows" });
    const filter = el("input", { type: "search", placeholder: "Filter codes and decodes", oninput: () => draw() });
    const draw = () => {
      clear(rows);
      const q = filter.value.trim().toLowerCase();
      for (const t of info.terms) {
        if (q && !`${t.code} ${t.decode || ""}`.toLowerCase().includes(q)) continue;
        const cb = el("input", { type: "checkbox", ...(chosen.has(t.code) ? { checked: "" } : {}), onchange: () => (cb.checked ? chosen.add(t.code) : chosen.delete(t.code)) });
        rows.appendChild(el("label", { class: "where-values-picker-row" }, [cb, el("code", {}, t.code), t.decode && t.decode !== t.code ? el("span", { class: "field-hint" }, t.decode) : null]));
      }
    };
    body.appendChild(filter);
    body.appendChild(rows);
    if (offList.length) body.appendChild(el("div", { class: "field-hint" }, `Kept, not in the list: ${offList.join(", ")}`));
    body.appendChild(el("div", { class: "dialog-buttons" }, [
      el("button", { class: "secondary", type: "button", onclick: () => { chosen.clear(); offList.length = 0; draw(); } }, "Clear"),
      el("button", { class: "primary", type: "button", onclick: () => {
        setValues([...offList, ...info.terms.map((t) => t.code).filter((c) => chosen.has(c))]);
        close();
      } }, "Use these values"),
    ]));
    draw();
    setTimeout(() => filter.focus(), 0);
    return body;
  });
}

// A plain-language reading of a whole condition list, e.g.
// `ADLB.PARAMCD = "ALT" (Alanine Aminotransferase) AND ADLB.AVISITN in (4, 8)`.
function whereClausePreview(conditions) {
  const line = el("div", { class: "where-preview" });
  const draw = async () => {
    const parts = await Promise.all((conditions || []).map(async (c) => {
      const variable = refToText(c.variable) || "?";
      const info = await whereValues(variable);
      const shown = (c.values || []).map((v) => {
        const t = info && info.terms && info.terms.find((x) => x.code === v);
        return t && t.decode && t.decode !== v ? `"${v}" (${t.decode})` : `"${v}"`;
      });
      const op = COMPARATOR_WORDS[c.comparator] || c.comparator || "?";
      const rhs = ["IN", "NOTIN"].includes(c.comparator) ? `(${shown.join(", ")})` : shown.join(", ") || "?";
      return `${variable} ${op} ${rhs}`;
    }));
    line.textContent = parts.length ? `Applies when ${parts.join("  AND  ")}` : "No conditions yet - the clause matches nothing until one is added.";
  };
  line.refresh = draw;
  draw();
  return line;
}
