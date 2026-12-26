// EDITORS - the per-kind editor table.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

// ✎ on a documents/standards row whose name is saved (references are on disk): rename
// it and every reference (tree-ops.js). Editing Name in the row changes only the entry.
function entryRenameAction(field, rename) {
  const saved = (item) => ((state.loaded || {})[field] || []).some((e) => e && e.name === item.name);
  return (item) => (saved(item)
    ? [el("button", { class: "row-duplicate", type: "button", title: "Rename this entry and every reference to it", onclick: () => rename(item) }, "✎")]
    : []);
}

const EDITORS = {
  study(working) {
    const wrap = el("div", {});
    const creationField = textField(
      "Creation Date/Time",
      working.odm.creation_datetime,
      (v) => (working.odm.creation_datetime = v),
      { hint: "If empty - the define tree's latest modification is written as CreationDateTime when define.xml / define.html is generated (git history when the tree is version-controlled, otherwise the newest YAML file's timestamp)." },
    );
    // Ghost/placeholder = the value an empty field would build with right now.
    apiGet("/api/tree/last-modified")
      .then((r) => {
        if (!r || !r.datetime) return;
        const input = creationField.querySelector("input");
        if (input) input.placeholder = r.datetime;
      })
      .catch(() => {});
    wrap.appendChild(el("fieldset", {}, [
      el("legend", {}, "ODM Header"),
      textField("File OID", working.odm.file_oid, (v) => (working.odm.file_oid = v)),
      creationField,
      textField("As-Of Date/Time", working.odm.as_of_datetime, (v) => (working.odm.as_of_datetime = v)),
      textField("Originator", working.odm.originator, (v) => (working.odm.originator = v)),
      textField("Source System", working.odm.source_system, (v) => (working.odm.source_system = v)),
      textField("Source System Version", working.odm.source_system_version, (v) => (working.odm.source_system_version = v)),
      textField("Schema Location", working.odm.schema_location, (v) => (working.odm.schema_location = v), { hint: "xsi:schemaLocation, e.g. http://www.cdisc.org/ns/def/v2.1 define2-1-0.xsd. Leave blank to omit." }),
      textField("Language", working.odm.language, (v) => {
        if (v) working.odm.language = v; else delete working.odm.language;
      }, { placeholder: "en", hint: "The language of every plain text here (xml:lang). Other languages go in Translations. FDA submissions are English." }),
      textField("Stylesheet href", working.odm.stylesheet, (v) => (working.odm.stylesheet = v), { hint: "Path to define2-1.xsl, e.g. ../stylesheets/define2-1.xsl. Leave blank to omit." }),
      selectField("Context", working.odm.context || "Submission", ["Submission", "Other"], (v) => {
        if (v === "Submission") delete working.odm.context; else working.odm.context = v;
      }, { required: true, hint: "def:Context - Submission for a regulatory submission, Other for any other use." }),
    ]));
    wrap.appendChild(el("fieldset", {}, [
      el("legend", {}, "Study"),
      textField("OID", working.study.oid, (v) => (working.study.oid = v)),
      textField("Name", working.study.name, (v) => (working.study.name = v)),
      textField("Description", working.study.description, (v) => (working.study.description = v)),
      textField("Protocol Name", working.study.protocol_name, (v) => (working.study.protocol_name = v)),
    ]));
    wrap.appendChild(el("fieldset", {}, [
      el("legend", {}, "Metadata Version"),
      textField("OID", working.metadata_version.oid, (v) => (working.metadata_version.oid = v)),
      textField("Name", working.metadata_version.name, (v) => (working.metadata_version.name = v)),
      textField("Description", working.metadata_version.description, (v) => (working.metadata_version.description = v)),
      textField("Define Version", working.metadata_version.define_version, (v) => (working.metadata_version.define_version = v)),
      refField("Comment", working.metadata_version.comment, (v) => (working.metadata_version.comment = v), { hint: "Optional comment on the define as a whole (def:CommentOID). Double-click to search or create.", onPicker: openCommentPicker }),
    ]));
    wrap.appendChild(stringListField("Expression Contexts", working.expression_contexts, (v) => (working.expression_contexts = v), 'Permitted FormalExpression/ProgrammingCode Context values, e.g. "SAS 9.4, R 4.4".'));
    return wrap;
  },

  standards(working) {
    if (!working.standards) working.standards = [];
    const wrap = el("div", {});
    const statusLine = el("div", { class: "field-hint", style: "margin:2px 0 10px;" }, "");
    wrap.appendChild(
      textField(
        "Local CSV standards folder",
        working.standards_folder,
        (v) => (working.standards_folder = v),
        { hint: "Folder of CDISC CSV exports this tree's standards_file: paths are relative to. Absolute, or relative to the define/ tree. Stored in this standards.yaml - save to apply." }
      )
    );
    wrap.appendChild(statusLine);
    const createSlot = el("div", { style: "margin:0 0 10px;" });
    wrap.appendChild(createSlot);
    const importSlot = el("div", { style: "margin-bottom:8px;" });
    wrap.appendChild(importSlot);
    const opts = { newItem: () => ({ name: "", type: "IG", version: "", status: "Final" }), addLabel: "+ Add standard", rowActions: entryRenameAction("standards", (item) => renameEntryEverywhere("standards", item)) };
    wrap.appendChild(toggleableListEditor("standards", working.standards, STANDARD_FIELDS, opts));
    // Live status reflects the *saved* standards.yaml (the server resolves it), so it
    // catches up after Save rather than while typing.
    const refreshFolderStatus = () => {
      clear(createSlot);
      apiGet("/api/standards/config")
        .then(async (cfg) => {
          if (!cfg.folder) { statusLine.textContent = "No folder set - 'Add standard from local folder' and CSV scaffolding are unavailable."; return; }
          if (!cfg.exists) {
            statusLine.textContent = `⚠ ${cfg.error || "folder does not resolve"} (${cfg.folder})`;
            if (cfg.creatable) {
              const btn = el("button", { class: "secondary", type: "button", style: "font-size:12px;padding:4px 10px;" }, "Create this folder");
              btn.onclick = async () => {
                btn.disabled = true;
                btn.textContent = "Creating…";
                try {
                  await apiSend("POST", "/api/standards/config/create-folder");
                  showStatus(true, "Standards folder created");
                  refreshFolderStatus();
                  renderAddStandardFromFolder(importSlot, working);
                } catch (err) {
                  btn.disabled = false;
                  btn.textContent = "Create this folder";
                  showStatus(false, describeError(err));
                }
              };
              createSlot.appendChild(btn);
            }
            return;
          }
          try {
            const files = await apiGet("/api/standards/files");
            const n = files.categories.reduce((a, c) => a + c.files.length, 0);
            statusLine.textContent = `✓ ${cfg.resolved} - ${n} CSV file(s)`;
          } catch {
            statusLine.textContent = `✓ ${cfg.resolved}`;
          }
        })
        .catch(() => {});
    };
    refreshFolderStatus();
    renderAddStandardFromFolder(importSlot, working);
    return wrap;
  },

  documents(working) {
    if (!working.documents) working.documents = [];
    const wrap = el("div", {});
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:0 0 4px;" }, "Documents"));
    wrap.appendChild(toggleableListEditor("documents.documents", working.documents, [
      { key: "name", label: "Name", kind: "text" },
      { key: "href", label: "Href", kind: "text" },
      { key: "title", label: "Title", kind: "text" },
      { key: "oid", label: "OID override", kind: "text" },
    ], { newItem: () => ({ name: "", href: "", title: "" }), addLabel: "+ Add document", rowActions: entryRenameAction("documents", (item) => renameEntryEverywhere("documents", item)) }));
    const docNames = () => new Set(working.documents.map((d) => d.name).filter(Boolean));
    const docListCheck = (v) => {
      const missing = splitList(v).filter((n) => !docNames().has(n));
      return missing.length ? `Not in Documents above: ${missing.join(", ")}` : null;
    };
    wrap.appendChild(el("div", { style: "height:18px;" }));
    for (const [label, key] of [["Annotated CRF", "annotated_crf"], ["Supplemental Docs", "supplemental_docs"]]) {
      const row = attachValidation(stringListField(label, working[key], (v) => (working[key] = v), "Names of documents above, comma-separated."), docListCheck);
      revalidateOnEdit(wrap, row);
      wrap.appendChild(row);
    }
    return wrap;
  },

  datasets(working) {
    const wrap = el("div", {});

    // General dataset metadata - collapses to a one-line summary so the variables list
    // below gets the room. Collapsed by default once there are variables; a toggle
    // sticks for this dataset for the session (so an autosave re-render keeps it).
    const metaKey = state.isNew ? null : state.selection && state.selection.key;
    let metaCollapsed = datasetMetaCollapsed.has(metaKey) ? datasetMetaCollapsed.get(metaKey) : (working.variables || []).length > 0;
    const meta = el("div", { hidden: metaCollapsed || null });
    meta.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v), { validate: requiredField("Name") }),
      textField("Label", working.label, (v) => (working.label = v), {
        validate: (v) => requiredField("Label")(v) || maxLenField("Label", 40)(v),
        hint: "Dataset labels are capped at 40 characters in xpt v5.",
      }),
    ]));
    meta.appendChild(translationsField(working, [["label", "Label"]]));
    meta.appendChild(el("div", { class: "two-col" }, [
      selectField("Class", working.class, enumOptions(ENUMS.item_group_classes, working.class), (v) => (working.class = v), {
        hint: "def:Class. Leave blank only for a non-standard ADaM dataset (Define-XML 2.1 §5.3.11.2).",
        validate: (v) =>
          (!v && !(working.is_non_standard && working.purpose === "Analysis")
            ? { warn: true, msg: "Required for an SDTM, SEND or ADaM dataset" }
            : null) || enumCheck("dataset class", () => ENUMS.item_group_classes)(v),
      }),
      textField("Structure", working.structure, (v) => (working.structure = v), { validate: requiredField("Structure") }),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      selectField("Purpose", working.purpose, ["Analysis", "Tabulation"], (v) => (working.purpose = v)),
      textField("Domain (SDTM)", working.domain, (v) => (working.domain = v)),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      textField("SAS Dataset Name", working.sas_dataset_name, (v) => (working.sas_dataset_name = v), { hint: "Defaults to Name. Set only when the transport file's dataset name differs.", placeholder: working.name || "" }),
      el("div", {}),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      checkboxField("Repeating", working.repeating, (v) => (working.repeating = v)),
      checkboxField("Is Reference Data", working.is_reference_data, (v) => (working.is_reference_data = v)),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      yesOnlyField("Non-standard dataset", working, "is_non_standard", "def:IsNonStandard - a sponsor-defined dataset that isn't part of the standard."),
      yesOnlyField("Has no data", working, "has_no_data", "def:HasNoData - the dataset is described but submitted with no records."),
    ]));
    meta.appendChild(el("div", { class: "two-col" }, [
      refField("Standard", working.standard, (v) => (working.standard = v), { hint: "The implementation guide, by its name in Standards.", suggestions: standardNames("IG") }),
      refField("Comment", working.comment, (v) => (working.comment = v), { hint: "Double-click to search existing comments or create a new one.", onPicker: openCommentPicker }),
    ]));
    const keysRow = attachValidation(stringListField("Keys", working.keys, (v) => (working.keys = v), "Comma-separated key variables, in sort order."), (v) => {
      const names = new Set((working.variables || []).map((x) => x.name));
      const missing = splitList(v).filter((k) => !names.has(k));
      return missing.length ? { warn: true, msg: `Not variables of this dataset: ${missing.join(", ")}` } : null;
    });
    meta.appendChild(keysRow);
    const subclasses = optionalList(working, "subclasses");
    const subBox = el("div", {});
    commitOnEdit(subBox, subclasses.commit);
    meta.appendChild(subBox);
    subBox.appendChild(el("h4", { class: "sub-heading" }, "Subclasses (def:SubClass)"));
    subBox.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "ADaM only - e.g. OCCURRENCE DATA STRUCTURE › ADVERSE EVENT."));
    subBox.appendChild(toggleableListEditor("datasets.subclasses", subclasses.list, [
      { key: "name", label: "Subclass", kind: "select", options: SUBCLASS_NAMES, required: true },
      { key: "parent_class", label: "Parent class", kind: "text", hint: "Optional: the class or subclass this one sits under.", suggest: () => [...ENUMS.item_group_classes, ...SUBCLASS_NAMES] },
    ], { newItem: () => ({ name: SUBCLASS_NAMES[1] }), addLabel: "+ Add subclass" }));
    meta.appendChild(aliasesField(working));

    const leafBox = el("div", {});
    function renderLeaf() {
      clear(leafBox);
      if (!working.leaf) {
        leafBox.appendChild(el("button", { class: "row-add", type: "button", onclick: () => { working.leaf = { href: "" }; notifyDirty(); renderLeaf(); } }, "+ Add file (leaf)"));
        return;
      }
      leafBox.appendChild(el("div", { class: "two-col" }, [
        textField("Href", working.leaf.href, (v) => (working.leaf.href = v)),
        textField("Title", working.leaf.title, (v) => (working.leaf.title = v), { hint: "Defaults to the href basename." }),
      ]));
      leafBox.appendChild(el("button", { class: "row-remove", type: "button", onclick: () => { working.leaf = null; notifyDirty(); renderLeaf(); } }, "✕ remove file"));
    }
    renderLeaf();
    meta.appendChild(el("fieldset", {}, [el("legend", {}, "File (def:leaf)"), leafBox]));

    const metaSummary = () => {
      const bits = [];
      if (working.class) bits.push(working.class);
      if (working.structure) bits.push(working.structure);
      if (working.purpose) bits.push(working.purpose);
      if (working.domain) bits.push("domain " + working.domain);
      if (refToText(working.standard)) bits.push(refToText(working.standard));
      if (working.keys && working.keys.length) bits.push("keys: " + working.keys.join(", "));
      if (working.leaf && working.leaf.href) bits.push(working.leaf.href);
      return bits.join("  ·  ") || "no metadata set yet";
    };
    const chevron = el("span", {}, metaCollapsed ? "▸" : "▾");
    const summarySpan = el("span", { class: "section-collapse-summary" }, metaCollapsed ? metaSummary() : "");
    wrap.appendChild(el("button", {
      class: "section-collapse", type: "button", title: "Show/hide dataset metadata",
      "aria-expanded": String(!metaCollapsed),
      onclick: (e) => {
        metaCollapsed = !metaCollapsed;
        if (metaKey) datasetMetaCollapsed.set(metaKey, metaCollapsed);
        meta.hidden = metaCollapsed;
        e.currentTarget.setAttribute("aria-expanded", String(!metaCollapsed));
        chevron.textContent = metaCollapsed ? "▸" : "▾";
        summarySpan.textContent = metaCollapsed ? metaSummary() : "";
      },
    }, [chevron, el("span", {}, "Dataset metadata"), summarySpan]));
    wrap.appendChild(meta);

    if (!working.variables) working.variables = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:18px 0 4px;" }, "Variables"));
    const varsHost = el("div", { class: "variables-host" });
    wrap.appendChild(varsHost);
    renderDatasetVariables(varsHost, working);

    const actionRow = el("div", { style: "margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;" });
    actionRow.appendChild(
      el("button", {
        class: "secondary", type: "button",
        onclick: () => openAddVariablesFromStandardsModal(
          new Set(working.variables.map((v) => v.name)),
          (added) => {
            for (const v of added) working.variables.push(v);
            notifyDirty();
            renderDatasetVariables(varsHost, working);
          }
        ),
      }, "+ Add variable(s) from standards")
    );
    // Copying writes straight to disk server-side (defineyaml_editor/copy_variables.py), so the
    // in-memory `working` here would go stale the instant it succeeds - re-fetching via
    // selectItem() rather than patching `working` locally is what picks up the result.
    actionRow.appendChild(
      copyVariablesButton(
        state.selection.key,
        () => new Set(working.variables.map((v) => v.name)),
        () => selectItem("datasets", state.selection.key, { replace: true })
      )
    );
    wrap.appendChild(actionRow);
    return wrap;
  },

  codelists(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v)),
      textField("Label", working.label, (v) => (working.label = v), { hint: "Editor-only - not written to define.xml (use Description)." }),
    ]));
    wrap.appendChild(selectField("Data Type", working.type, ["text", "integer", "float"], (v) => (working.type = v)));
    wrap.appendChild(textareaField("Description", working.description, (v) => (working.description = v), { hint: "CodeList/Description (optional)." }));
    wrap.appendChild(translationsField(working, [["description", "Description"]]));

    // Define-XML's three CodeList shapes. The model discriminates the first two purely on
    // whether the terms carry Decode (EnumeratedCodeList._check_decode_uniform); "external"
    // is the ExternalCodeListDef branch (has `external:`, no terms).
    const KIND_LABELS = {
      decoded: "Coded values with Decode (CodeListItem)",
      enumerated: "Coded values only, no Decode (EnumeratedItem)",
      external: "External dictionary reference (ExternalCodeList)",
      linked: "Values from another codelist's Decodes (linked - DefineYAML)",
    };
    const KIND_BY_LABEL = Object.fromEntries(Object.entries(KIND_LABELS).map(([k, v]) => [v, k]));
    const currentKind = () => {
      if (working.external != null) return "external";
      if (working.linked_to) return "linked";
      const t = working.terms || [];
      return t.length ? (t[0].decode != null ? "decoded" : "enumerated") : "decoded";
    };

    async function switchKind(next) {
      const cur = currentKind();
      if (next === cur) return;
      // Linking and unlinking write files server-side (codelist-links.js) - the select
      // snaps back to the current kind until that's done.
      if (next === "linked") {
        renderEditor();
        if (state.isNew) return uiAlert("Save this codelist first, then link it.", "Link codelist");
        return openLinkCodelistDialog(working);
      }
      if (cur === "linked") {
        renderEditor();
        const st = await apiGet(`/api/codelist-links/status?key=${encodeURIComponent(state.selection.key)}`).catch(() => null);
        const info = st && st.linked_to;
        if (info && info.terms) return unlinkCodelist(working, info);
        delete working.linked_to;
        working.terms = [];
        notifyDirty();
        return renderEditor();
      }
      const losingTerms = cur !== "external" && next === "external" && (working.terms || []).length;
      const losingDecodes = cur === "decoded" && next === "enumerated" && (working.terms || []).some((t) => t.decode);
      const lose = (msg) => uiConfirm(msg, { title: "Change codelist kind", danger: true });
      if (losingTerms && !(await lose("Switching to an external dictionary discards this codelist's terms."))) return renderEditor();
      if (losingDecodes && !(await lose("Switching to EnumeratedItem drops every term's Decode value."))) return renderEditor();
      if (next === "external") {
        // CodeList-level attributes, Description and Alias apply to every kind - only the terms go.
        delete working.terms;
        working.external = { dictionary: "", version: "" };
      } else {
        delete working.external;
        working.terms = working.terms || [];
        for (const t of working.terms) {
          if (next === "decoded" && t.decode == null) t.decode = "";
          if (next === "enumerated") {
            delete t.decode;
            if (t.translations) delete t.translations.decode;
          }
        }
      }
      notifyDirty();
      renderShape();
    }
    wrap.appendChild(
      selectField("Codelist kind", KIND_LABELS[currentKind()], Object.values(KIND_LABELS), (v) => switchKind(KIND_BY_LABEL[v]), {
        required: true,
        hint: "CodeListItem carries a human-readable Decode per code; EnumeratedItem is bare codes; External points at a dictionary (MedDRA, LOINC, …).",
      })
    );

    // CodeList-level fields shared by every kind (Define-XML 2.1 §5.3.13).
    function codelistCommonFields() {
      return el("div", {}, [
        el("div", { class: "two-col" }, [
          checkboxField("Non-standard codelist (def:IsNonStandard)", working.is_non_standard, (v) => (working.is_non_standard = v)),
          textField("NCI Code", working.nci_code, (v) => (working.nci_code = v)),
        ]),
        el("div", { class: "two-col" }, [
          refField("Standard (CT version)", working.standard, (v) => (working.standard = v), { hint: "The CT standard its terms come from, by name in Standards - with its publishing set if two share the name, e.g. CDISC/NCI ADaM.", suggestions: standardNames("CT") }),
          textField("SAS Format Name", working.sas_format_name, (v) => (working.sas_format_name = v), {
            validate: (v) => (v && working.type === "text" && !v.startsWith("$") ? { warn: true, msg: "A text codelist's SAS format starts with $" } : null),
          }),
        ]),
        el("div", { class: "two-col" }, [
          refField("Comment", working.comment, (v) => (working.comment = v), { hint: "Double-click to search existing comments or create a new one.", onPicker: openCommentPicker }),
          aliasesField(working, {}, { noNci: true, hint: "Sponsor aliases (e.g. Context Sponsor). The NCI C-code goes in NCI Code, not here." }),
        ]),
      ]);
    }

    let dictNames = externalDictNamesCache || [];
    const shapeBox = el("div", {});
    function renderShape() {
      clear(shapeBox);
      if (currentKind() === "external") {
        if (!working.external) working.external = { dictionary: "", version: "" };
        shapeBox.appendChild(el("div", { class: "two-col" }, [
          textField("Dictionary", working.external.dictionary, (v) => (working.external.dictionary = v), {
            suggestions: dictNames,
            hint: dictNames.length
              ? "CDISC CT C66788 'CodeList Dictionary Name' - pick one or type your own (the codelist is extensible; a free-text value doesn't add a separate CT to define.xml)."
              : "e.g. MedDRA, LOINC, SNOMED CT, WHODrug. Attach a CT standard for a picklist.",
          }),
          textField("Version", working.external.version, (v) => (working.external.version = v)),
        ]));
        shapeBox.appendChild(el("div", { class: "two-col" }, [
          textField("Href", working.external.href, (v) => (working.external.href = v), { hint: "URL of an external instance of the dictionary (optional)." }),
          textField("Ref", working.external.ref, (v) => (working.external.ref = v), { hint: "Reference to a local instance of the dictionary (optional)." }),
        ]));
        shapeBox.appendChild(codelistCommonFields());
      } else {
        if (!working.terms && !working.linked_to) working.terms = [];
        shapeBox.appendChild(codelistCommonFields());
        shapeBox.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Terms"));
        const linkHost = el("div", { class: "link-host" });
        shapeBox.appendChild(linkHost);
        renderCodelistLinkPanel(linkHost, working, { onUnlinkedKind: renderEditor });
        if (currentKind() !== "linked") {
          const termsHost = el("div", {});
          shapeBox.appendChild(termsHost);
          renderCodelistTerms(termsHost, working, { withDecode: currentKind() === "decoded" });
        }
      }
    }
    renderShape();
    wrap.appendChild(shapeBox);
    // Fill the Dictionary picklist once the C66788 lookup lands (only matters if external).
    ensureExternalDictNames().then((names) => {
      if (names && names.length && names !== dictNames) {
        dictNames = names;
        if (currentKind() === "external") renderShape();
      }
    });
    return wrap;
  },

  methods(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v)),
      selectField("Type", working.type, enumOptions(ENUMS.method_types, working.type), (v) => (working.type = v), {
        hint: "Define-XML 2.1 allows Computation or Imputation (ODM's Transpose/Other are flagged by Check).",
      }),
    ]));
    wrap.appendChild(textareaField("Description", working.description, (v) => (working.description = v), { hint: "Required whenever expressions: are present." }));
    wrap.appendChild(translationsField(working, [["description", "Description"]]));
    const expressions = optionalList(working, "expressions");
    commitOnEdit(wrap, expressions.commit);
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Formal Expressions"));
    wrap.appendChild(
      toggleableListEditor(
        "methods.expressions",
        expressions.list,
        [
          { key: "context", label: "Context", kind: "text", hint: 'e.g. "SAS 9.4" - must be unique per method.' },
          { key: "code", label: "Code", kind: "textarea", code: true },
        ],
        { newItem: () => ({ context: "", code: "" }), addLabel: "+ Add expression" }
      )
    );
    const mdocs = optionalList(working, "documents");
    commitOnEdit(wrap, mdocs.commit);
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Documentation references"));
    wrap.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "Documents (with optional PDF page references) where this method is specified - e.g. an ADRG section."));
    wrap.appendChild(documentRefListEditor("methods.documents", mdocs.list));
    return wrap;
  },

  comments(working) {
    const wrap = el("div", {});
    wrap.appendChild(textareaField("Description", working.description, (v) => (working.description = v)));
    wrap.appendChild(translationsField(working, [["description", "Description"]]));
    const cdocs = optionalList(working, "documents");
    commitOnEdit(wrap, cdocs.commit);
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Documents"));
    wrap.appendChild(documentRefListEditor("comments.documents", cdocs.list));
    return wrap;
  },

  whereclauses(working) {
    const wrap = el("div", {});
    if (!working.conditions) working.conditions = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:0 0 4px;" }, "Conditions"));
    wrap.appendChild(el("div", { class: "field-hint", style: "margin-bottom:6px;" }, "All conditions must hold (AND)."));
    wrap.appendChild(whereConditionsEditor("whereclauses.conditions", working.conditions));
    const comment = refField("Join comment", working.comment, (v) => (working.comment = v), { hint: JOIN_COMMENT_HINT, validate: joinCommentCheck(() => working.conditions), onPicker: openCommentPicker });
    comment.style.marginTop = "14px";
    wrap.appendChild(comment);
    revalidateOnEdit(wrap, comment);
    return wrap;
  },

  valuelists(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Dataset", working.dataset, (v) => (working.dataset = v), { suggestions: datasetNameList(), validate: requiredField("Dataset") }),
      textField("Variable", working.variable, (v) => (working.variable = v), {
        suggestions: variablesOf(working.dataset), validate: (v) => requiredField("Variable")(v) ||
          (v && variablesOf(working.dataset).length && !variablesOf(working.dataset).includes(v) ? { warn: true, msg: `${working.dataset} has no saved variable ${v}` } : null),
        hint: "The variable whose values this list describes; its valuelist: field must point back here.",
      }),
    ]));
    wrap.appendChild(textareaField("Description", working.description, (v) => (working.description = v), { hint: "def:ValueListDef/Description (optional)." }));
    wrap.appendChild(translationsField(working, [["description", "Description"]]));
    if (!working.entries) working.entries = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Entries"));
    wrap.appendChild(
      toggleableListEditor(
        "valuelists.entries",
        working.entries,
        [{ key: "name", label: "Entry Name", kind: "text" }],
        {
          newItem: () => ({ name: "", where: "", item: { name: "", label: "", type: "text", mandatory: false } }),
          addLabel: "+ Add entry",
          rowActions: entryRenameAction("entries", renameValueEverywhere),
          extra: (item) => {
            const box = el("div", {});
            box.appendChild(whereEditor(item, { viewKey: "valuelists.entries.where", commentKey: "comment", allowAny: true }));
            box.appendChild(el("fieldset", {}, [el("legend", {}, "Item"), ...valueItemFieldSpecs().map((spec) => buildFieldFromSpec(spec, item.item))]));
            return box;
          },
        }
      )
    );
    return wrap;
  },

  analysis_results(working) {
    const wrap = el("div", {});
    wrap.appendChild(el("div", { class: "two-col" }, [
      textField("Name", working.name, (v) => (working.name = v)),
      textField("Title", working.title, (v) => (working.title = v)),
    ]));
    wrap.appendChild(translationsField(working, [["title", "Title"]]));
    wrap.appendChild(el("h4", { class: "sub-heading" }, "Output documents"));
    wrap.appendChild(documentRefsField(working, "analysis_results.documents", { hint: "The submitted output (table, figure or listing), from documents.yaml, by name - one or more." }));
    if (!working.results) working.results = [];
    wrap.appendChild(el("h3", { style: "font-size:13px;margin:14px 0 4px;" }, "Results"));
    wrap.appendChild(
      toggleableListEditor(
        "analysis_results.results",
        working.results,
        [
          { key: "name", label: "Name", kind: "text", validate: requiredField("Name") },
          { key: "description", label: "Description", kind: "textarea", validate: requiredField("Description") },
          { key: "parameter", label: "Parameter", kind: "ref", hint: "The parameter variable, if any: DATASET.VARIABLE, e.g. ADLB.PARAMCD.", suggest: () => itemRefList(), validate: itemRefCheck },
          { key: "reason", label: "Analysis Reason", kind: "text", suggest: () => ENUMS.analysis_reasons, hint: "Pick one, or type your own (the list is extensible).", validate: requiredField("Analysis Reason") },
          { key: "purpose", label: "Analysis Purpose", kind: "text", suggest: () => ENUMS.analysis_purposes, hint: "Pick one, or type your own (the list is extensible).", validate: requiredField("Analysis Purpose") },
          { key: "oid", label: "OID override", kind: "oid" },
        ],
        {
          newItem: () => ({ name: "", description: "", reason: "", purpose: "", datasets: [] }),
          addLabel: "+ Add result",
          extra: (item) => armResultDetails(item),
        }
      )
    );
    return wrap;
  },
};
