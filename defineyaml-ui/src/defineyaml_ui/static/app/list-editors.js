// Card/table list editors: collapse, duplicate, reorder, building controls from field specs.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.


// Per-item collapse state, keyed by object identity rather than list index (so it
// survives reordering/insertion/removal of *other* items) and kept out of the data
// object itself (it must never end up in the JSON sent to the server). A list
// longer than COLLAPSE_DEFAULT_THRESHOLD starts collapsed - useful for a 150-variable
// dataset - a short one starts open.
const collapseState = new WeakMap();
const COLLAPSE_DEFAULT_THRESHOLD = 5;

function isCollapsed(item, list) {
  return collapseState.has(item) ? collapseState.get(item) : list.length > COLLAPSE_DEFAULT_THRESHOLD;
}

// Which field identifies an item within its list (checked in this order - the first
// one present on the item wins), and which field is its human-readable companion, per
// kind of card: Variable {name, label}, Term {code, decode}, Expression {context, -},
// StandardDef/Document/ValueListEntry/AnalysisResult {name, -}. A card with neither
// (RangeCheck: variable/comparator/values) duplicates with no prompt - nothing on it
// works as a name two entries could collide on.
const DUPLICATE_IDENTITY_FIELDS = ["name", "code", "context"];
const DUPLICATE_LABEL_FIELDS = ["label", "decode"];

// Resolves to a non-blank value not in `existingValues`, or null when cancelled - a clash
// is reported inline and the dialog stays open.
function promptUniqueValue(message, suggested, existingValues, title = "Choose a name") {
  return uiPrompt(message, suggested, {
    title,
    validate: (v) => (existingValues.includes(v) ? `"${v}" is already used in this list - duplicate names collide when the file builds. Pick a different one.` : null),
  });
}

// Deep-clones `item` and, if it has a name/code/context, prompts for a new one (and a
// new label/decode, if it has one) before returning it - never silently produces two
// list entries with the same identity, which would derive the same OID and hard-fail
// `define build`'s collision check. Returns null if the user cancels the identity
// prompt (a cancelled label prompt just keeps the original label).
async function duplicateItem(item, list) {
  const clone = JSON.parse(JSON.stringify(item));
  const idField = DUPLICATE_IDENTITY_FIELDS.find((f) => f in item);
  if (idField) {
    const existing = list.map((i) => i[idField]).filter((v) => v !== undefined);
    const newValue = await promptUniqueValue(`New ${idField} for the duplicate (must be unique in this list):`, `${item[idField]}_COPY`, existing, "Duplicate");
    if (newValue === null) return null;
    clone[idField] = newValue;
  }
  const labelField = DUPLICATE_LABEL_FIELDS.find((f) => f in item);
  if (labelField) {
    const newLabel = await uiPrompt(`New ${labelField} for the duplicate:`, item[labelField] || "", { title: "Duplicate", allowBlank: true });
    if (newLabel) clone[labelField] = newLabel;
  }
  return clone;
}

// A reusable "list of objects" editor: collapsible cards with a summary header, a
// remove button, and per-item fields built from `fields` (a spec array consumed by
// buildFieldFromSpec). `list` is mutated in place; card summaries are only re-read
// on add/remove/collapse-toggle, not on every keystroke, to avoid fighting
// text-input focus.
function cardListEditor(list, fields, opts) {
  const container = el("div", { class: "card-list" });
  const summary = opts.summary || ((item) => item.name || item.code || item.context || "");
  // Native HTML5 drag-and-drop: set on drag start, read (and cleared) on drop. Module-
  // scoped to this call's closure, not global, so dragging in one list can't be dropped
  // into another list's editor.
  let dragFromIdx = null;

  // Order is content here (CLAUDE.md §3: OrderNumber/KeySequence/etc. are always derived
  // from list position, never stored) - moving an item in this list is literally how a
  // user changes it, so this mutates `list` in place and marks the object dirty exactly
  // like editing any other field would.
  function moveItem(fromIdx, toIdx) {
    if (fromIdx === toIdx || fromIdx < 0 || fromIdx >= list.length || toIdx < 0 || toIdx >= list.length) return;
    const [moved] = list.splice(fromIdx, 1);
    list.splice(toIdx, 0, moved);
    notifyDirty();
    rerender();
  }

  function renderCard(item, idx) {
    const collapsed = isCollapsed(item, list);
    const card = el("div", {
      class: "expr-block",
      ondragover: (e) => {
        e.preventDefault();
        card.classList.add("drag-over");
      },
      ondragleave: () => card.classList.remove("drag-over"),
      ondrop: (e) => {
        e.preventDefault();
        card.classList.remove("drag-over");
        if (dragFromIdx !== null) moveItem(dragFromIdx, idx);
        dragFromIdx = null;
      },
    });
    const body = el("div", { hidden: collapsed || null });
    for (const spec of fields) {
      body.appendChild(buildFieldFromSpec(spec, item, { rerender }));
    }
    if (opts.extra) {
      const extra = opts.extra(item, () => (toggle.firstChild.textContent = `${collapsed ? "▸" : "▾"} ${summary(item) || `#${idx + 1}`}`));
      if (extra) body.appendChild(extra);
    }
    const toggle = el(
      "button",
      {
        type: "button",
        style: "border:none;background:none;cursor:pointer;font-weight:600;text-align:left;flex:1;padding:0;font-size:13px;",
        onclick: () => {
          collapseState.set(item, !isCollapsed(item, list));
          body.hidden = isCollapsed(item, list);
          toggle.firstChild.textContent = `${isCollapsed(item, list) ? "▸" : "▾"} ${summary(item) || `#${idx + 1}`}`;
        },
      },
      [el("span", {}, `${collapsed ? "▸" : "▾"} ${summary(item) || `#${idx + 1}`}`)]
    );
    const dragHandle = el(
      "span",
      {
        class: "drag-handle",
        draggable: "true",
        title: "Drag to reorder",
        ondragstart: (e) => {
          dragFromIdx = idx;
          e.dataTransfer.effectAllowed = "move";
        },
        ondragend: () => (dragFromIdx = null),
      },
      "⠿"
    );
    card.appendChild(
      el("div", { class: "expr-block-header" }, [
        dragHandle,
        toggle,
        el("button", { class: "row-move", type: "button", title: "Move up", disabled: idx === 0 ? "" : null, onclick: () => moveItem(idx, idx - 1) }, "▲"),
        el("button", { class: "row-move", type: "button", title: "Move down", disabled: idx === list.length - 1 ? "" : null, onclick: () => moveItem(idx, idx + 1) }, "▼"),
        ...(opts.rowActions ? opts.rowActions(item) : []),
        el(
          "button",
          {
            class: "row-duplicate",
            type: "button",
            title: "Duplicate",
            onclick: async () => {
              const copy = await duplicateItem(item, list);
              if (copy === null) return; // cancelled
              collapseState.set(copy, false); // a freshly duplicated item always opens expanded
              list.splice(idx + 1, 0, copy);
              notifyDirty();
              rerender();
            },
          },
          "⧉"
        ),
        el(
          "button",
          {
            class: "row-remove",
            type: "button",
            onclick: () => {
              list.splice(idx, 1);
              notifyDirty();
              rerender();
            },
          },
          "✕ remove"
        ),
      ])
    );
    card.appendChild(body);
    return card;
  }

  function rerender() {
    clear(container);
    if (list.length > 1) {
      container.appendChild(
        el("div", { style: "margin-bottom:8px;" }, [
          el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;margin-right:6px;", onclick: () => { list.forEach((i) => collapseState.set(i, true)); rerender(); } }, "Collapse all"),
          el("button", { class: "secondary", type: "button", style: "font-size:11px;padding:3px 8px;", onclick: () => { list.forEach((i) => collapseState.set(i, false)); rerender(); } }, "Expand all"),
        ])
      );
    }
    list.forEach((item, idx) => container.appendChild(renderCard(item, idx)));
    container.appendChild(
      el(
        "button",
        {
          class: "row-add",
          type: "button",
          onclick: () => {
            const item = opts.newItem();
            collapseState.set(item, false); // a freshly added item always opens expanded
            list.push(item);
            notifyDirty();
            rerender();
          },
        },
        opts.addLabel || "+ Add"
      )
    );
  }

  rerender();
  return container;
}

// Which columns a table shows, in order. fields[0] (the identity column - Name, Code,
// ...) is pinned first and always shown (it's also the sticky column). The rest follow
// listColumnState[columnsKey] when the user has arranged them; a field that preference
// doesn't know (added since, or only present with standard hints) keeps its spec
// position relative to its predecessor, and its spec `hidden` default.
function columnLayout(columnsKey, fields) {
  const [pinned, ...rest] = fields;
  const pref = columnsKey && listColumnState[columnsKey];
  if (!pref || !Array.isArray(pref.order)) {
    return { pinned, order: rest, hidden: new Set(rest.filter((f) => f.hidden).map((f) => f.key)) };
  }
  const byKey = new Map(rest.map((f) => [f.key, f]));
  const known = new Set(pref.order);
  const order = pref.order.filter((k) => byKey.has(k)).map((k) => byKey.get(k));
  rest.forEach((f, i) => {
    if (known.has(f.key)) return;
    const prev = i > 0 ? order.indexOf(rest[i - 1]) : -1;
    order.splice(prev + 1, 0, f);
  });
  const hidden = new Set(order.filter((f) => (known.has(f.key) ? (pref.hidden || []).includes(f.key) : f.hidden)).map((f) => f.key));
  return { pinned, order, hidden };
}

function saveColumnLayout(columnsKey, order, hidden) {
  if (order) listColumnState[columnsKey] = { order: order.map((f) => f.key), hidden: [...hidden] };
  else delete listColumnState[columnsKey];
  API.putEditorState({ list_columns: listColumnState }).catch(() => {});
}

// "⚙ Columns" - show/hide and reorder (drag or ▲▼) a table's columns. Applies live;
// the layout persists per list (listColumnState). The pinned identity column isn't listed.
function openColumnsDialog(columnsKey, fields, onChange) {
  openModal("Columns", () => {
    const box = el("div", { class: "columns-dialog" });
    let dragFrom = null;
    const render = () => {
      const { pinned, order, hidden } = columnLayout(columnsKey, fields);
      const commit = (newOrder, newHidden) => {
        saveColumnLayout(columnsKey, newOrder, newHidden);
        onChange();
        render();
      };
      const move = (from, to) => {
        if (to < 0 || to >= order.length || from === to) return;
        const next = order.slice();
        next.splice(to, 0, next.splice(from, 1)[0]);
        commit(next, hidden);
      };
      clear(box);
      box.appendChild(el("div", { class: "field-hint", style: "margin-bottom:8px;" },
        `${pinned.label} stays first. Hidden columns are still edited in each row's ⤢ details.`));
      const list = el("div", { class: "columns-list" });
      order.forEach((f, i) => {
        const cb = el("input", { type: "checkbox" });
        cb.checked = !hidden.has(f.key);
        cb.addEventListener("change", () => {
          const h = new Set(hidden);
          if (cb.checked) h.delete(f.key); else h.add(f.key);
          commit(order, h);
        });
        list.appendChild(el("div", {
          class: "columns-row",
          ondragover: (e) => { e.preventDefault(); e.currentTarget.classList.add("drag-over"); },
          ondragleave: (e) => e.currentTarget.classList.remove("drag-over"),
          ondrop: (e) => { e.preventDefault(); if (dragFrom !== null) move(dragFrom, i); dragFrom = null; },
        }, [
          el("span", { class: "drag-handle", draggable: "true", title: "Drag to reorder", ondragstart: (e) => { dragFrom = i; e.dataTransfer.effectAllowed = "move"; }, ondragend: () => (dragFrom = null) }, "⠿"),
          el("label", {}, [cb, ` ${f.label}`]),
          el("button", { class: "row-move", type: "button", title: "Move up", disabled: i === 0 ? "" : null, onclick: () => move(i, i - 1) }, "▲"),
          el("button", { class: "row-move", type: "button", title: "Move down", disabled: i === order.length - 1 ? "" : null, onclick: () => move(i, i + 1) }, "▼"),
        ]));
      });
      box.appendChild(list);
      box.appendChild(el("div", { class: "columns-actions" }, [
        el("button", { class: "secondary", type: "button", onclick: () => commit(order, new Set()) }, "Show all"),
        el("button", { class: "secondary", type: "button", onclick: () => { saveColumnLayout(columnsKey, null); onChange(); render(); } }, "Reset to default"),
      ]));
    };
    render();
    return box;
  }, null, { small: true });
}

// One item's every field as a form - the "card" for a single row of a wide table,
// including columns the table hides. ‹ › step through the rows currently shown (the
// filter applies). Edits write straight into the item; closing re-renders the table.
function openRowDetails(list, fields, opts, startItem, shownItems, onClose) {
  let item = startItem;
  let titleEl = null;
  const body = el("div", { class: "row-details" });
  const show = () => {
    const pos = shownItems.indexOf(item);
    if (titleEl) titleEl.textContent = opts.details.title ? opts.details.title(item) : "Details";
    clear(body);
    const go = (d) => { item = shownItems[pos + d]; show(); };
    body.appendChild(el("div", { class: "row-details-nav" }, [
      el("button", { class: "secondary", type: "button", disabled: pos <= 0 ? "" : null, onclick: () => go(-1), title: "Previous (Alt+↑)" }, "‹ Previous"),
      el("span", { class: "list-count" }, `${pos + 1} of ${shownItems.length}`),
      el("button", { class: "secondary", type: "button", disabled: pos >= shownItems.length - 1 ? "" : null, onclick: () => go(1), title: "Next (Alt+↓)" }, "Next ›"),
    ]));
    const grid = el("div", { class: "row-details-grid" });
    for (const spec of fields) grid.appendChild(buildFieldFromSpec(spec, item, { rerender: show }));
    body.appendChild(grid);
    if (opts.extra) {
      const extra = opts.extra(item, () => {});
      if (extra) body.appendChild(extra);
    }
    const first = grid.querySelector("input:not([type=checkbox]):not([disabled]), select");
    if (first) first.focus();
  };
  body.addEventListener("keydown", (e) => {
    if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    // commit the focused control first (some fields write on change, not input)
    if (document.activeElement) document.activeElement.dispatchEvent(new Event("change", { bubbles: true }));
    const btn = body.querySelectorAll(".row-details-nav button")[e.key === "ArrowUp" ? 0 : 1];
    if (btn && !btn.disabled) btn.click();
  });
  openModal("", () => body, onClose, { wide: true });
  titleEl = body.closest(".modal").querySelector(".modal-title");
  show();
}

// Same list/fields/opts shape as cardListEditor - one row per item, one column per
// field. Reuses duplicateItem()'s identity-uniqueness prompt and the same in-place
// moveItem() mutation cardListEditor uses, so the two layouts can't drift in what they
// allow. Options beyond cardListEditor's:
//   columnsKey - enables "⚙ Columns" (show/hide/reorder, persisted under that key)
//   details    - {title(item)}: a ⤢ per row opens every field of that item as a form
// opts.sortable: clicking a column header sorts the list itself (asc, then desc) - a real
// reorder, not a view, since row order is what define.xml's OrderNumber is derived from.
// Blank values sort last both ways; numbers numerically; text naturally ("A2" < "A10").
function sortValue(v) {
  if (v === null || v === undefined || v === "") return null;
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "number") return v;
  if (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v))) return Number(v);
  return typeof v === "string" ? v : JSON.stringify(v);
}
function sortList(list, key, dir) {
  const sign = dir === "desc" ? -1 : 1;
  const keyed = list.map((item, i) => ({ item, i, v: sortValue(get(item, key)) }));
  keyed.sort((a, b) => {
    if (a.v === null || b.v === null) return a.v === null ? (b.v === null ? a.i - b.i : 1) : -1;
    const c = typeof a.v === "number" && typeof b.v === "number"
      ? a.v - b.v
      : String(a.v).localeCompare(String(b.v), undefined, { numeric: true, sensitivity: "base" });
    return c ? sign * c : a.i - b.i; // stable
  });
  list.splice(0, list.length, ...keyed.map((k) => k.item));
}

function tableListEditor(list, fields, opts) {
  const container = el("div", { class: "table-list-wrap" });
  let dragFromIdx = null;
  let cols = fields;
  let sorted = null; // {key, dir} of the last header sort, until a manual reorder

  function moveItem(fromIdx, toIdx) {
    if (fromIdx === toIdx || fromIdx < 0 || fromIdx >= list.length || toIdx < 0 || toIdx >= list.length) return;
    const [moved] = list.splice(fromIdx, 1);
    list.splice(toIdx, 0, moved);
    sorted = null;
    notifyDirty();
    rerender();
  }

  function sortBy(spec) {
    const dir = sorted && sorted.key === spec.key && sorted.dir === "asc" ? "desc" : "asc";
    sortList(list, spec.key, dir);
    sorted = { key: spec.key, dir };
    notifyDirty();
    rerender();
  }
  const canSort = (spec) => opts.sortable && spec.key && !["custom", "oid"].includes(spec.kind);
  function headerCell(spec) {
    if (!canSort(spec)) return el("th", { "data-col": spec.key || null }, spec.label);
    const on = sorted && sorted.key === spec.key;
    return el("th", { "data-col": spec.key, "aria-sort": on ? (sorted.dir === "asc" ? "ascending" : "descending") : null }, [
      el("button", {
        type: "button", class: "th-sort" + (on ? " active" : ""),
        title: `Sort rows by ${spec.label} (${on && sorted.dir === "asc" ? "descending" : "ascending"}) - this reorders them, and row order is what define.xml's OrderNumber follows`,
        onclick: () => sortBy(spec),
      }, [spec.label, el("span", { class: "th-sort-mark", "aria-hidden": "true" }, on ? (sorted.dir === "asc" ? "▲" : "▼") : "↕")]),
    ]);
  }

  function renderRow(item, idx) {
    const row = el("tr", {
      class: "array-item",
      ondragover: (e) => {
        e.preventDefault();
        row.classList.add("drag-over");
      },
      ondragleave: () => row.classList.remove("drag-over"),
      ondrop: (e) => {
        e.preventDefault();
        row.classList.remove("drag-over");
        if (dragFromIdx !== null) moveItem(dragFromIdx, idx);
        dragFromIdx = null;
      },
    });
    row.appendChild(
      el("td", { class: "row-table-handle" }, filterText ? [] : [
        el("span", { class: "drag-handle", draggable: "true", title: "Drag to reorder", ondragstart: (e) => { dragFromIdx = idx; e.dataTransfer.effectAllowed = "move"; }, ondragend: () => (dragFromIdx = null) }, "⠿"),
        el("button", { class: "row-move", type: "button", title: "Move up", disabled: idx === 0 ? "" : null, onclick: () => moveItem(idx, idx - 1) }, "▲"),
        el("button", { class: "row-move", type: "button", title: "Move down", disabled: idx === list.length - 1 ? "" : null, onclick: () => moveItem(idx, idx + 1) }, "▼"),
      ])
    );
    for (const spec of cols) {
      row.appendChild(el("td", { "data-col": spec.key || null }, buildCellFromSpec(spec, item, { rerender })));
    }
    row.appendChild(
      el("td", { class: "row-table-actions" }, [
        opts.details && el("button", {
          class: "row-duplicate", type: "button", title: "Edit every field of this row (incl. hidden columns)",
          onclick: () => openRowDetails(list, fields, opts, item, list.filter(matches), rerender),
        }, "⤢"),
        ...(opts.rowActions ? opts.rowActions(item) : []),
        el(
          "button",
          {
            class: "row-duplicate",
            type: "button",
            title: "Duplicate",
            onclick: async () => {
              const copy = await duplicateItem(item, list);
              if (copy === null) return; // cancelled
              list.splice(idx + 1, 0, copy);
              notifyDirty();
              rerender();
            },
          },
          "⧉"
        ),
        el("button", { class: "row-remove", type: "button", title: "Remove", onclick: () => { list.splice(idx, 1); notifyDirty(); rerender(); } }, "✕"),
      ].filter(Boolean))
    );
    return row;
  }

  // opts.extra (a nested Origin editor, a where-clause/Item sub-form, ...) has no
  // column of its own - it goes in a full-width row directly under the item's row, so
  // switching views never hides something the card layout could edit. The refresh
  // callback cardListEditor passes to opts.extra (for updating a collapsed card's own
  // summary text) has no equivalent here - table rows aren't collapsible - so it's a
  // no-op; nothing currently defined uses that callback anyway.
  function renderExtraRow(item) {
    const content = opts.extra(item, () => {});
    if (!content) return null;
    return el("tr", { class: "array-item-extra" }, [el("td", { colspan: String(cols.length + 2) }, [content])]);
  }

  // A long list (ADSL's ~150 variables, a 40-term codelist) gets a filter box that hides
  // rows not containing the text in any field. View-only: it never changes `list`, and
  // add/reorder still act on the full list (reordering while filtered is disabled so a
  // "move up" can't jump over hidden rows unexpectedly).
  const FILTER_MIN_ROWS = 12;
  let filterText = "";
  const filterInput = el("input", { type: "search", placeholder: "Filter rows…", "aria-label": "Filter rows" });
  const countLabel = el("span", { class: "list-count" });
  filterInput.addEventListener("input", () => { filterText = filterInput.value.trim().toLowerCase(); rerender(); });
  filterInput.addEventListener("keydown", (e) => { if (e.key === "Escape" && filterInput.value) { e.stopPropagation(); filterInput.value = ""; filterText = ""; rerender(); } });
  const columnsBtn = opts.columnsKey
    ? el("button", { class: "secondary list-columns-btn", type: "button", title: "Show, hide or reorder columns", onclick: () => openColumnsDialog(opts.columnsKey, fields, rerender) })
    : null;
  const extrasBox = el("span", { class: "list-toolbar-extras" });
  const toolbar = el("div", { class: "list-toolbar" }, [filterInput, countLabel, el("span", { class: "list-toolbar-spacer" }), extrasBox, columnsBtn].filter(Boolean));
  const host = el("div", { class: "table-list" });

  function matches(item) {
    if (!filterText) return true;
    return JSON.stringify(item).toLowerCase().includes(filterText);
  }

  function rerender() {
    if (opts.columnsKey) {
      const layout = columnLayout(opts.columnsKey, fields);
      cols = [layout.pinned, ...layout.order.filter((f) => !layout.hidden.has(f.key))];
      columnsBtn.textContent = layout.hidden.size ? `⚙ Columns · ${layout.hidden.size} hidden` : "⚙ Columns";
    }
    clear(container);
    clear(host);
    const showFilter = list.length >= FILTER_MIN_ROWS || !!filterText;
    filterInput.hidden = !showFilter;
    countLabel.hidden = !showFilter;
    clear(extrasBox);
    // opts.toolbar(rerender) -> extra toolbar controls (the codelist's "Rank = row order").
    const extras = opts.toolbar && list.length ? opts.toolbar(rerender).filter(Boolean) : [];
    extras.forEach((x) => extrasBox.appendChild(x));
    if (showFilter || ((columnsBtn || extras.length) && list.length)) container.appendChild(toolbar);
    // An empty list is just its "+ Add" button - no empty bordered grid.
    if (list.length) container.appendChild(host);
    const tbody = el("tbody", {});
    let shown = 0;
    list.forEach((item, idx) => {
      if (!matches(item)) return;
      shown += 1;
      tbody.appendChild(renderRow(item, idx));
      if (opts.extra) {
        const extraRow = renderExtraRow(item);
        if (extraRow) tbody.appendChild(extraRow);
      }
    });
    countLabel.textContent = filterText ? `${shown} of ${list.length} rows` : `${list.length} rows`;
    container.classList.toggle("is-filtered", !!filterText);
    if (filterText && !shown) {
      tbody.appendChild(el("tr", {}, [el("td", { colspan: String(cols.length + 2), class: "field-hint", style: "padding:12px;" }, "No rows match the filter.")]));
    }
    const table = el("table", { class: "rows" }, [
      el("thead", {}, [el("tr", {}, [el("th", {}, ""), ...cols.map(headerCell), el("th", { class: "row-table-actions" }, "")])]),
      tbody,
    ]);
    host.appendChild(table);
    container.appendChild(
      el(
        "button",
        {
          class: "row-add",
          type: "button",
          onclick: () => {
            if (filterText) { filterInput.value = ""; filterText = ""; }
            list.push(opts.newItem());
            notifyDirty();
            rerender();
            // Bring the new row into view and focus its first field.
            const rows = host.querySelectorAll("tr.array-item");
            const last = rows[rows.length - 1];
            if (last) {
              last.scrollIntoView({ block: "nearest" });
              const f = last.querySelector("input:not([type=checkbox]):not([disabled]), select");
              if (f) f.focus();
            }
          },
        },
        opts.addLabel || "+ Add"
      )
    );
  }

  rerender();
  return container;
}

// A clipped table cell (a long path such as Local CSV) shows its full text on hover.
document.addEventListener("mouseover", (e) => {
  const c = e.target.closest && e.target.closest(".table-list td input[type=text]");
  if (!c || (c.title && !c.dataset.autoTitle)) return;
  if (c.scrollWidth > c.clientWidth) {
    c.title = c.value;
    c.dataset.autoTitle = "1";
  } else if (c.dataset.autoTitle) c.removeAttribute("title");
});

// spec: {key, label, kind: 'text'|'number'|'checkbox'|'select'|'ref'|'stringlist', options?, hint?, validate?}
// `validate(value, item)` -> null | "error" | {msg, warn:true}; wired through attachValidation.
function buildFieldFromSpec(spec, item, ctx = {}) {
  const value = get(item, spec.key);
  const onChange = (v) => set(item, spec.key, v);
  const v = spec.validate ? (x) => spec.validate(x, item) : undefined;
  switch (spec.kind) {
    case "custom":
      return spec.render(item, ctx); // returns a complete element (its own .field-row)
    case "number":
      return numberField(spec.label, value, onChange, { hint: spec.hint, validate: v });
    case "checkbox":
      return checkboxField(spec.label, value, onChange);
    case "yesonly":
      return yesOnlyField(spec.label, item, spec.key, spec.hint);
    case "oid":
      return fieldRow(spec.label, oidOverrideControl(item), spec.hint || "Blank = derived (the normal case).");
    case "select":
      return selectField(spec.label, value, typeof spec.options === "function" ? spec.options(item) : spec.options, onChange, { ...spec, validate: v });
    case "ref":
      return refField(spec.label, value, onChange, { hint: spec.hint, validate: v, suggestions: spec.suggest ? spec.suggest(item) : undefined, onPicker: spec.picker });
    case "stringlist":
      return attachValidation(stringListField(spec.label, value, onChange, spec.hint), v);
    case "textarea":
      return textareaField(spec.label, value, onChange, { ...spec, validate: v });
    default:
      return textField(spec.label, value, onChange, { ...textOpts(spec, item, ctx), validate: v });
  }
}

// A text field spec can carry `suggest(item) -> string[]` (datalist), `disabled(item)`,
// and `onCommit(item, value)` (mutate the item, then re-render the whole list so
// sibling fields reflect it) - used by the CT-aware codelist term editor.
function textOpts(spec, item, ctx) {
  const opts = { hint: spec.hint, placeholder: spec.placeholder };
  if (spec.suggest) opts.suggestions = spec.suggest(item) || [];
  if (spec.disabled) opts.disabled = spec.disabled(item);
  if (spec.onCommit) {
    opts.onCommit = (v, input) => {
      // The committing input itself - by `change`, document.activeElement is already <body>.
      const anchor = input;
      set(item, spec.key, v);
      spec.onCommit(item, v);
      notifyDirty();
      if (ctx.rerender) rerenderKeepingFocus(ctx.rerender, anchor);
    };
  }
  return opts;
}

// A commit fires on `change` - mid-way through focus moving to the next field. Re-rendering
// right then replaces the element focus is heading to, so focus fell to <body> and the next
// thing typed (a term's Decode after its Code) went nowhere. Instead: let focus land, note
// where it is (row + column in a table, else its position among the editor's controls) and
// the caret, re-render, and put it back. Focus that left the editor (a dialog) is left alone.
function rerenderKeepingFocus(rerender, anchor) {
  const root = (anchor && anchor.closest && anchor.closest(".table-list-wrap, .card-list, .row-details, .modal-body")) || null;
  setTimeout(() => {
    const a = document.activeElement;
    if (!root || !a || a === document.body || !root.contains(a)) {
      rerender();
      return;
    }
    const controls = () => [...root.querySelectorAll("input, select, textarea, button")];
    const tr = a.closest("tr.array-item");
    const td = a.closest("td[data-col]");
    const rowIdx = tr ? [...root.querySelectorAll("tr.array-item")].indexOf(tr) : -1;
    const col = td ? td.dataset.col : null;
    const inCell = td ? [...td.querySelectorAll("input, select, textarea, button")].indexOf(a) : -1;
    const flatIdx = controls().indexOf(a);
    const sel = typeof a.selectionStart === "number" ? [a.selectionStart, a.selectionEnd] : null;
    rerender();
    let b = null;
    if (rowIdx >= 0 && col) {
      const cell = root.querySelectorAll("tr.array-item")[rowIdx]?.querySelector(`td[data-col="${CSS.escape(col)}"]`);
      b = cell ? cell.querySelectorAll("input, select, textarea, button")[Math.max(inCell, 0)] : null;
    }
    if (!b) b = controls()[flatIdx] || null;
    if (!b || b.disabled) return;
    b.focus();
    if (sel && typeof b.selectionStart === "number") {
      try { b.setSelectionRange(sel[0], sel[1]); } catch { /* not a text control */ }
    }
  }, 0);
}

// Same field specs as buildFieldFromSpec, bare (no label/hint) - one <td> cell in
// tableListEditor's row-per-item layout, where the column header already is the label.
function buildCellFromSpec(spec, item, ctx = {}) {
  const value = get(item, spec.key);
  const onChange = (v) => set(item, spec.key, v);
  // In a table cell the column header is the only label, so an empty control shows the
  // field name as placeholder text.
  const ph = spec.label;
  let control;
  switch (spec.kind) {
    case "custom":
      return spec.render(item, { ...ctx, cell: true });
    case "number":
      control = numberControl(value, onChange, { placeholder: ph }); break;
    case "checkbox":
      return checkboxControl(value, onChange);
    case "yesonly":
      return yesOnlyControl(item, spec.key);
    case "oid":
      return oidOverrideControl(item);
    case "select":
      control = selectControl(value, typeof spec.options === "function" ? spec.options(item) : spec.options, onChange, { ...spec, placeholder: ph }); break;
    case "ref":
      control = refControl(value, onChange, { placeholder: ph, suggestions: spec.suggest ? spec.suggest(item) : undefined, onPicker: spec.picker }); break;
    case "stringlist":
      control = stringListControl(value, onChange, { placeholder: ph }); break;
    case "textarea":
      control = textareaControl(value, onChange, { ...spec, placeholder: ph }); break;
    default: {
      const opts = textOpts(spec, item, ctx);
      if (!opts.placeholder) opts.placeholder = ph;
      control = textControl(value, onChange, opts);
    }
  }
  if (!spec.validate) return control;
  return attachValidation(el("div", { class: "cell-wrap" }, [control]), (v) => spec.validate(v, item));
}
