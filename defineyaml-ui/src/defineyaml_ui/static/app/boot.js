// Tree identity, sidebar actions, boot().
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

// Set by applyTreeIdentity(): "Study - Protocol" and the tree's path, for the tab
// title, the sidebar header and the overview page.
let treeTitle = "";
let treeSource = "";
// The define.html link's target. Names the chosen stylesheet, so the choice works even
// where it can't be saved.
let htmlHref = "/api/render/html";
function currentHtmlHref() {
  return htmlHref;
}

function fillStylesheets(select, sheets, prefix = "") {
  for (const s of sheets) select.appendChild(el("option", { value: s.name }, `${prefix}${s.label}${s.default ? " (default)" : ""}`));
}

// From the sidebar's picker or the Preferences dialog.
function setStylesheet(name) {
  htmlHref = `/api/render/html?stylesheet=${encodeURIComponent(name)}`;
  const link = document.getElementById("html-link");
  if (link) link.href = htmlHref;
  const select = document.getElementById("stylesheet-select");
  if (select) select.value = name;
  return savePreference({ stylesheet: name });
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
    id: "check-button",
    class: "sidebar-action-link primary-action wide",
    type: "button",
    title: "Lint the tree, build define.xml and validate it against the Define-XML 2.1 schema",
    onclick: () => openCheckPanel(),
  }, "✓ Check define.xml"));
  updateCheckButton();
  const htmlLink = el("a", { id: "html-link", class: "sidebar-action-link", href: htmlHref, target: "_blank", title: "Build define.xml and render define.html from it" }, ["define.html", el("span", { class: "ext" }, "↗")]);
  box.appendChild(htmlLink);
  box.appendChild(el("a", { class: "sidebar-action-link", href: "/api/render/xml", target: "_blank", title: "Build define.xml from the current tree and open it" }, ["define.xml", el("span", { class: "ext" }, "↗")]));

  // Fetched after the links are up: a failed call leaves the plain link, which renders
  // with the saved preference.
  const sel = el("select", {
    id: "stylesheet-select",
    class: "sidebar-action-select wide",
    title: "Which XSLT stylesheet renders define.html",
    "aria-label": "define.html stylesheet",
    onchange: () => setStylesheet(sel.value),
  });
  Promise.all([API.stylesheets(), API.getPreferences()])
    .then(([sheets, preferences]) => {
      if (sheets.length < 2) return;
      fillStylesheets(sel, sheets, "Stylesheet: ");
      sel.value = preferences.stylesheet;
      browserLink.before(sel);
    })
    .catch(() => {});
  // A separate window, not a tab in this one: CT / standards lookup is independent of
  // any one define/ tree (NCI EVS downloads and the local standards folder are global,
  // per-machine), and a statistician plausibly wants it open alongside more than one
  // `define edit` window.
  const browserLink = el(
    "a",
    { class: "sidebar-action-link wide", href: "/cdisc-viewer", target: "cdisc-standards-viewer", title: "Browse Controlled Terminology (NCI EVS) and a local folder of CDISC standards CSVs" },
    ["Standards & CT browser", el("span", { class: "ext" }, "↗")]
  );
  box.appendChild(browserLink);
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

  initSidebarToggle();
  await applyTreeIdentity();
  try {
    Object.assign(ENUMS, await apiGet("/api/schema/enums"));
  } catch {
    /* older server - enum selects fall back to showing the current value only */
  }
  renderSidebarActions();
  document.getElementById("sidebar-foot").appendChild(footLinks());
  const [kinds] = await Promise.all([API.kinds(), refreshStandardsCache(), refreshDocumentsCache(), refreshRefsCache()]);
  state.kinds = kinds;
  await Promise.all(state.kinds.map((meta) => loadKindItems(meta.kind)));
  renderSidebar();

  // Restore autosave preference and the last-opened object, per source tree
  // (server.py's /api/state, persisted to ~/.config/defineyaml/editor-state.json -
  // see defineyaml_editor/state.py). Best-effort: a missing/unreadable object just leaves the
  // editor on the empty state, same as a fresh install.
  try {
    const saved = await API.getEditorState();
    state.autosave = !!saved.autosave;
    helpersOn = saved.helpers !== false;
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
  if (helpersOn === null) helpersOn = true;
  scheduleHelpers();
  vcsStart(); // not awaited: it runs git, and opening must not wait
  if (state.selection) return;
  // A link or reload naming an object the tree doesn't have keeps its URL (a reload
  // says so again) and says what's missing.
  const missing = parseHash();
  if (missing) renderOverview(missingNotice(missing.kind, missing.key));
  else {
    setHash(null, null, { replace: true });
    renderOverview();
  }
}

boot().catch((err) => {
  showStatus(false, describeError(err));
  renderEmptyState("Couldn't load this tree - check the server, then reload.");
});
