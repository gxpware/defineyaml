// "Check define.xml": the dialog, and the last result kept in client state so its
// findings stay on screen - sidebar badges, the editor's Problems panel, the overview.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

// ---------------------------------------------------------------------------
// Last check result
// ---------------------------------------------------------------------------

// {data, at: Date, stale} from GET /api/check, or null. Only the Check button sets it
// (never run automatically); a write to the tree marks it stale; opening another tree
// reloads the page, which drops it.
let checkResult = null;
// Bumped on every write, so a result that raced a save is born stale.
let treeWrites = 0;

function markCheckStale() {
  treeWrites += 1;
  if (!checkResult || checkResult.stale) return;
  checkResult.stale = true;
  refreshCheckViews();
}

// Errors and warnings over the whole result. A build error is normally also lint's
// "xref" finding, so it only counts on its own when lint didn't report it.
function checkTotals() {
  const d = checkResult.data;
  const count = (sev) => d.findings.filter((f) => f.severity === sev).length;
  const buildOnly = d.build_error && !d.findings.some((f) => f.rule === "xref") ? 1 : 0;
  return { errors: count("error") + (d.xsd || []).length + buildOnly, warnings: count("warning") };
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function checkTime() {
  return checkResult.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function findingsFor(kind, key) {
  return checkResult ? checkResult.data.findings.filter((f) => f.kind === kind && f.key === key) : [];
}

// The count badge for a sidebar row (or, given several rows' findings, a group header).
// Red with any error, amber with warnings only; info findings don't badge.
function findingsBadge(findings) {
  const errors = findings.filter((f) => f.severity === "error").length;
  const warnings = findings.filter((f) => f.severity === "warning").length;
  if (!errors && !warnings) return null;
  const text = [errors && plural(errors, "error"), warnings && plural(warnings, "warning")].filter(Boolean).join(", ") +
    (checkResult.stale ? " - checked before your last save" : " from the last check");
  return el("span", { class: `check-badge ${errors ? "error" : "warning"}${checkResult.stale ? " stale" : ""}`, role: "img", title: text, "aria-label": text }, String(errors + warnings));
}

// An unused object already says so with its badge - the orphan finding adds nothing.
function itemFindings(kind, item) {
  return findingsFor(kind, item.key).filter((f) => !(item.orphan && f.rule === "orphan"));
}

function staleNote() {
  if (!checkResult || !checkResult.stale) return null;
  return el("span", { class: "check-stale" }, [
    "checked before your last save - ",
    el("button", { class: "link-btn", type: "button", onclick: (e) => { e.preventDefault(); openCheckPanel(); } }, "Re-check"),
  ]);
}

function refreshCheckViews() {
  if (document.getElementById("sidebar-tree")) {
    renderSidebar();
    updateCheckButton();
  }
  renderProblemsPanel();
  renderCheckSummary();
}

function updateCheckButton() {
  const btn = document.getElementById("check-button");
  if (!btn) return;
  clear(btn);
  btn.appendChild(document.createTextNode("✓ Check define.xml"));
  if (!checkResult) return;
  const { errors, warnings } = checkTotals();
  const add = (n, cls, word) => n && btn.appendChild(el("span", { class: `check-badge ${cls}${checkResult.stale ? " stale" : ""}`, role: "img", title: plural(n, word), "aria-label": plural(n, word) }, String(n)));
  add(errors, "error", "error");
  add(warnings, "warning", "warning");
  btn.title = `Last check ${checkTime()}: ${plural(errors, "error")}, ${plural(warnings, "warning")}${checkResult.stale ? " - before your last save" : ""}. Click to check again.`;
}

// ---------------------------------------------------------------------------
// Overview summary and the editor's Problems panel
// ---------------------------------------------------------------------------

function renderCheckSummary() {
  const host = document.getElementById("check-summary");
  if (!host) return;
  clear(host);
  if (!checkResult) return;
  const { errors, warnings } = checkTotals();
  host.appendChild(el("div", { class: `check-verdict ${errors ? "error" : warnings ? "warn" : "ok"}` }, [
    el("span", {}, `Last check: ${plural(errors, "error")}, ${plural(warnings, "warning")} · ${checkTime()}`),
    staleNote(),
    el("button", { class: "link-btn", type: "button", onclick: () => openCheckPanel({ cached: true }) }, "Show results"),
  ]));
}

function renderProblemsPanel() {
  const host = document.getElementById("problems-host");
  if (!host) return;
  const wasOpen = host.firstChild ? host.firstChild.open : true;
  clear(host);
  if (!state.selection || state.isNew) return;
  const { kind, key } = state.selection;
  const order = { error: 0, warning: 1, info: 2 };
  const findings = findingsFor(kind, key).sort((a, b) => order[a.severity] - order[b.severity]);
  if (!findings.length) return;
  host.appendChild(el("details", { class: "problems-panel", open: wasOpen ? "" : null }, [
    el("summary", {}, [el("span", { class: "usages-title" }, `Problems (${findings.length})`), staleNote()]),
    ...findings.map((f) => el("div", { class: `check-row ${f.severity}` }, [
      el("b", {}, `${f.severity} · ${f.rule}`), "  ", f.message,
      kind === "datasets" && f.variable
        ? el("button", { class: "link-btn problem-jump", type: "button", onclick: () => jumpToVariable(f.variable) }, `Show ${f.variable}`)
        : null,
    ])),
  ]));
}

// Scroll to a variable's row and mark it for a moment.
function jumpToVariable(name) {
  const host = document.querySelector("#editor-body .variables-host");
  if (!host) return showStatus(false, "Switch to the Form view to see the variable.");
  const filter = host.querySelector(".list-toolbar input[type=search]");
  if (filter && filter.value) {
    filter.value = "";
    filter.dispatchEvent(new Event("input"));
  }
  const input = [...host.querySelectorAll('tr.array-item td[data-col="name"] input')].find((i) => i.value === name);
  if (!input) return showStatus(false, `No variable ${name} in the list.`);
  const row = input.closest("tr");
  row.scrollIntoView({ block: "center" });
  input.focus({ preventScroll: true });
  row.classList.add("row-flash");
  setTimeout(() => row.classList.remove("row-flash"), 2500);
}

// ---------------------------------------------------------------------------
// The dialog
// ---------------------------------------------------------------------------

const CHECK_FILTER_MIN = 10;

// GET /api/check - lint findings, the build, then XSD validation of the built document.
// Saved files only, so unsaved edits are saved (or flagged) first. `cached` shows the
// stored result without running again.
async function openCheckPanel({ cached = false } = {}) {
  cached = cached === true && !!checkResult;
  if (!cached && state.dirty && currentSave) await currentSave();
  const body = el("div", {}, [loadingBlock("Building and validating…")]);
  const close = openModal("Check define.xml", () => body, null, { wide: true });
  if (!cached) {
    const writes = treeWrites;
    let data;
    try {
      data = await apiGet("/api/check");
    } catch (err) {
      clear(body);
      body.appendChild(el("div", { class: "error-list" }, describeError(err)));
      return;
    }
    checkResult = { data, at: new Date(), stale: writes !== treeWrites };
    refreshCheckViews();
  }
  renderCheckResult(body, close);
}

function renderCheckResult(body, close) {
  const r = checkResult.data;
  clear(body);
  const go = (kind, key) => async (e) => {
    e.preventDefault();
    close();
    await navigateTo(kind, key); // asks about unsaved edits itself
  };
  const errors = r.findings.filter((f) => f.severity === "error");
  const xsdErrors = r.xsd || [];
  let verdict;
  if (r.build_error) verdict = ["error", "define.xml can't be built - fix the error below first."];
  else if (!r.xsd_available) verdict = ["warn", "define.xml builds, but schema validation didn't run: the Define-XML schemas weren't found (set DEFINEYAML_SCHEMA_DIR to the define-xml/schema folder)."];
  else if (xsdErrors.length) verdict = ["error", `define.xml builds but is not schema-valid: ${xsdErrors.length} error(s).`];
  else verdict = ["ok", "define.xml builds and is valid against the Define-XML 2.1 / ARM 1.0 schema."];
  body.appendChild(helperCheckLine());
  body.appendChild(el("div", { class: `check-verdict ${verdict[0]}` }, verdict[1]));
  if (verdict[0] === "ok" && errors.length) body.appendChild(el("div", { class: "field-hint" }, "Lint still reports errors below - rules the schema can't express."));
  if (checkResult.stale) body.appendChild(el("div", { class: "field-hint" }, "Checked before your last save."));

  const rows = []; // {node, severity, text}
  const groups = [];
  const group = (title, severity, entries) => {
    if (!entries.length) return null;
    const made = entries.map((content) => {
      const node = el("div", { class: `check-row ${severity}` }, content);
      const row = { node, severity, text: `${title} ${node.textContent}`.toLowerCase() };
      rows.push(row);
      return row;
    });
    const node = el("details", { class: "check-group", open: "" }, [
      el("summary", {}, `${title} (${entries.length})`),
      ...made.map((m) => m.node),
    ]);
    groups.push({ node, rows: made });
    return node;
  };
  const list = el("div", {});
  const section = (title, nodes) => {
    const shown = nodes.filter(Boolean);
    if (!shown.length) return;
    list.appendChild(el("div", { class: "check-section" }, [el("h4", { class: "sub-heading" }, title), el("div", { class: "check-list" }, shown)]));
  };
  if (r.build_error) section("Build", [group("Build error", "error", [[r.build_error]])]);
  section(`Schema (XSD) (${xsdErrors.length})`, [group("XSD", "error", xsdErrors.map((e) => [
    el("div", {}, e.message.replace(/\{https?:[^}]*\}/g, "")),
    el("div", { class: "field-hint" }, `${e.context ? e.context + " · " : ""}define.xml line ${e.line}`),
  ]))]);
  const lint = [];
  for (const severity of ["error", "warning", "info"]) {
    const byRule = new Map();
    for (const f of r.findings.filter((x) => x.severity === severity)) {
      if (!byRule.has(f.rule)) byRule.set(f.rule, []);
      byRule.get(f.rule).push(f);
    }
    for (const rule of [...byRule.keys()].sort()) {
      lint.push(group(`${severity} · ${rule}`, severity, byRule.get(rule).map((f) => [
        el("div", {}, f.message),
        f.kind ? el("a", { href: hashFor(f.kind, f.key), class: "field-hint", onclick: go(f.kind, f.key) }, `open ${f.kind}/${f.key}`) : null,
      ])));
    }
  }
  section(`Lint (${r.findings.length})`, lint);

  if (rows.length > CHECK_FILTER_MIN) {
    const text = el("input", { type: "search", placeholder: "Filter findings…", "aria-label": "Filter findings" });
    const severity = el("select", { "aria-label": "Severity" }, [["", "All severities"], ["error", "Errors"], ["warning", "Warnings"], ["info", "Info"]].map(([v, t]) => el("option", { value: v }, t)));
    const count = el("span", { class: "list-count" });
    const apply = () => {
      const q = text.value.trim().toLowerCase();
      let shown = 0;
      for (const row of rows) {
        row.node.hidden = !((!severity.value || row.severity === severity.value) && row.text.includes(q));
        if (!row.node.hidden) shown += 1;
      }
      for (const g of groups) g.node.hidden = g.rows.every((row) => row.node.hidden);
      for (const s of list.children) s.hidden = [...s.querySelectorAll(".check-group")].every((g) => g.hidden);
      count.textContent = `${shown} of ${rows.length}`;
    };
    text.addEventListener("input", apply);
    severity.addEventListener("change", apply);
    body.appendChild(el("div", { class: "list-toolbar check-filter" }, [text, severity, count]));
    apply();
  }
  body.appendChild(list);
  body.appendChild(el("div", { style: "margin-top:10px;display:flex;gap:8px;" }, [
    el("button", { class: "secondary", type: "button", onclick: () => { close(); openCheckPanel(); } }, "Re-check"),
    el("button", { class: "secondary", type: "button", onclick: () => window.open("/api/render/xml", "_blank") }, "View define.xml"),
  ]));
}
