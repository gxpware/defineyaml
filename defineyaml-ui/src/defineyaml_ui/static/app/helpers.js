// "Helpers": the badger/raccoon strip at the bottom of the sidebar and the one line in the
// Check dialog. Texts and conditions are in ../../helpers.py; this only says what is on
// screen and shows the answer. Best-effort throughout: a failed request shows nothing.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

const HELPER_FACES = { badger: ["🦡", "Badger"], raccoon: ["🦝", "Raccoon"] };
// null until boot() has read the saved preference: nothing is fetched or shown before.
let helpersOn = null;
let helperTips = [];
let helperIndex = 0;
let helperSent = ""; // the last context asked about
let helperPending = null;
let helperDirty = false;

function helperContext() {
  if (!state.kinds.length) return null;
  const check = checkResult
    ? { ...checkTotals(), stale: checkResult.stale, build_error: !!checkResult.data.build_error, xsd_available: checkResult.data.xsd_available }
    : null;
  if (!state.selection) {
    const counts = {};
    let unused = 0;
    for (const meta of state.kinds) {
      const items = state.itemsByKind[meta.kind] || [];
      counts[meta.kind] = items.length;
      unused += items.filter((i) => i.orphan).length;
    }
    return { kind: "overview", counts, unused_total: unused, check };
  }
  const { kind, key } = state.selection;
  const findings = state.isNew ? [] : findingsFor(kind, key).filter((f) => f.rule !== "orphan");
  return {
    kind,
    data: state.working,
    new: !!state.isNew,
    dirty: state.dirty && !state.autosave,
    unused: !state.isNew && !!(state.usages && state.usages.orphan),
    findings: { errors: findings.filter((f) => f.severity === "error").length, warnings: findings.filter((f) => f.severity === "warning").length },
    check,
  };
}

async function fetchTips(body) {
  try {
    const r = await fetch("/api/helpers", { method: "POST", headers: { "Content-Type": "application/json" }, body });
    return r.ok ? (await r.json()).tips : [];
  } catch {
    return [];
  }
}

// Called after navigation, save and check, and when the unsaved state flips - never per
// keystroke. Calls in one turn coalesce, and an unchanged context isn't sent again.
function scheduleHelpers() {
  helperDirty = state.dirty;
  clearTimeout(helperPending);
  helperPending = setTimeout(async () => {
    if (!helpersOn) return;
    const context = helperContext();
    if (!context) return;
    const body = JSON.stringify(context);
    if (body === helperSent) return;
    helperSent = body;
    const tips = await fetchTips(body);
    if (body !== helperSent) return; // overtaken by a newer request
    helperTips = tips;
    // Situational tips come first and stay first; the general ones start anywhere, so
    // the same page doesn't open with the same joke every time.
    helperIndex = tips.length && !tips[0].id.includes("-now-") ? Math.floor(Math.random() * tips.length) : 0;
    renderHelperTip();
  }, 0);
}

function helperSpeech(tip) {
  const [face, name] = HELPER_FACES[tip.who] || ["", tip.who];
  return [
    el("span", { class: "helper-face", "aria-hidden": "true" }, face),
    el("span", { class: "helper-text" }, [el("span", { class: "sr-only" }, `${name}: `), tip.text]),
  ];
}

function renderHelperTip() {
  const host = document.getElementById("helpers");
  if (!host) return; // setup screen
  const tip = helpersOn ? helperTips[helperIndex] : null;
  host.hidden = !tip;
  if (!tip) return;
  // Built once, so the buttons keep keyboard focus while the text changes.
  if (!host.firstChild) {
    host.appendChild(el("div", { class: "helper-tip" }));
    host.appendChild(el("div", { class: "helper-buttons" }, [
      el("button", {
        class: "link-btn helper-next",
        type: "button",
        onclick: () => {
          helperIndex = (helperIndex + 1) % helperTips.length;
          renderHelperTip();
        },
      }, "Next tip"),
      el("button", { class: "link-btn helper-hide", type: "button", title: "Hide helpers - the overview page brings them back", onclick: () => setHelpers(false) }, "Hide"),
    ]));
  }
  const line = host.firstChild;
  clear(line);
  for (const node of helperSpeech(tip)) line.appendChild(node);
}

// Also from the Preferences dialog, so the open object's own switch follows.
function setAutosave(on) {
  state.autosave = on;
  API.putEditorState({ autosave: on }).catch(() => {});
  const toggle = document.getElementById("autosave-toggle");
  if (toggle) toggle.checked = on;
  if (on && state.dirty && currentSave) currentSave({ keepName: true });
}

function setHelpers(on) {
  helpersOn = on;
  helperSent = "";
  API.putEditorState({ helpers: on }).catch(() => {});
  renderHelperTip();
  renderHelpersRestore();
  if (on) scheduleHelpers();
}

// The overview's way back after "Hide".
function renderHelpersRestore() {
  const host = document.getElementById("helpers-restore");
  if (!host) return;
  clear(host);
  if (helpersOn !== false) return;
  host.appendChild(el("button", { class: "secondary", type: "button", onclick: () => setHelpers(true) }, "Show helpers"));
}

// One line on top of the Check dialog's results; filled in when it arrives.
function helperCheckLine() {
  const line = el("div", { class: "helper-line", role: "note", "aria-label": "Helpers", hidden: "" });
  if (!helpersOn) return line;
  const context = helperContext();
  fetchTips(JSON.stringify({ kind: "check", check: context && context.check })).then((tips) => {
    if (!tips.length) return;
    for (const node of helperSpeech(tips[0])) line.appendChild(node);
    line.hidden = false;
  });
  return line;
}
