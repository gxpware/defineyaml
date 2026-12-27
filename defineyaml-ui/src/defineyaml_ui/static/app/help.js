// Help, About and Preferences. The texts are in defineyaml_editor/manual.py, shared with
// the desktop editor; with helpers off the server leaves the jokes out.
// Part of the editor frontend: classic scripts sharing one global scope, loaded in
// order by index.html (no build step). See core.js for the editing model.

function shortcutList() {
  const mod = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";
  return el("div", { class: "shortcut-list" }, [
    [[mod, "K"], "Find an object (also /)"],
    [[mod, "S"], "Save the open object"],
    [["Alt", "←"], "Back to the previous object"],
    [["Alt", "↑ ↓"], "Previous / next variable, in its full form"],
    [["Esc"], "Close a dialog / clear the filter"],
    [["?"], "Help"],
  ].map(([keys, what]) => el("div", { class: "shortcut" }, [el("span", {}, keys.map((k) => el("kbd", {}, k))), el("span", {}, what)])));
}

// Help · About · Preferences: at the foot of the sidebar and on the start screen.
function footLinks() {
  return el("div", { class: "foot-links" }, [["Help", openHelp], ["About", openAbout], ["Preferences", openPreferences]].map(([text, open]) =>
    el("button", { class: "link-btn", type: "button", onclick: () => open() }, text)));
}

// openModal, plus what a dialog opened from a link needs: focus goes in, and back out.
function openHelpDialog(title, body, opts) {
  const before = document.activeElement;
  openModal(title, () => body, () => before && before.focus && before.focus(), opts);
  const first = body.querySelector("button, select, input");
  if (first) first.focus();
}

async function loadManual() {
  try {
    return await API.manual(helpersOn === false);
  } catch (err) {
    showStatus(false, describeError(err));
    return null;
  }
}

function manualText(text) {
  return text.split(/(https:\/\/[\w./-]*\w)/).map((part) =>
    part.startsWith("https://") ? el("a", { href: part, target: "_blank", rel: "noopener noreferrer" }, part) : part);
}

function manualEntries(entries) {
  return el("div", { class: "help-entries" }, entries.map((e) => el("section", { class: "help-entry" }, [
    el("h3", {}, e.title),
    el("p", {}, manualText(e.fact)),
    e.joke ? el("p", { class: "help-joke" }, e.joke) : null,
  ])));
}

async function openHelp() {
  const manual = await loadManual();
  if (!manual) return;
  const tabs = [
    ...manual.sections.map((s) => [s.id, s.face, s.title, () => [s.joke ? el("p", { class: "help-lead" }, s.joke) : null, manualEntries(s.entries)]]),
    ["keys", helpersOn === false ? "" : "⌨️", "Shortcuts", () => [shortcutList()]],
  ];
  const panel = el("div", { class: "help-panel", role: "tabpanel", id: "help-panel", tabindex: "0" });
  const buttons = tabs.map(([id, face, title], n) => el("button", {
    type: "button", role: "tab", id: `help-tab-${id}`, "aria-controls": "help-panel",
    onclick: () => show(n),
    onkeydown: (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      const next = (n + step + tabs.length) % tabs.length;
      show(next);
      buttons[next].focus();
    },
  }, [face ? el("span", { "aria-hidden": "true" }, `${face} `) : null, title]));
  function show(n) {
    buttons.forEach((b, i) => {
      b.setAttribute("aria-selected", String(i === n));
      b.tabIndex = i === n ? 0 : -1;
    });
    panel.setAttribute("aria-labelledby", buttons[n].id);
    clear(panel);
    for (const node of tabs[n][3]()) if (node) panel.appendChild(node);
    panel.scrollTop = 0;
  }
  show(0);
  openHelpDialog("Help", el("div", { class: "help" }, [el("div", { class: "help-tabs", role: "tablist" }, buttons), panel]), { wide: true });
}

// Every item once, in random order, before any comes back.
function shuffled(items) {
  let left = [];
  return () => {
    if (!left.length) left = [...items];
    return left.splice(Math.floor(Math.random() * left.length), 1)[0];
  };
}

async function openAbout() {
  const manual = await loadManual();
  if (!manual) return;
  const { about } = manual;
  const fun = about.jokes.length > 0;
  const body = el("div", { class: "help" }, [
    el("div", { class: "about-hero" }, [
      fun ? el("div", { class: "about-faces", "aria-hidden": "true" }, "🦡🦝") : null,
      el("div", {}, [
        el("div", { class: "about-name" }, "DefineYAML"),
        el("div", { class: "about-version" }, about.version),
        fun ? el("div", { class: "about-tagline" }, shuffled(about.taglines)()) : null,
      ]),
    ]),
  ]);
  if (fun) {
    const line = el("div", { class: "about-joke", role: "status" });
    const next = shuffled(about.jokes);
    const tell = ({ face, text }) => {
      clear(line);
      line.appendChild(el("span", { class: "helper-face", "aria-hidden": "true" }, face));
      line.appendChild(el("span", {}, text));
    };
    tell(next());
    body.appendChild(line);
    body.appendChild(el("div", { class: "about-buttons" }, [
      el("button", { class: "secondary", type: "button", onclick: () => tell(next()) }, "Another one"),
      el("button", { class: "secondary", type: "button", onclick: () => emojiRain() || tell({ face: "🦝", text: about.rain_off }) }, about.rain_button),
    ]));
  }
  body.appendChild(el("h2", {}, "The facts"));
  body.appendChild(manualEntries(about.facts));
  if (fun) {
    body.appendChild(el("h2", {}, "The staff"));
    body.appendChild(el("div", { class: "help-entries" }, about.staff.map((s) => el("section", { class: "help-entry" }, [
      el("h3", {}, `${s.face} ${s.name}`),
      el("div", { class: "staff-role" }, s.role),
      el("p", { class: "staff-note" }, s.note),
    ]))));
  }
  openHelpDialog("About", body, { wide: true });
}

// False, and nothing falls, when the system asks for reduced motion.
function emojiRain() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  const faces = ["🦝", "🦝", "🦡", "🗑️"];
  const rain = el("div", { class: "emoji-rain", "aria-hidden": "true" }, Array.from({ length: 48 }, () => el("span", {
    style: `left:${Math.random() * 98}%;animation-delay:${Math.random() * 1.6}s;--spin:${Math.random() * 720 - 360}deg`,
  }, faces[Math.floor(Math.random() * faces.length)])));
  document.body.appendChild(rain);
  setTimeout(() => rain.remove(), 4800);
  return true;
}

function savePreference(changes) {
  return API.putPreferences(changes).catch((err) => showStatus(false, describeError(err)));
}

// Every control applies at once, like the version control settings.
async function openPreferences() {
  let preferences;
  let sheets;
  try {
    [preferences, sheets] = await Promise.all([API.getPreferences(), API.stylesheets()]);
  } catch (err) {
    showStatus(false, describeError(err));
    return;
  }
  const hint = (id, text) => el("div", { class: "field-hint", id }, text);
  const sheet = el("select", { id: "pref-stylesheet", "aria-describedby": "pref-stylesheet-hint", onchange: () => setStylesheet(sheet.value) });
  fillStylesheets(sheet, sheets);
  sheet.value = preferences.stylesheet;
  const looks = [["system", "Same as the system"], ["light", "Light"], ["dark", "Dark"]].map(([value, text]) => {
    const radio = el("input", {
      type: "radio", name: "pref-appearance", value,
      onchange: () => {
        applyAppearance(value);
        savePreference({ appearance: value });
      },
    });
    radio.checked = preferences.appearance === value;
    return el("label", { class: "vcs-choice" }, [radio, text]);
  });
  const toggle = (id, label, on, text, change) => {
    const box = el("input", { type: "checkbox", id, "aria-describedby": `${id}-hint`, onchange: () => change(box.checked) });
    box.checked = on;
    return el("div", { class: "vcs-setting" }, [el("label", { class: "toggle", for: id }, [box, label]), hint(`${id}-hint`, text)]);
  };
  const treeOpen = !!document.getElementById("sidebar"); // not on the start screen
  openHelpDialog("Preferences", el("div", {}, [
    el("section", { class: "pref-section" }, [
      el("h2", {}, el("label", { for: "pref-stylesheet" }, "define.html stylesheet")),
      sheet,
      hint("pref-stylesheet-hint", "Only for define.html opened from the editors. The one define.xml itself names is a separate field, odm: stylesheet in study.yaml."),
    ]),
    el("fieldset", { class: "vcs-setting" }, [el("legend", {}, "Appearance"), ...looks]),
    treeOpen
      ? el("section", { class: "pref-section" }, [
          el("h2", {}, "This tree"),
          toggle("pref-autosave", "Autosave", state.autosave, "Saves about a second after each edit. A changed Name waits for Save.", setAutosave),
          toggle("pref-helpers", "Badger and raccoon", helpersOn !== false, "Tips in the sidebar, and the jokes in Help and About. Off leaves the facts.", setHelpers),
          el("button", { class: "secondary", type: "button", onclick: openVcsSettings }, "Version control…"),
        ])
      : null,
  ]));
}
