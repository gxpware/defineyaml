// Shared field specs per object kind.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.


// ---------------------------------------------------------------------------
// Shared field specs
// ---------------------------------------------------------------------------

// Data types, origin types/sources, standard types/statuses and method types come from
// ENUMS (/api/schema/enums -> core ct.py, tested against the XSD) - never hard-coded here.

// `hints` (optional): { VARNAME: { codelist: [...], role: [...], sources: [...] } } from
// the attached standards that describe this dataset - drives the datalist on Codelist and
// Role and the "ⓘ Standard" info field.
function variableFieldSpecs(hints) {
  const entryFor = (item) => (hints && item.name ? hints[item.name.trim().toUpperCase()] : null);
  const listFor = (item, field) => {
    const h = entryFor(item);
    return h ? h[field] || [] : [];
  };
  // Column order = how often a column is filled in practice: identity and type first,
  // then the references a reviewer checks, then the rare ones. `hidden` = off by default
  // in the table (the user's ⚙ Columns choice overrides); the details editor shows all.
  const specs = [
    { key: "name", label: "Name", kind: "text", validate: (v) => requiredField("Name")(v) || variableNameWarnings(v) },
    {
      key: "label", label: "Label", kind: "text",
      validate: (v) => requiredField("Label")(v) || maxLenField("Label", 40)(v),
      hint: "Variable labels are capped at 40 characters in xpt v5.",
    },
    {
      key: "type", label: "Type", kind: "select", options: (item) => enumOptions(ENUMS.data_types, item.type),
      validate: (v) => requiredField("Type")(v) || (v && ENUMS.data_types.length && !ENUMS.data_types.includes(v)
        ? { warn: true, msg: `"${v}" is ODM-valid but not a Define-XML 2.1 data type` } : null),
    },
    { key: "length", label: "Length", kind: "number" },
    { key: "translations", label: "Translations", kind: "custom", hidden: true, render: (item, ctx) => translationsField(item, [["label", "Label"]], ctx) },
    {
      key: "codelist", label: "Codelist", kind: "ref",
      hint: "Reference by name, or oid:LITERAL. Double-click to search existing codelists or create a new one.",
      suggest: hints ? (item) => listFor(item, "codelist") : undefined,
      validate: hints ? (v, item) => codelistStandardCheck(v, entryFor(item)) : undefined,
      picker: (text, setValue) => openCodelistPicker(text, setValue),
    },
    { key: "origin", label: "Origin", kind: "custom", render: (item, ctx) => originField(item, ctx) },
    { key: "mandatory", label: "Mandatory", kind: "checkbox" },
    { key: "role", label: "Role", kind: "text", suggest: hints ? (item) => listFor(item, "role") : undefined },
    {
      key: "role_codelist", label: "Role Codelist", kind: "ref", hidden: true,
      hint: "ItemRef/@RoleCodeListOID - the codelist defining the Role values. Double-click to search codelists.",
      picker: (text, setValue) => openCodelistPicker(text, setValue),
    },
    {
      key: "method", label: "Method", kind: "ref",
      hint: "Reference by path under methods/ (e.g. adsl/trtsdt), or oid:LITERAL. Double-click to search existing methods or create a new one.",
      picker: (text, setValue) => openMethodPicker(text, setValue),
    },
    {
      key: "comment", label: "Comment", kind: "ref",
      hint: "Reference by path under comments/ (e.g. adsl__usubjid), or oid:LITERAL. Double-click to search existing comments or create a new one.",
      picker: (text, setValue) => openCommentPicker(text, setValue),
    },
    {
      key: "valuelist", label: "Value List", kind: "ref",
      hint: "VARIABLE (a value list for this dataset) or DATASET.VARIABLE, from valuelists/.",
      suggest: () => valuelistRefList(state.selection && state.selection.kind === "datasets" ? state.working.name : null),
    },
    { key: "display_format", label: "Display Format", kind: "text" },
    { key: "significant_digits", label: "Significant Digits", kind: "number" },
    { key: "sas_field_name", label: "SAS Field Name", kind: "text", hidden: true, hint: "Defaults to Name if left blank.", validate: (v) => variableNameWarnings(v) },
    { key: "same_as", label: "Same As (alias target)", kind: "ref", hidden: true, hint: "DATASET.VARIABLE this variable shares its definition with.", suggest: () => itemRefList(), validate: itemRefCheck },
    {
      key: "aliases", label: "Aliases", kind: "custom", hidden: true,
      render: (item, ctx) => aliasesField(item, ctx, { hint: "ItemDef/Alias - e.g. Context SAS carrying the full SAS name when it is longer than 8 characters (Define-XML 2.1 §4.3.3.6)." }),
    },
    { key: "is_non_standard", label: "Non-standard", kind: "yesonly", hidden: true, hint: "def:IsNonStandard - a sponsor-defined variable that isn't part of the standard." },
    { key: "has_no_data", label: "No data", kind: "yesonly", hidden: true, hint: "def:HasNoData - the variable is submitted, but has no values." },
    { key: "oid", label: "OID override", kind: "oid", hidden: true },
  ];
  if (hints) {
    // Next to Codelist: the standard's definition is what its amber check compares against.
    specs.splice(specs.findIndex((x) => x.key === "origin"), 0, { key: "__standard", label: "Standard", kind: "custom", render: (item, ctx) => standardInfoField(entryFor(item), ctx) });
  }
  return specs;
}

// The "ⓘ Standard" cell/field on a variable: a chip when an attached standard describes
// it (click → overlay with every field the standard carries), nothing when it doesn't.
function standardInfoField(entry, ctx = {}) {
  const box = el("div", ctx.cell ? {} : { class: "field-row" });
  if (!ctx.cell) box.appendChild(el("label", {}, "Standard"));
  const sources = (entry && entry.sources) || [];
  if (!sources.length) {
    if (!ctx.cell) box.appendChild(el("span", { class: "field-hint" }, "not in an attached standard"));
    return box;
  }
  const s0 = sources[0];
  box.appendChild(
    el("button", {
      class: "origin-chip", type: "button", title: `Show standard definition - ${sources.map((s) => `${s.standard}/${s.unit}`).join(", ")}`,
      onclick: () => openStandardVariableOverlay(sources),
    // In a table cell the unit is the same on every row (the dataset's), so just the standard.
    }, `ⓘ ${s0.standard}${ctx.cell ? "" : "/" + s0.unit}${s0.template ? " (≈" + s0.name + ")" : ""}${sources.length > 1 ? "  +" + (sources.length - 1) : ""}`)
  );
  return box;
}

function openStandardVariableOverlay(sources) {
  const s0 = sources[0];
  openModal(`${s0.name} - standard definition`, () => {
    const body = el("div", {});
    for (const s of sources) {
      const rows = [
        ["Standard", `${s.standard} / ${s.unit}`],
        ["Variable", s.name + (s.template ? "  (templated - matched by digit pattern)" : "")],
        ["Label", s.label || "-"],
        ["Type", s.type || "-"],
        ["Core", s.mandatory ? "Required / Expected" : "Permissible"],
        ["Role", s.role || "- (not in this standard)"],
        ["Codelist", s.codelist || "-"],
      ];
      const tbl = el("table", { class: "rows", style: "margin-bottom:10px;" },
        rows.map(([k, v]) => el("tr", {}, [
          el("td", { style: "font-weight:600;color:var(--text-dim);white-space:nowrap;" }, k),
          el("td", {}, v),
        ]))
      );
      body.appendChild(tbl);
      if (s.description) body.appendChild(el("div", { class: "field-hint", style: "white-space:pre-wrap;margin-bottom:14px;" }, s.description.replace(/\\n/g, "\n")));
    }
    return body;
  });
}

// A variable's def:Origin list, whichever shape `origin:` has (one mapping, or a list
// when there's more than one - core models/dataset.py), and the inverse: write back the
// shape the model expects (deleted / a mapping / a list).
function originList(item) {
  if (!item.origin) return [];
  return Array.isArray(item.origin) ? item.origin : [item.origin];
}
function setOrigins(item, list) {
  if (!list.length) delete item.origin;
  else item.origin = list.length === 1 ? list[0] : list;
}

// One origin's fields. The model keeps a Predecessor's DATASET.VARIABLE in `source:` and
// every other type's text in `description:` (exactly one, by type), so one text field
// shows, labelled for the type, and changing the type moves the text across.
function originFields(o) {
  const box = el("div", {});
  const textBox = el("div", {});
  const renderText = () => {
    clear(textBox);
    if (o.type === "Predecessor") {
      textBox.appendChild(textField("Predecessor", o.source, (v) => (o.source = v), { hint: "The dataset.variable it's copied from, e.g. DM.STUDYID." }));
    } else {
      textBox.appendChild(textField("Description", o.description, (v) => (o.description = v), { hint: "Optional clarification, e.g. “EDC System” or “From central lab”." }));
    }
    textBox.appendChild(translationsField(o, [o.type === "Predecessor" ? ["source", "Predecessor"] : ["description", "Description"]]));
  };
  box.appendChild(selectField("Origin Type", o.type, enumOptions(ENUMS.origin_types, o.type), (v) => {
    const text = o.type === "Predecessor" ? o.source : o.description;
    delete o.source; delete o.description;
    o.type = v;
    const key = v === "Predecessor" ? "source" : "description";
    if (text) o[key] = text;
    const translated = o.translations && (o.translations.source || o.translations.description);
    if (translated) o.translations = { [key]: translated };
    renderText();
  }, { required: true }));
  renderText();
  box.appendChild(textBox);
  const pageRule = () =>
    o.type === "Collected" && ["Investigator", "Subject"].includes(o.data_source) && !o.document && !o.documents
      ? { warn: true, msg: "A Collected origin from the Investigator or Subject should cite its CRF page" }
      : null;
  box.appendChild(selectField("Source", o.data_source, ENUMS.origin_sources, (v) => (o.data_source = v), { hint: "Who provided the value (def:Origin/@Source). SDTM/ADaM: required except Predecessor; ADaM Derived/Assigned: Sponsor; SEND: not used." }));
  // One document: the flat document:/pages:/pages_title: shorthand. Several (def:DocumentRef
  // is unbounded): documents: [{ref, pages, title}] - never both.
  const docBox = el("div", {});
  const renderDocs = () => {
    clear(docBox);
    if (o.documents) {
      docBox.appendChild(el("label", { class: "sub-heading" }, "Documents"));
      docBox.appendChild(documentRefListEditor("origin.documents", o.documents));
      return;
    }
    const doc = refField("Document", o.document, (v) => (o.document = v), { hint: "e.g. the annotated CRF, from documents.yaml.", suggestions: documentNames(), validate: pageRule });
    revalidateOnEdit(box, doc); // the whole origin form: Type and Source drive the rule
    docBox.appendChild(el("div", { class: "two-col" }, [doc, pagesField(o, "pages")]));
    docBox.appendChild(textField("Page-link title", o.pages_title, (v) => (o.pages_title = v), { hint: "Optional label for the page link (def:PDFPageRef/@Title)." }));
    docBox.appendChild(pageTypeField(o, "pages_type"));
    docBox.appendChild(el("button", {
      class: "link-btn", type: "button", style: "font-size:11px;", title: "def:Origin can cite several documents, or several page references in one",
      onclick: () => {
        const first = o.document != null ? { ref: o.document, ...(o.pages != null ? { pages: o.pages } : {}), ...(o.pages_title ? { title: o.pages_title } : {}), ...(o.pages_type ? { type: o.pages_type } : {}) } : null;
        delete o.document; delete o.pages; delete o.pages_title; delete o.pages_type;
        o.documents = first ? [first, { ref: null }] : [{ ref: null }, { ref: null }];
        notifyDirty();
        renderDocs();
      },
    }, "+ cite several documents / page references"));
  };
  renderDocs();
  box.appendChild(docBox);
  return box;
}

// On closing the origin dialog: drop blank document rows, and go back to the
// document:/pages:/pages_title: shorthand when one plain reference is left.
function normalizeOriginDocuments(o) {
  if (!o.documents) return;
  const filled = o.documents.filter((d) => refToText(d.ref) || d.pages != null || d.page_refs);
  if (filled.length > 1 || (filled[0] && filled[0].page_refs)) {
    o.documents = filled;
    return;
  }
  delete o.documents;
  const d = filled[0];
  if (!d) return;
  o.document = d.ref;
  if (d.pages != null) o.pages = d.pages;
  if (d.title) o.pages_title = d.title;
  if (d.type) o.pages_type = d.type;
}

// A one-line summary of what an origin says, for the chip.
function originSummary(o) {
  if (!o) return "";
  const bits = [o.type || "?"];
  if (o.source) bits.push(o.source);
  else if (o.description) bits.push(o.description);
  if (o.data_source) bits.push(o.data_source);
  const doc = refToText(o.document);
  if (doc) bits.push("↪ " + doc);
  else if (o.documents) bits.push("↪ " + o.documents.map((d) => refToText(d.ref) || "?").join(", "));
  return bits.join(" · ");
}

// Origin as a compact chip (a read-only view of what's set, or a dashed "+ Add origin").
// Clicking it opens the full form in an overlay - used in the variables list, where
// inlining four fields per row would drown the actual variable metadata. `ctx.cell` is
// set when this renders as a table cell (no label - the column header already is one).
function originField(item, ctx = {}) {
  const box = el("div", ctx.cell ? {} : { class: "field-row" });
  function render() {
    clear(box);
    if (!ctx.cell) box.appendChild(el("label", {}, "Origin"));
    const list = originList(item);
    if (!list.length) {
      box.appendChild(el("button", {
        class: "origin-chip empty", type: "button",
        onclick: () => { item.origin = { type: "Derived" }; notifyDirty(); openOriginOverlay(item, render); },
      }, "+ Add origin"));
      return;
    }
    const summary = list.map(originSummary).join("  +  ");
    box.appendChild(el("button", {
      class: "origin-chip", type: "button", title: `${summary} - click to edit the origin`,
      onclick: () => openOriginOverlay(item, render),
    }, summary));
  }
  render();
  return box;
}

// A value-level item: a variable's fields, plus the KeySequence that datasets state in
// keys: instead.
function valueItemFieldSpecs() {
  return [
    ...variableFieldSpecs(),
    {
      key: "key_sequence", label: "Key Sequence", kind: "custom",
      render: (item) => numberField("Key Sequence", item.key_sequence, (v) => {
        if (v == null) delete item.key_sequence;
        else item.key_sequence = v;
      }, { hint: "ItemRef/@KeySequence - only if this value is part of the dataset's key." }),
    },
  ];
}

// Every origin of one variable. Define-XML allows several (def:Origin is unbounded) -
// e.g. collected for some records and derived for others - though one is the norm.
function openOriginOverlay(item, refresh) {
  const list = [...originList(item)];
  const commit = () => { setOrigins(item, list); notifyDirty(); };
  openModal(
    `Origin - ${item.name || "variable"}`,
    (close) => {
      const body = el("div", {});
      const render = () => {
        clear(body);
        list.forEach((o, i) => {
          const parts = [originFields(o), el("button", { class: "row-remove", type: "button", onclick: () => { list.splice(i, 1); commit(); render(); } }, list.length > 1 ? "✕ remove this origin" : "✕ remove origin")];
          body.appendChild(list.length > 1 ? el("fieldset", {}, [el("legend", {}, `Origin ${i + 1}`), ...parts]) : el("div", {}, parts));
        });
        body.appendChild(el("div", { style: "display:flex;gap:8px;margin-top:14px;" }, [
          el("button", { class: "primary", type: "button", onclick: close }, "Done"),
          el("button", { class: "secondary", type: "button", title: "Rare: use when different records have different origins", onclick: () => { list.push({ type: "Derived" }); commit(); render(); } }, list.length ? "+ Add another origin" : "+ Add origin"),
        ]));
      };
      render();
      body.addEventListener("input", commit);
      body.addEventListener("change", commit);
      return body;
    },
    () => {
      list.forEach(normalizeOriginDocuments);
      commit();
      refresh();
    }
  );
}

const STANDARD_FIELDS = [
  {
    key: "name", label: "Name", kind: "select", options: (item) => enumOptions(ENUMS.standard_names, item.name),
    hint: "Controlled terminology is always CDISC/NCI (Publishing Set says which).",
    validate: (v, item) => requiredField("Name")(v) || enumCheck("standard name", () => ENUMS.standard_names)(v) ||
      (item && item.type === "CT" && v && v !== "CDISC/NCI" ? { warn: true, msg: "A CT standard is normally named CDISC/NCI" } : null),
  },
  { key: "type", label: "Type", kind: "select", options: () => ENUMS.standard_types, required: true },
  { key: "version", label: "Version", kind: "text", validate: requiredField("Version") },
  {
    key: "publishing_set", label: "Publishing Set", kind: "select", options: (item) => enumOptions(ENUMS.standard_publishing_sets, item.publishing_set),
    hint: "Which CT package (SDTM, ADaM, DEFINE-XML, ...) - for a CT standard.",
    validate: (v, item) => enumCheck("publishing set", () => ENUMS.standard_publishing_sets)(v) ||
      (item && item.type === "CT" && !v ? { warn: true, msg: "A CT standard normally names its publishing set" } : null),
  },
  { key: "status", label: "Status", kind: "select", options: () => ENUMS.standard_statuses },
  { key: "comment", label: "Comment", kind: "ref", picker: (text, setValue) => openCommentPicker(text, setValue) },
  { key: "oid", label: "OID override", kind: "oid" },
  { key: "standards_file", label: "Local CSV", kind: "text", hint: "Path in the Standards folder, e.g. data_tabulation/SDTMIG_v3.4.csv. Drives 'new dataset / codelists from standard'." },
];

// Table vs card view, per list-of-objects editor. Table is the default; a key is only
// present here once the user has toggled that list, and holds `false` when they picked
// card. Persisted the same way as the autosave preference - server.py's /api/state,
// ~/.config/defineyaml/editor-state.json (defineyaml_editor/state.py) - restored in boot() and
// re-saved on every toggle, so it survives a reload the same way autosave and the
// last-opened object already do. Keyed by a short string naming which list this is
// ("codelists.terms", "datasets.variables", ...), not by object kind alone, since one
// kind can have more than one list-of-objects field.
const listViewState = {};

// Table column layout per list, {viewKey: {order: [key...], hidden: [key...]}} - which
// columns show and in what order. Persisted beside list_views (editor-state.json, per
// tree) and restored in boot(). A key missing from `order` (a field added since, or one
// only present with standard hints) falls back to its spec position and `hidden` flag.
const listColumnState = {};

// Datasets editor: whether the metadata block is collapsed, per dataset key, for this
// session. Absent = the default: collapsed once the dataset has variables (the list is
// what you came for), open when it has none (a new dataset - metadata is the first job).
const datasetMetaCollapsed = new Map();

// A toggle between tableListEditor and cardListEditor over the same list/fields/opts -
// every list-of-objects editor gets one. Table view is the default (a compact grid reads
// better for the common case - many rows, a few short fields - and table view is never a
// narrower editor than card view, opts.extra dropping to a full-width row underneath);
// the user can switch any single list to cards, file-by-file, and that choice persists.
function toggleableListEditor(viewKey, list, fields, opts) {
  // A list whose table carries a per-row details editor needs no card view - that
  // editor is the card, for one item at a time.
  if (opts.details) return tableListEditor(list, fields, { ...opts, columnsKey: viewKey });
  const wrap = el("div", {});
  const body = el("div", {});
  const toggle = el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;margin-bottom:8px;" });
  // An empty list is just its "+ Add" button - nothing to view two ways.
  const syncToggle = () => (toggle.hidden = !list.length);
  body.addEventListener("click", () => setTimeout(syncToggle, 0));
  function render() {
    syncToggle();
    const isTable = listViewState[viewKey] !== false; // absent -> table (the default)
    toggle.textContent = isTable ? "Card view" : "Table view";
    clear(body);
    body.appendChild(isTable ? tableListEditor(list, fields, opts) : cardListEditor(list, fields, opts));
  }
  toggle.onclick = () => {
    listViewState[viewKey] = listViewState[viewKey] === false; // flip, defaulting from table
    render();
    // Persisted like the autosave preference (server.py's /api/state ->
    // ~/.config/defineyaml/editor-state.json, defineyaml_editor/state.py) - an ordinary per-machine
    // UI preference, not submission content, so it doesn't belong in the tree itself.
    API.putEditorState({ list_views: listViewState }).catch(() => {});
  };
  wrap.appendChild(toggle);
  wrap.appendChild(body);
  render();
  return wrap;
}
