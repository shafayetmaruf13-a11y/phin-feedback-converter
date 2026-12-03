// FeedbackBridge, browser version.
//
// The conversion is the same Python code as the desktop app (phin/), run in
// this browser by Pyodide. Survey files are read here and never sent anywhere.
// Each person's settings are kept in this browser's storage, encrypted
// with the user's password (PBKDF2-SHA256 + AES-GCM); it is decrypted into
// memory only while the page is unlocked.
"use strict";

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.2/full/";
const VAULT_KEY = "phin.vault.v1";
const FAILS_KEY = "phin.unlockFails.v1";
const MIN_PASSWORD = 10;
const PBKDF2_ITERATIONS = 600000;
const MAX_FAILS = 5;
const LOCK_MINUTES = 5;
const IDLE_LOCK_MINUTES = 30;

let py = null;         // Pyodide
let web = null;        // the phin.web Python module
let settingsText = null;   // decrypted settings.json, in memory only while unlocked
let vaultKey = null;   // AES key derived from the password, in memory only while unlocked
let vaultSalt = null;
let idleTimer = null;

const $ = (id) => document.getElementById(id);
const VIEWS = ["view-loading", "view-setup", "view-locked", "view-convert", "view-settings"];

function show(view) {
  for (const id of VIEWS) $(id).hidden = id !== view;
  $("nav").hidden = view !== "view-convert" && view !== "view-settings";
  $("nav-convert").setAttribute("aria-current", view === "view-convert" ? "page" : "false");
  $("nav-settings").setAttribute("aria-current", view === "view-settings" ? "page" : "false");
}

function showError(id, message) {
  const box = $(id);
  box.replaceChildren();
  const p = document.createElement("p");
  p.className = "notice-title";
  p.textContent = message;
  box.append(p);
  box.hidden = !message;
}

function clearError(id) { $(id).hidden = true; $(id).replaceChildren(); }

// ------------------------------------------------------------ storage

function storageGet(key) {
  try { return window.localStorage.getItem(key); } catch (e) { return null; }
}
function storageSet(key, value) {
  try { window.localStorage.setItem(key, value); return true; } catch (e) { return false; }
}
function storageRemove(key) {
  try { window.localStorage.removeItem(key); } catch (e) { /* nothing stored */ }
}

// ------------------------------------------------------------ encryption

const toB64 = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes)));
const fromB64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

async function deriveKey(password, salt, iterations) {
  const material = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt, iterations },
    material, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}

async function saveVault(text) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, vaultKey, new TextEncoder().encode(text));
  return storageSet(VAULT_KEY, JSON.stringify({
    v: 1, iterations: PBKDF2_ITERATIONS, salt: toB64(vaultSalt), iv: toB64(iv), data: toB64(data),
  }));
}

async function openVault(password) {
  const vault = JSON.parse(storageGet(VAULT_KEY));
  const salt = fromB64(vault.salt);
  const key = await deriveKey(password, salt, vault.iterations);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: fromB64(vault.iv) }, key, fromB64(vault.data));
  return { key, salt, text: new TextDecoder().decode(plain) };  // throws if the password is wrong
}

// ------------------------------------------------------------ startup

async function start() {
  if (!window.crypto || !crypto.subtle) {
    showError("loading-error", "This browser can't run the converter securely. Use an up-to-date Chrome, Edge, Firefox or Safari.");
    return;
  }
  try {
    $("loading-text").textContent = "Loading Python in your browser…";
    py = await loadPyodide({ indexURL: PYODIDE_URL });
    const manifest = await (await fetch("manifest.json", { cache: "no-cache" })).json();
    $("loading-text").textContent = "Loading the Excel reader…";
    for (const wheel of manifest.wheels) {
      const buffer = await (await fetch("wheels/" + wheel)).arrayBuffer();
      py.unpackArchive(buffer, "wheel");
    }
    $("loading-text").textContent = "Loading the converter…";
    py.FS.mkdirTree("/home/pyodide/phin");
    for (const name of manifest.modules) {
      const source = await (await fetch("py/phin/" + name, { cache: "no-cache" })).text();
      py.FS.writeFile("/home/pyodide/phin/" + name, source);
    }
    web = py.pyimport("phin.web");
    $("app-version").textContent = py.runPython("import phin; phin.APP_VERSION");
    buildDateChoices();
  } catch (e) {
    showError("loading-error", "The converter couldn't load. Check your internet connection and reload the page. (" + e.message + ")");
    return;
  }
  if (storageGet(VAULT_KEY)) {
    show("view-locked");
    $("unlock-password").focus();
  } else {
    openSetup();
  }
}

function buildDateChoices() {
  const box = $("date-format-choices");
  for (const [key, description] of JSON.parse(web.date_formats())) {
    const label = document.createElement("label");
    label.className = "checkbox";
    const input = document.createElement("input");
    input.type = "radio"; input.name = "date_format"; input.value = key;
    const span = document.createElement("span");
    const strong = document.createElement("strong");
    strong.textContent = key;
    span.append(strong, " — " + description);
    label.append(input, span);
    box.append(label);
  }
}

// ------------------------------------------------------------ setup

function openSetup() {
  $("setup-form").reset();
  clearError("setup-error");
  show("view-setup");
  $("setup-password").focus();
}

$("setup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError("setup-error");
  const password = $("setup-password").value;
  if (password.length < MIN_PASSWORD) { showError("setup-error", `The password must be at least ${MIN_PASSWORD} characters.`); return; }
  if (password !== $("setup-confirm").value) { showError("setup-error", "The two passwords don't match."); return; }
  vaultSalt = crypto.getRandomValues(new Uint8Array(16));
  vaultKey = await deriveKey(password, vaultSalt, PBKDF2_ITERATIONS);
  settingsText = web.new_settings();
  $("setup-form").reset();
  storageRemove(FAILS_KEY);
  const saved = await saveVault(settingsText);
  openSettings();
  if (!saved) {
    showError("settings-error", "This browser won't let the page save settings (private window or blocked storage). " +
      "They'll be used until you close the page.");
  }
});

// ------------------------------------------------------------ settings page

const DATE_HINT = "This is pre-selected on the Convert page. You choose the actual format each time you convert a file.";

function textInput(name, value, label, extra = {}) {
  return el("input", { type: "text", name, value, autocomplete: "off", "aria-label": label, ...extra });
}

function editRow(kind, name, value) {
  const isSite = kind === "site";
  const remove = el("button", { type: "button", class: "link-button" }, "Remove");
  const row = el("tr", {},
    el("td", {}, textInput(kind + "_name", name, isSite ? "Clinic location" : "Surgeon name",
      { placeholder: isSite ? "Location name" : "Surgeon name" })),
    el("td", {}, textInput(kind + "_value", value, isSite ? "PHIN site ID" : "GMC number",
      isSite ? { placeholder: "PHIN site ID" } : { placeholder: "7 digits", inputmode: "numeric", maxlength: "7" })),
    el("td", {}, remove));
  remove.addEventListener("click", () => row.remove());
  return row;
}

function editTable(kind, rows, headers, addLabel) {
  const body = el("tbody", {}, ...rows.map(([name, value]) => editRow(kind, name, value)));
  if (!rows.length) body.append(editRow(kind, "", ""));
  const add = el("button", { type: "button", class: "button button-secondary" }, addLabel);
  add.addEventListener("click", () => {
    const row = editRow(kind, "", "");
    body.append(row);
    row.querySelector("input").focus();
  });
  return [el("div", { class: "table-scroll" }, el("table", { class: "edit-table" },
    el("thead", {}, el("tr", {}, ...headers.map((h) => el("th", { scope: "col" }, h)))), body)),
    el("p", {}, add)];
}

function field(key, label, required, value, hint) {
  const input = textInput(key, value, label, { id: "set-" + key });
  input.removeAttribute("aria-label");
  return el("div", { class: "field" },
    el("label", { for: "set-" + key, class: "field-label" }, label, required ? " " : null,
      required ? el("span", { class: "required" }, "required") : null),
    input, hint ? el("p", { class: "hint" }, hint) : null);
}

function openSettings(message) {
  const form = JSON.parse(web.settings_form(settingsText));
  const dates = el("fieldset", { class: "choices" }, el("legend", { class: "field-label" }, "Default date format"),
    el("p", { class: "hint" }, DATE_HINT));
  for (const [key, description] of JSON.parse(web.date_formats())) {
    const input = el("input", { type: "radio", name: "set1_date_format", value: key });
    input.checked = key === form.date_format;
    dates.append(el("label", { class: "checkbox" }, input, el("span", {}, el("strong", {}, key), " — " + description)));
  }
  const hints = { collection: "PHIN codes: 1 SMS / text / app · 2 tablet or kiosk at discharge · 3 paper at discharge · " +
    "4 paper sent home · 5 telephone · 6 online once home · 7 other" };
  const save = el("button", { type: "submit", class: "button" }, "Save settings");
  const cancel = el("button", { type: "button", class: "button button-secondary" }, "Cancel");
  cancel.addEventListener("click", unlocked);
  $("settings-form").replaceChildren(
    el("section", { class: "card" }, el("h2", {}, "Set 1 export"), dates),
    el("section", { class: "card" }, el("h2", {}, "Fixed values"),
      el("p", { class: "hint" }, "Fields marked required must be filled in before a file can be downloaded."),
      el("div", { class: "field-grid" },
        ...form.fixed.map(([key, label, required, value]) => field(key, label, required, value, hints[key])),
        field("id_hash_length", "UNIQUE_FEEDBACK_ID hash length (8–64)", false, form.id_hash_length,
          "Default 16. Changing this or the prefix changes every ID.")),
      el("h3", {}, "Q_COMPLETED codes ", el("span", { class: "required" }, "required")),
      el("div", { class: "field-grid" },
        ...form.q_completed.map(([key, label, value]) => field("q_completed_" + key, label, false, value)))),
    el("section", { class: "card" }, el("h2", {}, "Sites"),
      el("p", { class: "hint" }, "Clinic location exactly as patients choose it in the survey → PHIN site ID. " +
        "Case and extra spaces are ignored."),
      ...editTable("site", form.sites, ["Clinic location", "PHIN site ID", ""], "Add a site")),
    el("section", { class: "card" }, el("h2", {}, "Surgeons"),
      el("p", { class: "hint" }, "Surgeon name as it appears in the survey → 7-digit GMC number (digits only; " +
        "the converter adds the \"C\"). Titles such as Mr or Dr are ignored when matching."),
      ...editTable("surgeon", form.surgeons, ["Surgeon name", "GMC number", ""], "Add a surgeon")),
    el("p", { class: "form-actions" }, save, cancel));
  clearError("settings-error");
  const status = $("settings-status");
  status.replaceChildren(el("p", { class: "notice-title" }, el("span", { class: "tag tag-success" }, "Done"), " " + (message || "")));
  status.hidden = !message;
  $("settings-import").value = "";
  show("view-settings");
  resetIdleTimer();
}

$("settings-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("settings-status").hidden = true;
  clearError("settings-error");
  const values = {};
  for (const input of $("settings-form").querySelectorAll("input")) {
    if (input.type === "radio") { if (input.checked) values[input.name] = input.value; continue; }
    if (/_(name|value)$/.test(input.name) && /^(site|surgeon)_/.test(input.name)) {
      (values[input.name] = values[input.name] || []).push(input.value);
    } else {
      values[input.name] = input.value;
    }
  }
  // Blank rows are ignored rather than reported.
  for (const kind of ["site", "surgeon"]) {
    const names = values[kind + "_name"] || [], ids = values[kind + "_value"] || [];
    const keep = names.map((n, i) => n.trim() || (ids[i] || "").trim());
    values[kind + "_name"] = names.filter((_, i) => keep[i]);
    values[kind + "_value"] = ids.filter((_, i) => keep[i]);
  }
  const result = JSON.parse(web.save_form(JSON.stringify(values), settingsText));
  if (result.errors) {
    const box = $("settings-error");
    box.replaceChildren(el("p", { class: "notice-title" }, el("span", { class: "tag tag-error" }, "Error"),
      " Settings not saved. Please fix:"), el("ul", {}, ...result.errors.map((e) => el("li", {}, e))));
    box.hidden = false;
    box.scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  settingsText = result.settings;
  const saved = await saveVault(settingsText);
  openSettings(saved ? "Settings saved." : "Settings updated for now, but this browser won't let the page keep them after it closes.");
  $("settings-status").scrollIntoView({ behavior: "smooth", block: "start" });
});

$("settings-export").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([settingsText], { type: "application/json" }));
  const link = el("a", { href: url, download: "settings.json" });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
});

$("settings-import").addEventListener("change", async () => {
  clearError("settings-error");
  const file = $("settings-import").files[0];
  if (!file) return;
  if (file.size > 1024 * 1024) { showError("settings-error", "That file is too big to be a settings.json."); return; }
  const text = await file.text();
  const summary = JSON.parse(web.check_settings(text));
  if (summary.error) { showError("settings-error", summary.error); $("settings-import").value = ""; return; }
  if (!window.confirm("Replace all the settings in this browser with the ones in this file?")) {
    $("settings-import").value = ""; return;
  }
  settingsText = text;
  const saved = await saveVault(settingsText);
  openSettings(`Loaded ${summary.sites} location(s) and ${summary.surgeons} surgeon(s) from the file` +
    (saved ? "." : ", but this browser won't let the page keep them after it closes."));
});

// ------------------------------------------------------------ unlock / lock

function failState() {
  try { return JSON.parse(storageGet(FAILS_KEY)) || { count: 0, until: 0 }; } catch (e) { return { count: 0, until: 0 }; }
}

$("unlock-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError("unlock-error");
  const fails = failState();
  if (fails.until > Date.now()) {
    const minutes = Math.ceil((fails.until - Date.now()) / 60000);
    showError("unlock-error", `Too many wrong passwords. Try again in ${minutes} minute(s).`);
    return;
  }
  const button = $("unlock-form").querySelector("button");
  button.disabled = true;
  try {
    const opened = await openVault($("unlock-password").value);
    vaultKey = opened.key; vaultSalt = opened.salt; settingsText = opened.text;
    storageRemove(FAILS_KEY);
    $("unlock-form").reset();
    unlocked();
  } catch (e) {
    const count = fails.count + 1;
    storageSet(FAILS_KEY, JSON.stringify(count >= MAX_FAILS
      ? { count: 0, until: Date.now() + LOCK_MINUTES * 60000 } : { count, until: 0 }));
    showError("unlock-error", count >= MAX_FAILS
      ? `Too many wrong passwords. Try again in ${LOCK_MINUTES} minutes.` : "That password is wrong.");
  } finally {
    button.disabled = false;
  }
});

$("forgot").addEventListener("click", () => {
  if (!window.confirm("Start again? This clears the settings saved in this browser.")) return;
  storageRemove(VAULT_KEY); storageRemove(FAILS_KEY);
  vaultKey = null; vaultSalt = null; settingsText = null;
  openSetup();
});

function lock() {
  settingsText = null; vaultKey = null; vaultSalt = null;
  if (web) web.clear();
  $("results").hidden = true; $("results").replaceChildren();
  $("convert-form").reset();
  clearTimeout(idleTimer);
  show(storageGet(VAULT_KEY) ? "view-locked" : "view-setup");
}

function resetIdleTimer() {
  clearTimeout(idleTimer);
  if (settingsText) idleTimer = setTimeout(lock, IDLE_LOCK_MINUTES * 60000);
}
for (const type of ["click", "keydown", "pointermove"]) document.addEventListener(type, resetIdleTimer, { passive: true });

$("nav-lock").addEventListener("click", lock);
$("nav-settings").addEventListener("click", () => openSettings());
$("nav-convert").addEventListener("click", () => unlocked());
$("missing-settings").addEventListener("click", () => openSettings());

function unlocked() {
  const summary = JSON.parse(web.check_settings(settingsText));
  $("settings-summary").textContent =
    `Your settings: ${summary.sites} clinic location(s), ${summary.surgeons} surgeon(s).`;
  const list = $("settings-missing-list");
  list.replaceChildren(...summary.missing.map((item) => Object.assign(document.createElement("li"), { textContent: item })));
  $("settings-missing").hidden = summary.missing.length === 0;
  const choice = document.querySelector(`input[name="date_format"][value="${summary.date_format}"]`);
  if (choice) choice.checked = true;
  clearError("convert-error");
  show("view-convert");
  resetIdleTimer();
}

// ------------------------------------------------------------ convert

$("convert-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError("convert-error");
  $("results").hidden = true;
  $("results").replaceChildren();
  web.clear();
  const file = $("convert-file").files[0];
  const format = document.querySelector('input[name="date_format"]:checked');
  if (!file) { showError("convert-error", "Please choose a file to convert."); return; }
  if (!file.name.toLowerCase().endsWith(".xlsx")) {
    showError("convert-error", "Only Excel .xlsx files can be converted. Save the export as .xlsx and try again."); return;
  }
  if (file.size > 10 * 1024 * 1024) { showError("convert-error", "The file is larger than 10 MB. Please use a smaller export."); return; }
  if (!format) { showError("convert-error", "Choose the date format used in the file."); return; }

  const button = $("convert-button");
  button.disabled = true; button.textContent = "Converting…";
  await new Promise((resolve) => setTimeout(resolve, 30));  // let the page update first
  let result;
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    result = JSON.parse(web.convert(bytes, settingsText, format.value, ""));
  } catch (e) {
    result = { error: "Something went wrong while converting. Check the file and try again." };
  } finally {
    button.disabled = false; button.textContent = "Convert";
    $("convert-file").value = "";
  }
  if (result.error) {
    let message = result.error;
    if (result.found_headers && result.found_headers.length) message += " Headers found: " + result.found_headers.join(" | ");
    showError("convert-error", message);
    return;
  }
  renderResults(result);
});

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value; else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

function notice(kind, tagText, text, ...more) {
  return el("div", { class: `notice notice-${kind}`, role: kind === "error" ? "alert" : "status" },
    el("p", { class: "notice-title" }, el("span", { class: `tag tag-${kind}` }, tagText), " " + text), ...more);
}

function severityTag(isError) {
  return isError ? el("span", { class: "tag tag-error" }, "Error") : el("span", { class: "tag tag-warning" }, "Warning");
}

function table(label, headers, rows) {
  return el("div", { class: "table-scroll", tabindex: "0", role: "region", "aria-label": label },
    el("table", { class: "issues" },
      el("thead", {}, el("tr", {}, ...headers.map((h) => el("th", { scope: "col" }, h)))),
      el("tbody", {}, ...rows.map((cells) => el("tr", {}, ...cells.map((c) => el("td", {}, c)))))));
}

function renderResults(r) {
  const box = $("results");
  const parts = [el("h2", {}, "Conversion results"),
    el("p", { class: "hint" }, `Timestamps read as ${r.date_format}. If that was wrong, convert the file again with the right format.`)];

  if (r.missing.length) {
    parts.push(notice("error", "No file made", "No Excel file was made because some required settings are empty.",
      el("ul", {}, ...r.missing.map((m) => el("li", {}, m)))));
  } else if (r.exported === 0) {
    parts.push(notice("error", "Error", "No rows could be exported. Fix the problems below and convert again."));
  } else if (r.errors) {
    parts.push(notice("error", "Errors found",
      `${r.exported} of ${r.rows_read} rows are ready; ${r.excluded} ${r.excluded === 1 ? "was" : "were"} left out.`));
  } else {
    parts.push(notice("success", "Success", `All ${r.exported} rows converted` +
      (r.warnings ? `, with ${r.warnings} warning${r.warnings === 1 ? "" : "s"} to review.` : ".")));
  }

  parts.push(el("dl", { class: "stats" },
    ...[["Rows read", r.rows_read, ""], ["Exported", r.exported, " stat-success"], ["Excluded", r.excluded, ""],
      ["Errors", r.errors, " stat-error"], ["Warnings", r.warnings, " stat-warning"]]
      .map(([label, value, cls]) => el("div", { class: "stat" + cls }, el("dt", {}, label), el("dd", {}, String(value))))));

  for (const [isError, message] of r.notices) {
    parts.push(isError ? notice("error", "Check dates", message) : notice("warning", "Dates", message));
  }
  if (r.first_date) {
    parts.push(el("p", {}, el("strong", {}, "Dates in this file: "), `${r.first_date} to ${r.last_date}. `,
      el("span", { class: "hint" }, "If that isn't the period you expected, the date format is probably wrong.")));
  }

  if (r.filename) {
    const downloads = el("div", { class: "download-buttons" });
    const clean = el("button", { type: "button", class: "button" }, `Download ${r.filename}`);
    clean.addEventListener("click", () => download(false, r.filename));
    downloads.append(clean);
    if (r.includable) {
      const all = el("button", { type: "button", class: "button button-secondary" },
        `Download with ${r.includable} error row${r.includable === 1 ? "" : "s"} included (not recommended)`);
      all.addEventListener("click", () => download(true, r.filename));
      downloads.append(all);
    }
    parts.push(el("section", { class: "card" }, el("h2", {}, "Download"), downloads,
      el("p", { class: "hint" }, "The file is made in your browser and saved straight to your computer. " +
        "Empty responses, duplicates and rows without a Patient ID are never included.")));
  }

  if (r.groups.length) {
    parts.push(el("section", { class: "card" }, el("h2", {}, "What to fix"),
      el("p", { class: "hint" }, "Problems grouped together, most rows first. Most are fixed on the Settings page."),
      table("Problems grouped", ["Rows", "Field", "Severity", "Problem"],
        r.groups.map(([isError, field, group, count]) => [String(count), field, severityTag(isError), group]))));
  }

  const every = el("section", {}, el("h2", {}, "Every issue, by row"));
  if (r.issues.length) {
    every.append(table("Issues table", ["Set 1 row", "Field", "Severity", "Problem"],
      r.issues.map(([row, field, isError, problem]) => [String(row), field, severityTag(isError), problem])));
    if (r.more_issues) {
      every.append(el("p", { class: "hint" }, `Showing the first ${r.issues.length} issues. ` +
        (r.filename ? `${r.more_issues} more are listed in the ISSUES sheet of the download.` : `${r.more_issues} more aren't shown.`)));
    }
  } else {
    every.append(el("p", {}, "No issues found."));
  }
  parts.push(every);

  box.replaceChildren(...parts);
  box.hidden = false;
  box.querySelector("h2").scrollIntoView({ behavior: "smooth", block: "start" });
}

function download(includeErrors, filename) {
  const proxy = web.output(includeErrors);
  const bytes = proxy.toJs();
  proxy.destroy();
  const url = URL.createObjectURL(new Blob([bytes], {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const link = el("a", { href: url, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

start();
