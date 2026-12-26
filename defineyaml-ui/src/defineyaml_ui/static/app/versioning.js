// Version control: the status line in the sidebar, settings, synchronising, history,
// restore and conflicts, over /api/vcs/ (vcs_web.py).
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.
//
// Commit messages and author names are other people's text: they only ever reach the
// page as text nodes (el()'s children), never as HTML.

const vcs = {
  info: null, // GET /api/vcs/status
  syncing: false,
  again: false, // another automatic sync was asked for while one ran
  last: null, // the last SyncResult
  conflicts: null, // of the last sync that stopped on them
  choices: {}, // path -> "mine" | "theirs", kept if they come back
  held: null, // {kind, key}: open with unsaved edits, and its file changed on disk
  note: null, // {ok, text}: what the write just made came to
  error: "", // the commit error already reported, so it's said once
};
let vcsNoteTimer = null;
let vcsRefreshTimer = null;
let vcsIdleTimer = null;
const VCS_IDLE_MS = 65000; // just after an autosave's waiting commit is made (versioning.py)

const vcsAvailable = () => !!(vcs.info && vcs.info.available);
const vcsSettings = () => (vcs.info && vcs.info.settings) || {};
const vcsAutoSyncs = () => vcsAvailable() && !!(vcsSettings().auto_pull || vcsSettings().auto_push);

async function vcsRefresh() {
  try {
    vcs.info = await apiGet("/api/vcs/status");
  } catch {
    return; // e.g. the server is gone: keep what was shown
  }
  const error = vcs.info.commit_error;
  // A commit made later, by the autosave timer, has no response to report it.
  if (error && error !== vcs.error) {
    vcs.error = error;
    showStatus(false, `Not committed: ${error}`);
  } else if (!error) vcs.error = "";
  vcsRender();
}

async function vcsStart() {
  window.addEventListener("focus", () => vcsAvailable() && vcsRefresh());
  await vcsRefresh();
  if (vcsAutoSyncs()) vcsSync(true); // once, when the tree is opened
}

// ---------------------------------------------------------------------------
// After a write
// ---------------------------------------------------------------------------

// Called by apiSend for every request that may have written the tree; `header` is the
// server's X-Vcs, absent when nothing was committed and nothing failed.
function vcsAfterWrite(url, header) {
  const autosave = url.includes("autosave=1");
  let said = null;
  try {
    said = header ? JSON.parse(header) : null;
  } catch {
    /* not ours */
  }
  vcsSetNote(said);
  clearTimeout(vcsRefreshTimer);
  vcsRefreshTimer = setTimeout(async () => {
    if (!vcs.info) return; // not started: the setup screen
    await vcsRefresh();
    // Not after an autosave: a sync would commit what is still being typed.
    if (!autosave && vcsAutoSyncs()) vcsSync(true);
  }, 200);
  if (autosave && vcsAvailable() && vcsSettings().auto_commit) {
    clearTimeout(vcsIdleTimer);
    vcsIdleTimer = setTimeout(async () => {
      await vcsRefresh();
      if (vcsAutoSyncs()) vcsSync(true);
    }, VCS_IDLE_MS);
  }
}

function vcsSetNote(said) {
  if (!said) return;
  if (said.error) {
    if (said.error === vcs.error) return; // once
    vcs.error = said.error;
    vcs.note = { ok: false, text: `Not committed: ${said.error}` };
  } else if (said.committed) {
    vcs.error = "";
    vcs.note = { ok: true, text: `Committed ${said.committed.short}: ${said.committed.message}` };
  }
  // showStatus() takes it along with "Saved."; this is for actions that say nothing.
  clearTimeout(vcsNoteTimer);
  vcsNoteTimer = setTimeout(() => {
    const note = vcsTakeNote();
    if (note) showStatus(note.ok, note.text);
  }, 1500);
}

function vcsTakeNote() {
  const note = vcs.note;
  vcs.note = null;
  if (note) clearTimeout(vcsNoteTimer);
  return note;
}

// ---------------------------------------------------------------------------
// Status line and menu
// ---------------------------------------------------------------------------

function vcsUncommitted() {
  return (vcs.info && vcs.info.status && vcs.info.status.pending.length) || 0;
}

// The one word the status line adds when something wants attention.
function vcsTrouble() {
  if (vcs.conflicts) return "conflicts";
  const state = vcs.last && vcs.last.state;
  const words = { diverged: "diverged", offline: "offline", error: "sync failed", "no-remote": "no remote" };
  if (vcs.error) return "not committed";
  return words[state] || (vcs.info.status.busy ? "busy" : "");
}

function vcsBuildStatus(box) {
  const summary = el("summary", { class: "vcs-summary", "aria-label": "Version control" });
  const list = el("div", { class: "menu-list vcs-menu-list" });
  const menu = el("details", { class: "menu vcs-menu" }, [summary, list]);
  const outside = (e) => { if (!menu.contains(e.target)) menu.removeAttribute("open"); };
  menu.addEventListener("toggle", () => {
    if (menu.open) document.addEventListener("mousedown", outside);
    else document.removeEventListener("mousedown", outside);
  });
  menu.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !menu.open) return;
    e.stopPropagation();
    menu.removeAttribute("open");
    summary.focus();
  });
  box.appendChild(menu);
}

function vcsRender() {
  const history = document.getElementById("history-button");
  if (history) history.hidden = !vcsAvailable();
  const box = document.getElementById("vcs-status");
  if (!box) return;
  box.hidden = !vcsAvailable();
  if (box.hidden) return;
  if (!box.firstChild) vcsBuildStatus(box);
  const status = vcs.info.status;
  const summary = box.querySelector("summary");
  const list = box.querySelector(".vcs-menu-list");
  const pending = vcsUncommitted();
  clear(summary);
  const part = (text, cls, title) => summary.appendChild(el("span", { class: cls, title }, text));
  part(`⎇ ${status.branch || status.system}`, "vcs-branch", `${status.system}, branch ${status.branch || "-"}`);
  if (status.ahead) part(`↑${status.ahead}`, "vcs-count", `${plural(status.ahead, "commit")} to push`);
  if (status.behind) part(`↓${status.behind}`, "vcs-count", `${plural(status.behind, "commit")} to pull`);
  if (pending) part(`${pending} uncommitted`, "vcs-pending");
  if (vcs.syncing) summary.appendChild(el("span", { class: "vcs-busy" }, [el("span", { class: "spinner" }), "syncing…"]));
  else if (vcsTrouble()) part(vcsTrouble(), "vcs-trouble");

  const item = (text, onclick, props) => el("button", { type: "button", onclick: () => { box.querySelector("details").removeAttribute("open"); onclick(); }, ...props }, text);
  clear(list);
  const messages = [status.busy && `Note: ${status.busy}.`, vcs.error && `Not committed: ${vcs.error}`, vcs.last && vcs.last.message];
  for (const text of messages) if (text) list.appendChild(el("div", { class: "vcs-message" }, text));
  if (vcs.conflicts) list.appendChild(item("Resolve conflicts…", openVcsConflicts));
  list.appendChild(item("Sync now", () => vcsSync(false), { disabled: vcs.syncing ? "" : null }));
  list.appendChild(item(pending ? `Commit now (${pending})` : "Commit now", vcsCommitNow, { disabled: pending ? null : "" }));
  list.appendChild(item("History of the tree…", () => openVcsHistory(null)));
  list.appendChild(item("Version control settings…", openVcsSettings));
}

async function vcsCommitNow() {
  try {
    const r = await apiSend("POST", "/api/vcs/commit", {});
    if (r.error) showStatus(false, `Not committed: ${r.error}`);
    else {
      vcs.error = "";
      showStatus(true, r.commit ? `Committed ${r.commit.short}: ${r.commit.message}` : "Nothing to commit. Already filed.");
    }
  } catch (err) {
    showStatus(false, `Not committed: ${describeError(err)}`);
  }
  await vcsRefresh();
  if (vcsAutoSyncs()) vcsSync(true);
}

// ---------------------------------------------------------------------------
// Synchronising
// ---------------------------------------------------------------------------

// `automatic` does what the settings switch on, and never opens a dialog.
async function vcsSync(automatic) {
  if (vcs.syncing) {
    if (automatic) vcs.again = true;
    return;
  }
  vcs.syncing = true;
  vcsRender();
  try {
    const r = await apiSend("POST", "/api/vcs/sync", { automatic });
    if (r.busy) {
      if (!automatic) showStatus(true, "A sync is already running, in another tab perhaps.");
    } else await vcsSynced(r, automatic);
  } catch (err) {
    vcs.last = { state: "error", message: describeError(err) };
    if (!automatic) await uiAlert(describeError(err), "Sync");
  } finally {
    vcs.syncing = false;
  }
  await vcsRefresh();
  if (vcs.again) {
    vcs.again = false;
    vcsSync(true);
  }
}

// What came of a sync or a resolve.
async function vcsSynced(response, automatic) {
  const result = response.result;
  if (!result) return;
  vcs.last = result;
  vcs.conflicts = result.state === "conflicts" ? result.conflicts : null;
  if (result.changed.length) await vcsPulled(result.changed);
  if (result.state === "ok") vcs.choices = {};
  if (automatic) return;
  if (result.state === "conflicts") openVcsConflicts();
  else if (result.state === "ok") showStatus(true, `Synchronised: ${result.message}.`);
  else if (result.state === "up-to-date") showStatus(true, "Nothing to synchronise. Suspiciously peaceful.");
  else uiAlert(result.message, "Sync");
}

// A pull changed files: redraw what shows them, and never an object with unsaved edits.
async function vcsPulled(changed) {
  markCheckStale();
  await Promise.all([...state.kinds.map((meta) => loadKindItems(meta.kind)), refreshRefsCache(), refreshDocumentsCache(), refreshStandardsCache()]);
  renderSidebar();
  const open = state.selection;
  if (!open) return renderOverview();
  if (!changed.some((c) => c.kind === open.kind && c.key === open.key)) return;
  if (state.dirty || state.isNew) return vcsHold(open.kind, open.key);
  await selectItem(open.kind, open.key, { replace: true });
}

// The open object's file changed under unsaved edits: nothing is saved (the autosave
// included) until the user chooses.
function vcsHold(kind, key) {
  vcs.held = { kind, key };
  clearTimeout(autosaveTimer);
  vcsRenderHeld();
}

function vcsHeld() {
  const open = state.selection;
  return !!(vcs.held && open && vcs.held.kind === open.kind && vcs.held.key === open.key);
}

function vcsRelease() {
  vcs.held = null;
}

function vcsRenderHeld() {
  const host = document.getElementById("disk-bar-host");
  if (!host) return;
  clear(host);
  if (!vcsHeld()) return;
  const { kind, key } = vcs.held;
  host.appendChild(el("div", { class: "disk-bar", role: "alert" }, [
    el("span", { class: "disk-bar-text" }, "This file changed on disk while you had unsaved edits. Nothing has been saved over it. Keep mine: your next Save replaces the new version."),
    el("button", {
      class: "secondary",
      type: "button",
      title: "Drop my unsaved edits and show the file as it is now",
      onclick: () => {
        resetEditingState();
        selectItem(kind, key, { replace: true });
      },
    }, "Reload"),
    el("button", {
      class: "secondary",
      type: "button",
      onclick: async () => {
        try {
          state.seen = (await API.get(kind, key)).seen;
        } catch (err) {
          if (err.status !== 404) return showStatus(false, describeError(err));
          state.seen = ""; // deleted meanwhile: Save makes it again
        }
        vcsRelease();
        vcsRenderHeld();
      },
    }, "Keep mine"),
  ]));
}

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

async function openVcsSettings() {
  await vcsRefresh();
  if (!vcs.info) return showStatus(false, "Couldn't ask the server about version control.");
  openModal("Version control", () => {
    const info = vcs.info;
    if (!info.available) {
      return el("div", {}, [
        el("p", { class: "vcs-reason" }, `Not available: ${info.reason || "unknown reason"}.`),
        el("p", { class: "field-hint" }, "With the tree in a git or Subversion working copy (and that tool installed), saves can be committed and synchronised. Without one, nothing changes."),
      ]);
    }
    const status = info.status;
    const svn = status.system === "svn";
    const error = el("div", { class: "dialog-error", role: "alert", hidden: true });
    const save = async (updates) => {
      error.hidden = true;
      const synced = vcsAutoSyncs();
      try {
        vcs.info = await apiSend("PUT", "/api/vcs/settings", updates);
      } catch (err) {
        error.textContent = describeError(err);
        error.hidden = false;
        return;
      }
      vcsRender();
      if (!synced && vcsAutoSyncs()) vcsSync(true);
    };
    const toggle = (name, label, text) => {
      const id = `vcs-${name}`;
      const box = el("input", { type: "checkbox", id, "aria-describedby": `${id}-hint`, onchange: (e) => save({ [name]: e.target.checked }) });
      box.checked = !!info.settings[name];
      return el("div", { class: "vcs-setting" }, [
        el("label", { class: "toggle", for: id }, [box, label]),
        el("div", { class: "field-hint", id: `${id}-hint` }, text),
      ]);
    };
    const choice = (name, legend, options) => el("fieldset", { class: "vcs-setting" }, [
      el("legend", {}, legend),
      ...options.map(([value, label, text]) => {
        const radio = el("input", { type: "radio", name: `vcs-${name}`, value, onchange: () => save({ [name]: value }) });
        radio.checked = info.settings[name] === value;
        return el("label", { class: "vcs-choice" }, [radio, el("span", {}, [el("b", {}, label), ` - ${text}`])]);
      }),
    ]);
    const facts = [["System", status.system], ["Branch", status.branch || "-"], ["Remote", status.remote || "none"], ["Commits are made as", status.user]];
    return el("div", {}, [
      el("dl", { class: "vcs-facts" }, facts.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])),
      toggle("auto_commit", "Commit automatically", svn ? "svn has no local commits: every save goes to the server." : "Every save becomes a commit with a message saying what changed."),
      toggle("auto_pull", svn ? "Update automatically" : "Pull automatically", svn ? "Fetch other people's changes when the tree is opened and after each save." : "Fetch other people's commits when the tree is opened and after each save."),
      svn ? null : toggle("auto_push", "Push automatically", "Send your commits to the remote after each save."),
      svn ? null : choice("merge", "When both sides have commits", [
        ["ff", "Fast-forward only", "stop and tell me, changing nothing."],
        ["merge", "Merge", "combine them in a merge commit."],
      ]),
      choice("conflicts", "When the same lines changed", [
        ["ask", "Ask me", "show both sides and let me pick per file."],
        ["mine", "Keep mine", "my change wins."],
        ["theirs", "Take theirs", "their change wins."],
      ]),
      el("div", { class: "field-hint" }, "Settings are yours alone, and only for this tree."),
      error,
    ]);
  });
}

// ---------------------------------------------------------------------------
// Changes, as where / before / after
// ---------------------------------------------------------------------------

function vcsDate(iso) {
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? iso : at.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

function vcsChangeTable(changes) {
  if (!changes.length) return el("div", { class: "field-hint" }, "No change to the data.");
  const cell = (change, value, side) => {
    const absent = (side === "old" && change.what === "added") || (side === "new" && change.what === "removed");
    return el("td", { class: absent ? "vcs-absent" : `vcs-${side}` }, absent ? "-" : value);
  };
  return el("table", { class: "vcs-changes" }, [
    el("thead", {}, el("tr", {}, ["Where", "Before", "After"].map((t) => el("th", { scope: "col" }, t)))),
    el("tbody", {}, changes.map((c) => el("tr", {}, [
      el("th", { scope: "row" }, [c.where || "whole file", c.what === "changed" ? null : el("span", { class: "vcs-what" }, c.what)]),
      cell(c, c.old, "old"),
      cell(c, c.new, "new"),
    ]))),
  ]);
}

// ---------------------------------------------------------------------------
// History and restore
// ---------------------------------------------------------------------------

function vcsHistoryButton(kind, key) {
  return el("button", {
    id: "history-button",
    class: "secondary",
    type: "button",
    title: "Who changed this object, when, and what",
    hidden: vcsAvailable() ? null : "",
    onclick: () => openVcsHistory({ kind, key }),
  }, "History");
}

const VCS_PAGE = 30;

// `object` is {kind, key}, or null for the whole tree.
function openVcsHistory(object) {
  const title = object ? `History of ${selectionLabel(object.kind, object.key)}` : "History of the tree";
  openModal(title, (close) => {
    const list = el("div", { class: "vcs-list" });
    const detail = el("div", { class: "vcs-detail", "aria-live": "polite" });
    const more = el("button", { class: "secondary", type: "button", hidden: "" }, "Load more");
    const box = el("div", { class: "vcs-history" }, [el("div", { class: "vcs-side" }, [list, more]), detail]);
    const target = object ? { kind: object.kind, key: object.key } : {};
    let skip = 0;

    const row = (lines, show) => {
      const button = el("button", { class: "vcs-row", type: "button" }, lines);
      button.onclick = () => {
        list.querySelectorAll(".vcs-row").forEach((r) => r.removeAttribute("aria-current"));
        button.setAttribute("aria-current", "true");
        clear(detail);
        show();
      };
      list.appendChild(button);
      return button;
    };

    // The changes table and the whole file of one version (or, with no commit, of what
    // isn't committed yet).
    const showFile = async (where) => {
      const body = el("div", {}, loadingBlock("Reading…"));
      detail.appendChild(body);
      try {
        const { changes } = await apiGet(`/api/vcs/changes${query(where)}`);
        clear(body);
        body.appendChild(vcsChangeTable(changes));
        const yaml = el("details", { class: "vcs-yaml" }, [el("summary", {}, "Full YAML of this version")]);
        yaml.addEventListener("toggle", async () => {
          if (!yaml.open || yaml.querySelector("pre")) return;
          const pre = el("pre", {}, "Reading…");
          yaml.appendChild(pre);
          try {
            pre.textContent = (await apiGet(`/api/vcs/text${query(where)}`)).text;
          } catch (err) {
            pre.textContent = describeError(err);
          }
        });
        body.appendChild(yaml);
      } catch (err) {
        clear(body);
        body.appendChild(el("div", { class: "error-list" }, describeError(err)));
      }
    };

    const showCommit = (commit) => () => {
      detail.appendChild(el("div", { class: "vcs-subject" }, commit.message));
      detail.appendChild(el("div", { class: "vcs-meta" }, `${commit.author} · ${vcsDate(commit.date)} · ${commit.short}`));
      if (!object) {
        detail.appendChild(commit.body ? el("pre", { class: "vcs-body" }, commit.body) : el("div", { class: "field-hint" }, "No message body."));
        showFiles(commit);
        return;
      }
      detail.appendChild(el("div", { class: "vcs-detail-actions" }, el("button", { class: "secondary", type: "button", onclick: () => restore(commit) }, "Restore this version")));
      if (commit.body) detail.appendChild(el("details", { class: "vcs-yaml" }, [el("summary", {}, "Commit message"), el("pre", {}, commit.body)]));
      showFile({ path: commit.path, rev: commit.rev });
    };

    // The files of one commit: open an object's history, or bring back a deleted one.
    const showFiles = async (commit) => {
      const body = el("div", {}, loadingBlock("Reading…"));
      detail.appendChild(body);
      try {
        const { files } = await apiGet(`/api/vcs/files${query({ rev: commit.rev })}`);
        clear(body);
        body.appendChild(el("ul", { class: "vcs-files" }, files.map((f) => {
          const name = f.kind ? `${f.kind}/${f.key}` : f.path;
          let action = null;
          if (f.kind && f.exists) action = el("button", { class: "secondary", type: "button", "aria-label": `History of ${name}`, onclick: () => openVcsHistory({ kind: f.kind, key: f.key }) }, "History");
          else if (f.kind && f.what === "deleted") action = el("button", { class: "secondary", type: "button", "aria-label": `Restore ${name}`, onclick: () => undelete(commit, f, name) }, "Restore");
          return el("li", {}, [el("span", { class: "vcs-what" }, f.what), el("span", { class: "vcs-file" }, f.old_path ? `${f.old_path} → ${f.path}` : name), action]);
        })));
      } catch (err) {
        clear(body);
        body.appendChild(el("div", { class: "error-list" }, describeError(err)));
      }
    };

    const undelete = async (commit, file, name) => {
      if (state.dirty) {
        await uiAlert("The open object has unsaved edits. Save or discard them before restoring.", "Restore");
        return;
      }
      const ok = await uiConfirm(
        `Restore ${name}, deleted by ${commit.author} on ${vcsDate(commit.date)} (${commit.short})?`,
        { title: "Restore", okLabel: "Restore" },
      );
      if (!ok) return;
      await restored({ deleted: true, path: file.path, rev: commit.rev }, file);
    };

    const restored = async (body, what) => {
      try {
        const r = await apiSend("POST", "/api/vcs/restore", body);
        close();
        markCheckStale();
        await reloadAfterTreeOperation(what.kind, what.key);
        if (r.error) showStatus(false, `Restored, but not committed: ${r.error}`);
        else showStatus(true, r.committed ? `Restored. Committed ${r.committed.short}: ${r.committed.message}` : "Restored - not committed yet.");
        await vcsRefresh();
        if (vcsAutoSyncs()) vcsSync(true);
      } catch (err) {
        await uiAlert(describeError(err), "Not restored");
      }
    };

    const restore = async (commit) => {
      if (state.dirty) {
        await uiAlert("This object has unsaved edits. Save or discard them before restoring.", "Restore");
        return;
      }
      const ok = await uiConfirm(
        `Replace ${object.kind}/${object.key} with the version of ${vcsDate(commit.date)} by ${commit.author} (${commit.short})?`,
        { title: "Restore", okLabel: "Restore" },
      );
      if (ok) await restored({ ...target, path: commit.path, rev: commit.rev }, object);
    };

    const load = async () => {
      more.disabled = true;
      const loading = loadingBlock("Reading the history…");
      list.appendChild(loading);
      try {
        if (object && !skip) {
          const { changes } = await apiGet(`/api/vcs/changes${query(target)}`);
          if (changes.length) row([el("span", { class: "vcs-subject" }, "Not committed yet")], () => showFile(target));
        }
        const { commits } = await apiGet(`/api/vcs/history${query({ ...target, limit: VCS_PAGE, skip: skip || null })}`);
        for (const commit of commits) {
          row([
            el("span", { class: "vcs-subject" }, commit.message),
            el("span", { class: "vcs-meta" }, `${commit.author} · ${vcsDate(commit.date)}`),
          ], showCommit(commit));
        }
        skip += commits.length;
        more.hidden = commits.length < VCS_PAGE;
        if (!list.querySelector(".vcs-row")) list.appendChild(el("div", { class: "field-hint" }, "No commits yet. A spotless record, technically."));
      } catch (err) {
        list.appendChild(el("div", { class: "error-list" }, describeError(err)));
      } finally {
        loading.remove();
        more.disabled = false;
      }
    };
    more.onclick = load;
    load().then(() => {
      const first = list.querySelector(".vcs-row");
      if (first && box.isConnected) {
        first.click();
        first.focus();
      }
    });
    return box;
  }, null, { wide: true });
}

// ---------------------------------------------------------------------------
// Conflicts
// ---------------------------------------------------------------------------

// Nothing is applied until every file has a side and Apply is pressed; Cancel (or
// Escape) changes nothing.
function openVcsConflicts() {
  const conflicts = vcs.conflicts;
  if (!conflicts || !conflicts.length) return;
  openModal("Changed on both sides", (close) => {
    const apply = el("button", { class: "primary", type: "button" }, "Apply");
    const left = el("span", { class: "field-hint", "aria-live": "polite" });
    const update = () => {
      const open = conflicts.filter((c) => !vcs.choices[c.path]).length;
      apply.disabled = open > 0;
      left.textContent = open ? `${plural(open, "file")} still to choose` : "";
    };
    const radios = [];
    const side = (conflict, value, label, by, changes) => {
      const radio = el("input", {
        type: "radio",
        name: `vcs-side-${conflict.path}`,
        value,
        onchange: () => {
          vcs.choices[conflict.path] = value;
          update();
        },
      });
      radio.checked = vcs.choices[conflict.path] === value;
      radios.push(radio);
      return el("div", { class: "vcs-conflict-side" }, [
        el("label", { class: "vcs-choice" }, [radio, el("b", {}, label)]),
        el("div", { class: "vcs-meta" }, by ? `${by.author} · ${vcsDate(by.date)}` : "author unknown"),
        vcsChangeTable(changes),
      ]);
    };
    const all = (value) => () => radios.filter((r) => r.value === value).forEach((r) => {
      r.checked = true;
      r.dispatchEvent(new Event("change"));
    });
    apply.onclick = async () => {
      apply.disabled = true;
      const choices = Object.fromEntries(conflicts.map((c) => [c.path, vcs.choices[c.path]]));
      try {
        const r = await apiSend("POST", "/api/vcs/resolve", { choices });
        // An error leaves the dialog and its choices; new conflicts reopen it.
        if (r.result.state === "conflicts" || r.result.state === "ok" || r.result.state === "up-to-date") close();
        await vcsSynced(r, false);
      } catch (err) {
        await uiAlert(describeError(err), "Not resolved");
      }
      update();
      await vcsRefresh();
    };
    const body = el("div", { class: "vcs-conflicts" }, [
      el("div", { class: "dialog-message" }, "You and someone else changed the same files. Pick a side for each; nothing changes until you press Apply."),
      ...conflicts.map((c) => el("fieldset", { class: "vcs-conflict" }, [
        el("legend", {}, c.kind ? `${c.kind}/${c.key}` : c.path),
        el("div", { class: "field-hint" }, c.reason),
        el("div", { class: "vcs-sides" }, [
          side(c, "mine", "Mine", c.mine_by, c.mine_changes),
          side(c, "theirs", "Theirs", c.theirs_by, c.theirs_changes),
        ]),
      ])),
      el("div", { class: "vcs-conflict-buttons" }, [
        el("button", { class: "secondary", type: "button", onclick: all("mine") }, "All mine"),
        el("button", { class: "secondary", type: "button", onclick: all("theirs") }, "All theirs"),
        left,
        el("button", { class: "secondary", type: "button", onclick: close }, "Cancel"),
        apply,
      ]),
    ]);
    update();
    return body;
  }, null, { wide: true });
}
