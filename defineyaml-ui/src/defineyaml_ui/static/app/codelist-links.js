// Linked codelists: a codelist whose values are another codelist's Decodes (LBTEST from
// LBTESTCD, TRT01P from TRT01PN) - a DefineYAML-only `linked_to:`, expanded at build time
// (XMLYAML.md "Linked codelists"). Link / unlink write files server-side
// (codelist_links.py), so pending edits are saved first, like a rename.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

function openCodelistButton(key, name) {
  return el("button", { type: "button", class: "link-btn", onclick: () => selectItem("codelists", key) }, name);
}

// The panel above the terms: for a linked codelist, its source and derived (read-only)
// values; for any other, who links to it and a "Link…" action. `host` is filled async.
async function renderCodelistLinkPanel(host, working, { onUnlinkedKind } = {}) {
  clear(host);
  if (state.isNew) {
    host.appendChild(el("div", { class: "field-hint" }, "Save this codelist first to link it to another one."));
    return null;
  }
  const key = state.selection.key;
  let st;
  try {
    st = await apiGet(`/api/codelist-links/status?key=${encodeURIComponent(key)}`);
  } catch (err) {
    host.appendChild(el("div", { class: "field-hint" }, describeError(err)));
    return null;
  }
  clear(host);
  const info = st.linked_to;
  if (info) {
    const box = el("div", { class: "link-banner" + (info.error ? " is-broken" : "") });
    const head = el("div", { class: "link-banner-head" }, [
      el("span", { class: "link-icon", "aria-hidden": "true" }, "🔗"),
      el("span", {}, info.error
        ? [`linked_to: ${info.name} - ${info.error}.`]
        : ["Values are the Decodes of ", info.key ? openCodelistButton(info.key, info.name) : el("b", {}, info.name),
           ` (${info.terms.length} term${info.terms.length === 1 ? "" : "s"}, in its order). Edit them there.`]),
      el("span", { class: "list-toolbar-spacer" }),
      el("button", { class: "secondary", type: "button", onclick: () => openLinkCodelistDialog(working) }, "Change source…"),
      info.terms
        ? el("button", { class: "secondary", type: "button", title: "Copy these values into this codelist as its own terms and stop following the source", onclick: () => unlinkCodelist(working, info) }, "Unlink")
        : el("button", { class: "secondary", type: "button", onclick: () => { delete working.linked_to; working.terms = []; notifyDirty(); if (onUnlinkedKind) onUnlinkedKind(); } }, "Remove link"),
    ]);
    box.appendChild(head);
    if (info.terms) box.appendChild(linkedTermsTable(info.terms));
    host.appendChild(box);
    return st;
  }
  const row = el("div", { class: "link-row" }, [
    el("span", { class: "link-icon", "aria-hidden": "true" }, "🔗"),
    st.linked_from.length
      ? el("span", {}, [
          ...st.linked_from.flatMap((f, i) => [i ? ", " : "", openCodelistButton(f.key, f.name)]),
          st.linked_from.length === 1 ? " takes its values" : " take their values",
          " from this codelist's Decodes - editing a Decode here changes ",
          st.linked_from.length === 1 ? "it." : "them.",
        ])
      : el("span", { class: "field-hint" }, "Not linked. A paired list (TEST/TESTCD, TRT01P/TRT01PN) can take its values from another codelist's Decodes, so they're kept in one place."),
    el("span", { class: "list-toolbar-spacer" }),
    // A source can't itself be linked (one hop - its dependents would break).
    st.linked_from.length ? null : el("button", { class: "secondary", type: "button", onclick: () => openLinkCodelistDialog(working) }, "Link to…"),
  ]);
  host.appendChild(row);
  return st;
}

function linkedTermsTable(terms) {
  const extended = terms.some((t) => t.extended);
  const ranked = terms.some((t) => t.rank != null);
  return el("div", { class: "table-list link-terms" }, [
    el("table", { class: "rows" }, [
      el("thead", {}, [el("tr", {}, [
        el("th", {}, "#"), el("th", {}, "Value (Code)"), el("th", {}, "NCI Code"),
        ranked ? el("th", {}, "Rank") : null, extended ? el("th", {}, "Extended") : null,
      ])]),
      el("tbody", {}, terms.map((t, i) => el("tr", {}, [
        el("td", { class: "link-terms-n" }, String(i + 1)),
        el("td", {}, t.code),
        el("td", { class: "mono" }, t.nci_code || ""),
        ranked ? el("td", {}, t.rank != null ? String(t.rank) : "") : null,
        extended ? el("td", {}, t.extended ? "yes" : "") : null,
      ]))),
    ]),
  ]);
}

async function unlinkCodelist(working, info) {
  const ok = await uiConfirm(
    `Copy the ${info.terms.length} values from ${info.name} into ${working.name || "this codelist"} as its own terms? It then stops following ${info.name}, and is edited on its own.`,
    { title: "Unlink codelist", okLabel: "Unlink" }
  );
  if (!ok || !(await saveBeforeTreeOperation())) return;
  try {
    const r = await apiSend("POST", "/api/codelist-links/unlink", { key: state.selection.key });
    const msg = `Unlinked - ${r.terms} term(s) are now this codelist's own.`;
    // The reopened codelist may be aligned to CT (a value that isn't a CT submission value
    // becomes Extended) and so have unsaved changes; that message then carries this one.
    setStatusPrefix(msg);
    await reloadAfterTreeOperation("codelists", state.selection.key);
    showStatus(true, msg);
  } catch (err) {
    showStatus(false, describeError(err));
  }
}

function openLinkCodelistDialog(working) {
  const key = state.selection.key;
  let close = () => {};
  const body = el("div", { class: "link-dialog" });
  body.appendChild(el("p", { class: "field-hint", style: "margin-top:0;" },
    `${working.name || key}'s values become the chosen codelist's Decodes, in its order, and are edited there - this codelist keeps no terms of its own. define.xml still gets ordinary EnumeratedItems; the link is DefineYAML-only. The source can be a standard CT codelist or your own (e.g. TRT01PN for TRT01P).`));
  const filter = el("input", { type: "search", placeholder: "Filter codelists…", "aria-label": "Filter codelists" });
  const list = el("div", { class: "link-candidates", role: "radiogroup", "aria-label": "Source codelist" });
  const previewBox = el("div", {});
  const adopt = el("input", { type: "checkbox" });
  adopt.checked = true;
  const linkBtn = el("button", { class: "primary", type: "button", disabled: "" }, "Link");
  const errorBox = el("div", {});
  body.append(filter, list, previewBox, errorBox, el("div", { class: "link-dialog-actions" }, [linkBtn]));

  let all = [];
  let chosen = null;
  let pv = null;

  function badge(text, cls = "") { return el("span", { class: "link-badge " + cls }, text); }

  function renderList() {
    clear(list);
    const q = filter.value.trim().toLowerCase();
    const shown = all.filter((c) => !q || `${c.name} ${c.label || ""}`.toLowerCase().includes(q));
    if (!shown.length) {
      list.appendChild(el("div", { class: "field-hint", style: "padding:8px;" },
        all.length ? "No codelist matches." : "No codelist can be a source yet: it needs a Decode on every term (CodeListItem) and can't itself be linked."));
      return;
    }
    for (const c of shown) {
      const radio = el("input", { type: "radio", name: "link-source", value: c.key });
      radio.checked = chosen === c.key;
      radio.onchange = () => choose(c.key);
      const hints = [
        c.name_pair && badge("name pair", "good"),
        c.value_matches && badge(`${c.value_matches} value${c.value_matches === 1 ? "" : "s"} match`, "good"),
        c.nci_matches && badge(`${c.nci_matches} NCI code${c.nci_matches === 1 ? "" : "s"} match`, "good"),
      ].filter(Boolean);
      list.appendChild(el("label", { class: "link-candidate" + (chosen === c.key ? " is-chosen" : "") }, [
        radio,
        el("b", {}, c.name),
        el("span", { class: "link-candidate-label" }, c.label || ""),
        el("span", { class: "list-toolbar-spacer" }),
        ...hints,
        el("span", { class: "link-candidate-count" }, `${c.term_count} terms`),
      ]));
    }
  }

  async function choose(sourceKey) {
    chosen = sourceKey;
    renderList();
    clear(previewBox);
    clear(errorBox);
    linkBtn.disabled = true;
    previewBox.appendChild(el("div", { class: "field-hint" }, "Comparing…"));
    try {
      pv = await apiGet(`/api/codelist-links/preview?key=${encodeURIComponent(key)}&source=${encodeURIComponent(sourceKey)}`);
    } catch (err) {
      clear(previewBox);
      errorBox.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
      return;
    }
    renderPreview();
    linkBtn.disabled = false;
  }

  function renderPreview() {
    clear(previewBox);
    const keepMine = pv.adoptable && adopt.checked;
    const counts = { same: 0, adoptable: 0, new: 0 };
    pv.rows.forEach((r) => (counts[r.state] += 1));
    if (pv.adoptable) {
      previewBox.appendChild(el("label", { class: "link-adopt" }, [
        adopt,
        el("span", {}, [
          `Keep this codelist's values: copy them into ${pv.source.name}'s Decodes where the NCI code matches (${pv.adoptable} term${pv.adoptable === 1 ? "" : "s"}). `,
          el("span", { class: "field-hint" }, "Usual for a CDISC pair: a CT TESTCD's Decode is the NCI preferred term (\"Albumin Measurement\"), its TEST value is the submission value (\"Albumin\")."),
        ]),
      ]));
      adopt.onchange = renderPreview;
    }
    const summary = [`${pv.rows.length} values`];
    if (counts.same) summary.push(`${counts.same} unchanged`);
    if (counts.adoptable) summary.push(`${counts.adoptable} ${keepMine ? "kept (source Decode updated)" : "changed to the source's Decode"}`);
    if (counts.new) summary.push(`${counts.new} new`);
    if (pv.dropped.length) summary.push(`${pv.dropped.length} removed`);
    previewBox.appendChild(el("div", { class: "link-summary" }, summary.join(" · ")));
    const STATE = { same: "unchanged", adoptable: keepMine ? "kept" : "changes", new: "new" };
    previewBox.appendChild(el("div", { class: "table-list link-preview" }, [el("table", { class: "rows" }, [
      el("thead", {}, [el("tr", {}, [el("th", {}, `${pv.source.name} code`), el("th", {}, "Value here after linking"), el("th", {}, "Now"), el("th", {}, "")])]),
      el("tbody", {}, pv.rows.map((r) => {
        const after = r.state === "adoptable" && keepMine ? r.current : r.value;
        return el("tr", { class: `link-state-${r.state}` }, [
          el("td", { class: "mono" }, r.source_code || ""),
          el("td", {}, after || ""),
          el("td", { class: "field-hint" }, r.current == null ? "-" : r.current),
          el("td", {}, el("span", { class: `link-badge state-${r.state === "adoptable" && keepMine ? "same" : r.state}` }, STATE[r.state])),
        ]);
      })),
    ])]));
    if (pv.dropped.length) {
      previewBox.appendChild(el("div", { class: "field-hint", style: "margin-top:6px;" },
        `Not in ${pv.source.name}, so removed from this codelist: ${pv.dropped.join(", ")}. Add them to ${pv.source.name} (with a Decode) to keep them.`));
    }
  }

  linkBtn.onclick = async () => {
    linkBtn.disabled = true;
    clear(errorBox);
    if (!(await saveBeforeTreeOperation())) { linkBtn.disabled = false; return; }
    try {
      const r = await apiSend("POST", "/api/codelist-links/link", { key, source: chosen, adopt: !!(pv.adoptable && adopt.checked) });
      close();
      await reloadAfterTreeOperation("codelists", key);
      const parts = [`Linked to ${pv.source.name}.`];
      if (r.adopted) parts.push(`${r.adopted} Decode(s) in ${pv.source.name} updated.`);
      showStatus(true, parts.join(" "));
    } catch (err) {
      errorBox.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))]));
      linkBtn.disabled = false;
    }
  };

  let deb;
  filter.oninput = () => { clearTimeout(deb); deb = setTimeout(renderList, 120); };
  list.appendChild(el("div", { class: "field-hint", style: "padding:8px;" }, "Finding candidates…"));
  apiGet(`/api/codelist-links/candidates?key=${encodeURIComponent(key)}`)
    .then((res) => {
      all = res.candidates;
      // Preselect a convincing match (a name pair, or most values / C-codes matching).
      const top = all[0];
      if (top && (top.name_pair || (res.term_count && Math.max(top.value_matches, top.nci_matches) >= Math.ceil(res.term_count / 2)))) {
        choose(top.key);
      } else renderList();
    })
    .catch((err) => { clear(list); list.appendChild(el("div", { class: "error-list" }, [el("div", {}, describeError(err))])); });

  close = openModal(`Link ${working.name || key} to another codelist`, () => body, null, { wide: true });
}
