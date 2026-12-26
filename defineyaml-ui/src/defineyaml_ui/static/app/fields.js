// Field rows, live validation, where-clause editor, nested sub-forms (ARM result details).
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

// ---------------------------------------------------------------------------
// Field widgets - each takes (label, value, onChange, opts) and returns a .field-row
// ---------------------------------------------------------------------------

function fieldRow(label, control, hint) {
  return el("div", { class: "field-row" }, [el("label", {}, label), control, hint ? el("div", { class: "field-hint" }, hint) : null]);
}

// Live validation on a field row (or a table cell wrapper): `validate(value)` returns
// null when fine, a string for an error, or {msg, warn:true} for a softer amber flag.
// Re-runs on every input/change bubbling out of the row, reading the control's own value
// (so it doesn't need the item/key). Purely a visual aid - the server's pydantic pass is
// still what actually blocks a bad save.
function attachValidation(row, validate) {
  if (typeof validate !== "function") return row;
  const msg = el("div", { class: "field-error" });
  row.appendChild(msg);
  const run = () => {
    const input = row.querySelector("input, select, textarea");
    const value = !input ? "" : input.type === "checkbox" ? input.checked : input.value;
    const r = validate(value);
    const warn = !!r && typeof r === "object" && r.warn;
    row.classList.toggle("has-error", !!r && !warn);
    row.classList.toggle("has-warn", warn);
    msg.textContent = r ? r.msg || r : "";
  };
  row.addEventListener("input", run);
  row.addEventListener("change", run);
  row.revalidate = run; // for a check that depends on other fields (joinCommentCheck)
  run();
  return row;
}

// `translations: {field: {language: text}}` - obj's text in languages other than
// odm.language. `fields` is [[key, label]]. Rows are written to obj on every edit; a row
// without both a language and a text isn't. Collapsed while there are none; in a table
// cell it's a chip that opens the rows in a dialog.
function translationsField(obj, fields, ctx = {}) {
  const count = () => Object.values(obj.translations || {}).reduce((n, t) => n + Object.keys(t).length, 0);
  if (ctx.cell) {
    const chip = el("button", { class: "origin-chip", type: "button", title: "Edit translations" });
    const label = () => {
      chip.textContent = count() ? `${count()} translation${count() === 1 ? "" : "s"}` : "+ translate";
      chip.classList.toggle("empty", !count());
    };
    chip.onclick = () => openModal(`Translations - ${obj.name || obj.code || ""}`, () => translationRows(obj, fields, () => {}), label);
    label();
    return chip;
  }
  const summary = el("summary", {});
  const label = () => (summary.textContent = count() ? `Translations (${count()})` : "Translations");
  label();
  return el("details", { class: "translations", open: count() ? "" : null }, [summary, translationRows(obj, fields, label)]);
}

function translationRows(obj, fields, onChange) {
  const rows = [];
  for (const [field, texts] of Object.entries(obj.translations || {}))
    for (const [language, text] of Object.entries(texts)) rows.push({ field, language, text });
  const labels = Object.fromEntries(fields);
  const box = el("div", { class: "translation-rows" });
  let checks = [];
  // Which rows can't be saved, and why - re-said on every edit.
  const check = () => {
    const seen = new Set();
    rows.forEach((r, i) => {
      const lang = r.language.trim();
      const id = `${r.field} ${lang.toLowerCase()}`;
      checks[i].textContent = !lang || !r.text ? "Needs a language and a text - not saved yet."
        : seen.has(id) ? "One text per language - this one isn't saved."
        : !obj[r.field] ? `${labels[r.field] || r.field} is empty - write it first.`
        : "";
      if (lang && r.text) seen.add(id);
    });
  };
  const commit = () => {
    const out = {};
    for (const r of rows) {
      const lang = r.language.trim();
      if (!lang || !r.text) continue;
      const texts = (out[r.field] ||= {});
      if (!Object.keys(texts).some((k) => k.toLowerCase() === lang.toLowerCase())) texts[lang] = r.text;
    }
    if (Object.keys(out).length) obj.translations = out;
    else delete obj.translations;
    check();
    onChange();
    notifyDirty();
  };
  const render = () => {
    clear(box);
    checks = [];
    rows.forEach((r, i) => {
      const n = `Translation ${i + 1}`;
      const field = el("select", { "aria-label": `${n} field`, onchange: (e) => { r.field = e.target.value; commit(); render(); } },
        [...new Set([...fields.map(([k]) => k), r.field])].map((k) => el("option", { value: k }, labels[k] || k)));
      field.value = r.field;
      const language = el("input", { type: "text", class: "translation-language", "aria-label": `${n} language`, placeholder: "lt, en-GB", oninput: (e) => { r.language = e.target.value; commit(); } });
      language.value = r.language;
      const text = el(r.field === "description" ? "textarea" : "input", { type: "text", "aria-label": `${n} text`, placeholder: "Text", oninput: (e) => { r.text = e.target.value; commit(); } });
      text.value = r.text;
      checks.push(el("div", { class: "field-error" }));
      box.appendChild(el("div", { class: "translation-row" }, [
        field, language, text,
        el("button", { class: "row-remove", type: "button", "aria-label": `Remove ${n.toLowerCase()}`, onclick: () => { rows.splice(i, 1); commit(); render(); } }, "✕"),
        checks[i],
      ]));
    });
    box.appendChild(el("button", { class: "row-add", type: "button", onclick: () => { rows.push({ field: fields[0][0], language: "", text: "" }); render(); box.querySelectorAll(".translation-language")[rows.length - 1].focus(); } }, "+ Add translation"));
    check();
  };
  render();
  return box;
}

// A few reusable validators for the field specs / *Field opts.
function requiredField(label) {
  return (v) => (v == null || String(v).trim() === "" ? `${label} is required` : null);
}
function maxLenField(label, max) {
  return (v) => (v && String(v).length > max ? { warn: true, msg: `${String(v).length} chars - over the ${max}-char limit` } : null);
}

// The datasets a where clause's conditions test, from each `DATASET.VARIABLE` reference -
// the same count the build makes (core xml_emit._where_clause_def). An oid:LITERAL
// condition shows no dataset here, so it isn't counted (the build still counts it when
// the tree defines that OID).
function conditionDatasets(conditions) {
  const names = new Set();
  for (const c of Array.isArray(conditions) ? conditions : []) {
    const v = c && typeof c.variable === "string" ? c.variable.trim() : "";
    if (v.includes(".")) names.add(v.split(".")[0].trim().toUpperCase());
  }
  return [...names].sort();
}
// Define-XML requires a join comment on a where clause that tests more than one dataset.
// `getConditions()` is read at check time, so the field can re-check as conditions change.
function joinCommentCheck(getConditions) {
  return (v) => {
    const ds = conditionDatasets(getConditions());
    if (ds.length < 2 || (v && String(v).trim())) return null;
    return `These conditions use ${ds.length} datasets (${ds.join(", ")}) - add a comment explaining how they are joined`;
  };
}
// Re-run `row`'s validation whenever anything inside `scope` changes - including the
// add/remove/move buttons of a list editor, which mutate the list on click.
// A comma-separated list field's value as validators see it: attachValidation passes the
// input's raw text, a direct call may pass the parsed array.
function splitList(v) {
  return Array.isArray(v) ? v : String(v || "").split(",").map((x) => x.trim()).filter(Boolean);
}
function revalidateOnEdit(scope, row) {
  for (const ev of ["input", "change", "click"]) scope.addEventListener(ev, () => row.revalidate && row.revalidate());
}

// The condition list of a where clause - shared by named where clauses and a value-list
// entry's own (inline) conditions, so both read and behave the same.
// The Values column is the where clause builder (where-builder.js): it suggests the
// variable's codes from its codelist or its standard's CT, and a preview line reads the
// whole clause back in words.
function whereConditionsEditor(viewKey, conditions) {
  whereValuesCache = new Map(); // a codelist edited since the last view is re-read
  const preview = whereClausePreview(conditions);
  const editor = toggleableListEditor(
    viewKey,
    conditions,
    [
      { key: "variable", label: "Variable", kind: "ref", hint: "DATASET.VARIABLE (e.g. ADLB.PARAMCD), or oid:LITERAL.", suggest: () => itemRefList(), validate: itemRefCheck },
      { key: "comparator", label: "Comparator", kind: "select", options: ["EQ", "NE", "LT", "LE", "GT", "GE", "IN", "NOTIN"], required: true },
      { key: "values", label: "Values", kind: "custom", hint: "Suggested from the variable's codelist (or its standard's CT). A second value switches EQ/NE to IN/NOTIN.", render: (item, ctx) => whereValuesCell(item, ctx) },
    ],
    { newItem: () => ({ variable: "", comparator: "EQ", values: [] }), addLabel: "+ Add condition", summary: (item) => `${refToText(item.variable) || "?"} ${item.comparator || ""} ${(item.values || []).join(",")}` }
  );
  const box = el("div", { class: "where-builder" }, [editor, preview]);
  // Rows re-render on add/remove/move; reading the list again keeps the preview current.
  for (const ev of ["input", "change", "click", "where-change"]) box.addEventListener(ev, () => setTimeout(preview.refresh, 0));
  return box;
}
// The "Applies when" sub-form for a `where:` field - a named where clause (a string
// ref), or conditions written in place (a list), plus "all records" (no `where:` at all)
// when `opts.optional` (an ARM analysis dataset). A radio switches between them; each
// side's last value is kept for the session, so flipping back loses nothing.
// `opts.commentKey` names the sibling field holding the join comment of written-in-place
// conditions (a value-list entry's `comment:`) - core ignores it for a named where clause
// (that one carries its own), so it's shown only for in-place conditions, or when a stale
// value is there to clean up. Without one (ARM), in-place conditions spanning datasets
// can't be documented at all, so they're flagged with a pointer to a named where clause.
function whereEditor(item, opts = {}) {
  const box = el("div", { class: "where-editor" });
  // "any" = where: {any: [...]} - several def:WhereClauseRef on one ItemRef, a logical OR
  // (Define-XML 2.1 §5.3.9.2.1). Value lists only (opts.allowAny); branches don't nest.
  const isAny = (w) => w != null && typeof w === "object" && !Array.isArray(w) && Array.isArray(w.any);
  const modeOf = () =>
    Array.isArray(item.where) ? "inline" : isAny(item.where) ? "any" : item.where == null && opts.optional ? "all" : "named";
  const kept = {
    named: modeOf() === "named" ? item.where : "",
    inline: modeOf() === "inline" ? item.where : [],
    any: modeOf() === "any" ? item.where : null,
  };
  const group = `where-mode-${Math.random().toString(36).slice(2)}`;
  const radio = (mode, label) =>
    el("label", { class: "radio" }, [
      el("input", { type: "radio", name: group, value: mode, ...(modeOf() === mode ? { checked: "" } : {}), onchange: () => {
        const cur = modeOf();
        if (cur !== "all") kept[cur] = item.where;
        if (mode === "all") delete item.where;
        else if (mode === "any" && !kept.any) {
          // Seed the first alternative with what was there.
          const first = cur === "inline" ? kept.inline : cur === "named" ? kept.named || "" : "";
          item.where = kept.any = { any: [first, ""] };
        } else item.where = kept[mode];
        notifyDirty();
        render();
      } }),
      label,
    ]);
  const body = el("div", {});
  const render = () => {
    clear(body);
    const mode = modeOf();
    if (mode === "inline") {
      body.appendChild(whereConditionsEditor(opts.viewKey, item.where));
      if (opts.commentKey) {
        const comment = refField("Join comment", item[opts.commentKey], (v) => (item[opts.commentKey] = v), { hint: JOIN_COMMENT_HINT, validate: joinCommentCheck(() => item.where), onPicker: openCommentPicker });
        comment.style.marginTop = "14px";
        body.appendChild(comment);
        revalidateOnEdit(body, comment);
      } else {
        const note = el("div", { class: "field-error", style: "margin-top:6px;" });
        const update = () => {
          const ds = conditionDatasets(item.where);
          note.textContent = ds.length > 1 ? `These conditions use ${ds.length} datasets (${ds.join(", ")}), which needs a join comment - make them a named where clause and add the comment there` : "";
        };
        for (const ev of ["input", "change", "click"]) body.addEventListener(ev, update);
        update();
        body.appendChild(note);
      }
    } else if (mode === "any") {
      const branches = item.where.any;
      body.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" },
        "Applies when any one alternative matches - each becomes its own def:WhereClauseRef (logical OR)."));
      branches.forEach((_, i) => {
        // whereEditor reads and writes holder.where; route that to the branch slot.
        const holder = { get where() { return branches[i]; }, set where(v) { branches[i] = v; } };
        const remove = el("button", {
          class: "row-remove", type: "button", disabled: branches.length < 2 || null,
          onclick: () => { branches.splice(i, 1); notifyDirty(); render(); },
        }, "✕ remove alternative");
        body.appendChild(el("fieldset", {}, [
          el("legend", {}, `Alternative ${i + 1}`),
          whereEditor(holder, { viewKey: opts.viewKey, label: "Matches when" }),
          remove,
        ]));
      });
      body.appendChild(el("button", { class: "row-add", type: "button", onclick: () => { branches.push(""); notifyDirty(); render(); } }, "+ Add alternative"));
      if (opts.commentKey) {
        const inlineConds = () => branches.filter(Array.isArray).flat();
        const comment = refField("Join comment", item[opts.commentKey], (v) => (item[opts.commentKey] = v), { hint: JOIN_COMMENT_HINT + " Applies to the inline alternatives.", validate: joinCommentCheck(inlineConds), onPicker: openCommentPicker });
        comment.style.marginTop = "14px";
        body.appendChild(comment);
        revalidateOnEdit(body, comment);
      }
    } else if (mode === "named") {
      body.appendChild(refField("Where clause", item.where, (v) => (item.where = v), { hint: "Name of a where clause under whereclauses/ (e.g. alt-week4), or oid:LITERAL. Its join comment, if needed, goes on that where clause. Double-click to search or create.", suggestions: (state.itemsByKind.whereclauses || []).map((w) => w.key), onPicker: openWhereClausePicker }));
      if (opts.commentKey && item[opts.commentKey]) {
        body.appendChild(refField("Join comment", item[opts.commentKey], (v) => (item[opts.commentKey] = v), { validate: (v) => (v ? { warn: true, msg: "Not used with a named where clause - clear it, or put it on the where clause itself" } : null) }));
      }
    }
  };
  const choices = [
    opts.optional ? radio("all", "all records") : null,
    radio("named", "a named where clause matches"),
    radio("inline", "these conditions match"),
    opts.allowAny ? radio("any", "any of several alternatives") : null,
  ];
  box.appendChild(el("div", { class: "field-row" }, [el("label", {}, opts.label || "Applies when"), el("div", { class: "radio-group" }, choices)]));
  box.appendChild(body);
  render();
  return box;
}

// An optional nested object (`documentation:`, `programming_code:`, a single
// `document:`) edited through plain fields: the fields write into `obj`, and `commit()`
// - run after every edit inside the sub-form - attaches it to `parent[key]`, or removes
// the key once every field is blank again, so an untouched sub-form never saves an empty
// `{}` (or an object the model would reject for a missing required field).
function lazyObject(parent, key) {
  const obj = parent[key] && typeof parent[key] === "object" ? parent[key] : {};
  const blank = (v) => v == null || v === "" || (Array.isArray(v) && !v.length) || (typeof v === "object" && !Array.isArray(v) && Object.values(v).every(blank));
  const commit = () => {
    for (const k of Object.keys(obj)) if (blank(obj[k])) delete obj[k];
    if (blank(obj)) delete parent[key];
    else parent[key] = obj;
  };
  return { obj, commit };
}
// An optional list field (`subclasses:`, `documents:`, ...): the list editor works on
// `list`, and `commit()` attaches it to `parent[key]` while it has items and deletes the
// key when it's empty - so opening and saving an object never adds a `key: []` line.
function optionalList(parent, key) {
  const list = Array.isArray(parent[key]) ? parent[key] : [];
  const commit = () => {
    if (list.length) parent[key] = list;
    else delete parent[key];
  };
  return { list, commit };
}
function commitOnEdit(scope, commit) {
  for (const ev of ["input", "change", "click"]) scope.addEventListener(ev, commit);
}

// An analysis result's `documentation:` (where the method is described) and
// `programming_code:` (the program that produced it - code pasted here, references to
// submitted program files, or both: ARM 1.0 §5.3.9 "and/or").
function armDocumentationFields(result) {
  const { obj, commit } = lazyObject(result, "documentation");
  const box = el("fieldset", {}, [
    el("legend", {}, "Documentation"),
    textareaField("Description", obj.description, (v) => (obj.description = v), { hint: "How the analysis is done, or where it's described (e.g. See SAP section 9.2)." }),
    translationsField(obj, [["description", "Description"]]),
    documentRefsField(obj, "analysis_results.documentation.documents", { hint: "Optional: the documents describing it (e.g. the SAP)." }),
  ]);
  commitOnEdit(box, commit);
  return box;
}
function armProgrammingCodeFields(result) {
  const { obj, commit } = lazyObject(result, "programming_code");
  const box = el("fieldset", {}, [
    el("legend", {}, "Programming code"),
    el("div", { class: "field-hint", style: "margin-bottom:8px;" }, "The code itself, the submitted program file(s), or both."),
    textField("Context", obj.context, (v) => (obj.context = v), { hint: "Language and version, e.g. SAS 9.4 or R 4.4." }),
    textareaField("Code", obj.code, (v) => (obj.code = v), { code: true }),
    el("h4", { class: "sub-heading" }, "Program files"),
    documentRefsField(obj, "analysis_results.programming_code.documents", { hint: "The submitted program files, from documents.yaml, by name." }),
  ]);
  commitOnEdit(box, commit);
  return box;
}

// Everything under one analysis result besides its scalar fields: the datasets it reads
// (each with its variables and an optional subset), the join comment those need when
// there's more than one, documentation and programming code.
function armResultDetails(result) {
  if (!result.datasets) result.datasets = [];
  const box = el("div", {});
  box.appendChild(translationsField(result, [["description", "Description"]]));
  box.appendChild(el("h4", { class: "sub-heading" }, "Analysis datasets"));
  box.appendChild(
    toggleableListEditor(
      "analysis_results.datasets",
      result.datasets,
      [
        { key: "dataset", label: "Dataset", kind: "ref", hint: "Dataset name, e.g. ADLB.", validate: requiredField("Dataset"), suggest: () => datasetNameList() },
        {
          key: "variables", label: "Variables", kind: "stringlist", hint: "Comma-separated variables of this dataset used in the analysis, e.g. AVAL, CHG. May be left empty.",
          validate: (v, ds) => {
            const known = variablesOf(refToText(ds.dataset));
            // {oid: ...} entries (value-level or shared items) aren't names to check
            const names = splitList(v).map(refToText).filter((n) => !n.startsWith("oid:"));
            const missing = known.length ? names.filter((n) => !known.includes(n)) : [];
            return missing.length ? { warn: true, msg: `Not variables of ${refToText(ds.dataset)}: ${missing.join(", ")}` } : null;
          },
        },
      ],
      {
        newItem: () => ({ dataset: "", variables: [] }),
        addLabel: "+ Add analysis dataset",
        summary: (ds) => [refToText(ds.dataset) || "?", (ds.variables || []).map(refToText).join(", ")].filter(Boolean).join(": "),
        extra: (ds) => whereEditor(ds, { viewKey: "analysis_results.datasets.where", optional: true, label: "Records used" }),
      }
    )
  );
  const none = el("div", { class: "field-error" });
  const updateNone = () => (none.textContent = (result.datasets || []).length ? "" : "A result needs at least one analysis dataset - define.xml requires one (arm:AnalysisDatasets).");
  for (const ev of ["input", "change", "click"]) box.addEventListener(ev, updateNone);
  updateNone();
  box.appendChild(none);
  const join = refField("Join comment", result.join_comment, (v) => (result.join_comment = v), {
    hint: "Needed only when the result uses more than one dataset: say how their records are matched (e.g. by USUBJID).",
    onPicker: openCommentPicker,
    validate: (v) => ((result.datasets || []).length > 1 && !(v && String(v).trim()) ? `This result uses ${result.datasets.length} datasets - add a comment explaining how they are joined` : null),
  });
  join.style.marginTop = "14px";
  box.appendChild(join);
  revalidateOnEdit(box, join);
  box.appendChild(armDocumentationFields(result));
  box.appendChild(armProgrammingCodeFields(result));
  return box;
}
