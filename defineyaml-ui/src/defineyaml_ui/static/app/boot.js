// Tree identity, sidebar actions, check panel, boot().
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

// Set by applyTreeIdentity(): "Study - Protocol" and the tree's path, for the tab
// title, the sidebar header and the overview page.
let treeTitle = "";
let treeSource = "";
// The define.html link's current target (the stylesheet picker rewrites it).
let htmlHref = "/api/render/html";
function currentHtmlHref() {
  return htmlHref;
}

async function applyTreeIdentity() {
  // The only way to tell two `define edit` tabs on different studies apart - both the
  // browser tab title and the in-page sidebar header otherwise just say "define edit".
  // Best-effort throughout: an old server without /api/info, or a study.yaml that
  // hasn't been filled in yet, just falls back to the generic title rather than erroring.
  let source = null;
  try {
    source = (await API.info()).source;
  } catch {
    /* no-op */
  }
  let studyName = null;
  let protocolName = null;
  try {
    const study = await API.get("study", "study");
    const s = study.data && study.data.study;
    studyName = s && s.name;
    protocolName = s && s.protocol_name;
  } catch {
    /* no-op */
  }

  const label = [studyName, protocolName].filter(Boolean).join(" - ");
  treeTitle = label;
  treeSource = source || "";
  document.title = label ? `${label} - define edit` : "define edit";

  const header = document.getElementById("sidebar-header");
  if (!header) return;
  clear(header);
  header.appendChild(el("button", { class: "sidebar-header-title", type: "button", title: "Overview of this tree", onclick: () => goHome() }, label || "define edit"));
  header.appendChild(el("div", { class: "sidebar-header-meta" }, [
    source ? el("div", { class: "sidebar-header-path", title: source }, source) : el("div", { class: "sidebar-header-path" }),
    // Switch to a different define tree without restarting the server - the launcher
    // (renderSetup) opens over the editor; picking a tree reloads onto it.
    el("button", {
      class: "sidebar-switch",
      type: "button",
      title: "Open a different define tree, or create one",
      onclick: async () => {
        if (!(await confirmDiscard("Leave this tree? Unsaved changes will be lost."))) return;
        clearTimeout(autosaveTimer);
        state.dirty = false;
        currentSave = null;
        renderSetup();
      },
    }, "Switch…"),
  ]));
}

// Plain links, not fetch()-driven buttons: /api/render/xml and /api/render/html each
// return the whole rendered document directly (Content-Type: application/xml or
// text/html), so target="_blank" is the entire implementation - the browser's own tab
// renders or downloads it, right-click/middle-click "open in new tab" both work for
// free, and a build failure (LinkError -> 422) shows up as the browser's own error
// page in that tab rather than needing to be caught and displayed here.
function renderSidebarActions() {
  const box = document.getElementById("sidebar-actions");
  if (!box) return;
  clear(box);
  box.appendChild(el("button", {
    class: "sidebar-action-link primary-action wide",
    type: "button",
    title: "Lint the tree, build define.xml and validate it against the Define-XML 2.1 schema",
    onclick: () => openCheckPanel(),
  }, "✓ Check define.xml"));
  const htmlLink = el("a", { class: "sidebar-action-link", href: htmlHref, target: "_blank", title: "Build define.xml and render define.html from it" }, ["define.html", el("span", { class: "ext" }, "↗")]);
  box.appendChild(htmlLink);
  box.appendChild(el("a", { class: "sidebar-action-link", href: "/api/render/xml", target: "_blank", title: "Build define.xml from the current tree and open it" }, ["define.xml", el("span", { class: "ext" }, "↗")]));

  // The stylesheet picker only appears when defineyaml/stylesheets/ holds more than
  // one *.xsl (a house variant dropped in beside the bundled one). Fetched after the
  // links are already up, so a slow/failed call just leaves the plain define.html
  // link pointing at the default stylesheet.
  apiGet("/api/render/stylesheets")
    .then((sheets) => {
      if (!Array.isArray(sheets) || sheets.length < 2) return;
      const sel = el("select", {
        class: "sidebar-action-select wide",
        title: "Which XSLT stylesheet renders define.html",
        "aria-label": "define.html stylesheet",
        onchange: () => {
          htmlHref = `/api/render/html?stylesheet=${encodeURIComponent(sel.value)}`;
          htmlLink.href = htmlHref;
        },
      }, sheets.map((s) => el("option", { value: s.name }, `Stylesheet: ${s.label}${s.default ? " (default)" : ""}`)));
      const initial = (sheets.find((s) => s.default) || sheets[0]).name;
      sel.value = initial;
      htmlHref = `/api/render/html?stylesheet=${encodeURIComponent(initial)}`;
      htmlLink.href = htmlHref;
      box.appendChild(sel);
    })
    .catch(() => {});
  // A separate window, not a tab in this one: CT / standards lookup is independent of
  // any one define/ tree (NCI EVS downloads and the local standards folder are global,
  // per-machine), and a statistician plausibly wants it open alongside more than one
  // `define edit` window.
  box.appendChild(
    el(
      "a",
      { class: "sidebar-action-link wide", href: "/cdisc-viewer", target: "cdisc-standards-viewer", title: "Browse Controlled Terminology (NCI EVS) and a local folder of CDISC standards CSVs" },
      ["Standards & CT browser", el("span", { class: "ext" }, "↗")]
    )
  );
}

// "Check define.xml": GET /api/check - lint findings, the build, then XSD validation of
// the built document. Saved files only, so unsaved edits are saved (or flagged) first.
async function openCheckPanel() {
  if (state.dirty && currentSave) await currentSave();
  const body = el("div", {}, [loadingBlock("Building and validating…")]);
  const close = openModal("Check define.xml", () => body);
  let r;
  try {
    r = await apiGet("/api/check");
  } catch (err) {
    clear(body);
    body.appendChild(el("div", { class: "error-list" }, describeError(err)));
    return;
  }
  clear(body);
  const go = (kind, key) => async () => {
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
  body.appendChild(el("div", { class: `check-verdict ${verdict[0]}` }, verdict[1]));
  if (verdict[0] === "ok" && errors.length) body.appendChild(el("div", { class: "field-hint" }, "Lint still reports errors below - rules the schema can't express."));

  const section = (title, rows) => {
    if (!rows.length) return;
    body.appendChild(el("h4", { class: "sub-heading" }, `${title} (${rows.length})`));
    body.appendChild(el("div", { class: "check-list" }, rows));
  };
  if (r.build_error) section("Build", [el("div", { class: "check-row error" }, r.build_error)]);
  section("Schema (XSD)", xsdErrors.map((e) => el("div", { class: "check-row error" }, [
    el("div", {}, e.message.replace(/\{https?:[^}]*\}/g, "")),
    el("div", { class: "field-hint" }, `${e.context ? e.context + " · " : ""}define.xml line ${e.line}`),
  ])));
  const order = { error: 0, warning: 1, info: 2 };
  const findings = [...r.findings].sort((a, b) => order[a.severity] - order[b.severity]);
  section("Lint", findings.map((f) => el("div", { class: `check-row ${f.severity}` }, [
    el("div", {}, [el("b", {}, `${f.severity} · ${f.rule}`), "  ", f.message]),
    f.kind ? el("a", { href: "#", class: "field-hint", onclick: (e) => { e.preventDefault(); go(f.kind, f.key)(); } }, `open ${f.kind}/${f.key}`) : null,
  ])));
  body.appendChild(el("div", { style: "margin-top:10px;display:flex;gap:8px;" }, [
    el("button", { class: "secondary", type: "button", onclick: () => { close(); openCheckPanel(); } }, "Re-check"),
    el("button", { class: "secondary", type: "button", onclick: () => window.open("/api/render/xml", "_blank") }, "View define.xml"),
  ]));
}

async function boot() {
  // First run (bare `define`, no remembered tree): the server is up but has no tree -
  // show the folder picker instead of the editor, then this page reloads once a tree
  // is chosen.
  let setup = { needs_setup: false };
  try {
    setup = await API.setupStatus();
  } catch {
    /* old server without the route - assume a tree is open */
  }
  if (setup.needs_setup) {
    await renderSetup();
    return;
  }

  await applyTreeIdentity();
  try {
    Object.assign(ENUMS, await apiGet("/api/schema/enums"));
  } catch {
    /* older server - enum selects fall back to showing the current value only */
  }
  renderSidebarActions();
  const [kinds] = await Promise.all([API.kinds(), refreshStandardsCache(), refreshDocumentsCache(), refreshRefsCache()]);
  state.kinds = kinds;
  await Promise.all(state.kinds.map((meta) => loadKindItems(meta.kind)));
  renderSidebar();

  // Restore autosave preference and the last-opened object, per source tree
  // (server.py's /api/state, persisted to ~/.config/defineyaml/editor-state.json -
  // see webui/state.py). Best-effort: a missing/unreadable object just leaves the
  // editor on the empty state, same as a fresh install.
  try {
    const saved = await API.getEditorState();
    state.autosave = !!saved.autosave;
    Object.assign(listViewState, saved.list_views || {});
    Object.assign(listColumnState, saved.list_columns || {});
    // The URL wins (a reload, a bookmark, Back into this page); otherwise reopen the
    // last-viewed object - unless the URL explicitly says the overview (#/).
    const target = parseHash() || (location.hash === "#/" ? null : saved.kind && saved.key ? { kind: saved.kind, key: saved.key } : null);
    if (target && (state.itemsByKind[target.kind] || []).some((i) => i.key === target.key)) {
      await selectItem(target.kind, target.key, { replace: true });
    }
  } catch {
    // no saved state yet - nothing to restore
  }
  if (!state.selection) {
    setHash(null, null, { replace: true });
    renderOverview();
  }
}

boot().catch((err) => {
  showStatus(false, describeError(err));
  renderEmptyState("Couldn't load this tree - check the server, then reload.");
});
