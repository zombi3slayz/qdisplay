"use strict";
/* QDisplay Companion UI. Plain JS, no libraries. All text goes in via textContent. */
const TOKEN = document.querySelector('meta[name="qd-token"]').content;
const $ = (id) => document.getElementById(id);
let S = null;            // last /api/state
let activeTab = "device";
let selectedApk = null;
let lcSeq = 0;
let lcLines = [];

function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") n.className = v; else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
  }
  for (const c of kids) n.append(c);
  return n;
}
function fill(node, ...kids) { node.replaceChildren(...kids); }
function kv(node, rows) {
  const out = [];
  for (const [k, v] of rows) { out.push(el("dt", { text: k }), el("dd", { text: v === null || v === undefined || v === "" ? "–" : String(v) })); }
  fill(node, ...out);
}
let toastTimer = null;
function toast(msg, bad) {
  const t = $("toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, bad ? 7000 : 3500);
}
async function api(method, path, body) {
  const opt = { method, headers: { "X-QD-Token": TOKEN } };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  let j = null;
  try { j = await r.json(); } catch (e) { j = { ok: false, error: "bad response" }; }
  if (!r.ok && j && j.ok !== false) j.ok = false;
  return j;
}
const get = (p) => api("GET", p);
const post = (p, b) => api("POST", p, b || {});
function say(res, okMsg) {
  if (res && res.ok !== false) toast(okMsg || res.message || "Done"); else toast((res && (res.error || res.message)) || "Failed", true);
  return res;
}
function showOut(id, res) {
  const n = $(id); const txt = res && (res.message || res.error) || ""; n.textContent = txt; n.hidden = !txt;
}
function confirmDialog(title, text, okLabel) {
  return new Promise((resolve) => {
    const d = $("confirm"); $("confirm-title").textContent = title; $("confirm-text").textContent = text;
    $("confirm-ok").textContent = okLabel || "Confirm";
    const done = () => { d.removeEventListener("close", done); resolve(d.returnValue === "ok"); };
    d.addEventListener("close", done);
    d.returnValue = "cancel";
    if (d.showModal) d.showModal(); else resolve(window.confirm(text));
  });
}

/* ---------- theme ---------- */
function setTheme(t) {
  document.documentElement.dataset.theme = t; localStorage.setItem("qd-theme", t);
  $("theme-btn").textContent = "Theme: " + t;
}
setTheme(localStorage.getItem("qd-theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
$("theme-btn").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");

/* ---------- tabs ---------- */
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
  activeTab = b.dataset.tab;
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + activeTab));
  if (activeTab === "screen") refreshShot(false);
  if (activeTab === "session") loadFile();
  if (activeTab === "install") listApks();
}));

/* ---------- state render ---------- */
function setChip(id, text, cls) { const c = $(id); c.textContent = text; c.className = "chip" + (cls ? " " + cls : ""); }

function render(s) {
  S = s;
  $("chip-mock").hidden = !s.mock;
  setChip("chip-adb", s.adb.found ? "adb ready" : "adb missing", s.adb.found ? "ok" : "bad");
  const sel = s.devices.find((d) => d.selected);
  setChip("chip-dev", sel ? (sel.model || "headset") + " " + sel.hint : (s.devices.length ? "pick a headset" : "no headset"), sel ? "ok" : "warn");
  // device panel
  $("adb-line").textContent = s.adb.path ? "Using: " + s.adb.path : "adb was not found. Install Android platform-tools or SideQuest, or enter its path.";
  fill($("adb-cands"), ...s.adb.candidates.map((c) => el("li", { class: "mono small", text: c })));
  const de = $("dev-error"); de.hidden = !s.device_error; de.textContent = s.device_error || "";
  fill($("dev-list"), ...(s.devices.length ? s.devices.map((d) => el("li", { class: d.selected ? "sel" : "" },
    el("strong", { text: d.model || "device" }), el("span", { class: "mono", text: d.hint }),
    el("span", { class: "chip " + (d.state === "device" ? "ok" : "warn"), text: d.state + (d.wifi ? " · Wi-Fi" : "") }),
    d.selected ? el("span", { class: "muted", text: "selected" }) : el("button", { class: "btn", text: "Select", onclick: async () => say(await post("/api/select", { key: d.key }), "Selected"), ...(d.state === "device" ? {} : { disabled: "" }) })))
    : [el("li", { class: "muted", text: "No devices. Plug in the headset with USB, or use Wi-Fi ADB below." })]));
  const i = s.info || {}, b = i.battery || {}, a = i.app || {};
  kv($("dev-info"), sel ? [
    ["Model", i.model], ["OS build", i.os_build], ["Android", i.android ? i.android + " (SDK " + i.sdk + ")" : ""],
    ["Battery", b.level !== undefined ? b.level + "% " + (b.status || "") + (b.usb ? " · USB" : "") : ""],
    ["QDisplay", a.installed === undefined ? "" : (a.installed ? "installed, v" + a.version : "not installed")],
  ] : [["Status", "No headset selected"]]);
  $("app-line").textContent = !sel ? "Select a headset first." : (a.installed ? "QDisplay v" + a.version + " is installed." : "QDisplay is not installed on this headset.");
  // live chip
  const lv = s.live_enabled ? "live polling on" : "live polling off";
  setChip("chip-live", lv, s.live_enabled ? "ok" : "");
  // scrcpy
  const sc = s.scrcpy;
  $("s-scrcpy").disabled = !sc.available || sc.running; $("s-scrcpy-stop").hidden = !sc.running;
  $("s-scrcpy-note").textContent = sc.available ? "scrcpy found: " + sc.path : "scrcpy is not installed (optional). Install it to get a real-time mirror: Linux 'sudo apt install scrcpy', macOS 'brew install scrcpy', Windows 'winget install Genymobile.scrcpy'.";
  // team link
  renderTL(s);
  // session
  kv($("ses-kv"), [["Folder", s.session.dir], ["Sessions folder", s.session.sessions], ["Started", s.session.name], ["Companion events", (s.events || []).slice(-1)[0] || ""]]);
  $("ses-cmds").textContent = [
    "# Linux / macOS",
    "cat " + s.session.sessions + "/latest/session.md",
    "tail -n 50 " + s.session.sessions + "/latest/logcat.txt",
    "",
    "# Windows PowerShell",
    "Get-Content $env:USERPROFILE\\QDisplay\\sessions\\$(Get-Content $env:USERPROFILE\\QDisplay\\sessions\\latest.txt)\\session.md",
    "",
    "# Any OS",
    "python3 companion/app/qdisplay_companion.py --summary",
  ].join("\n");
  if (!$("apk-folder").value) $("apk-folder").value = s.apk_folder;
  if (!$("adb-path").value && s.adb.path) $("adb-path").placeholder = s.adb.path;
  if (document.activeElement !== $("lc-all")) $("lc-all").checked = s.logcat.all;
  $("live-toggle").checked = s.live_enabled;
}

function renderTL(s) {
  const t = s.teamlink;
  const auth = $("tl-auth");
  if (!s.gh && $("tl-mode").value === "gist") { auth.hidden = false; auth.className = "msg warn"; auth.textContent = "Gist sharing needs the GitHub CLI logged in ('gh auth login') or a GITHUB_TOKEN with gist scope. Or choose 'Local folder only'."; }
  else auth.hidden = true;
  $("tl-start").disabled = t.running; $("tl-stop").disabled = !t.running || t.stopping;
  $("tl-del").disabled = !t.gist_id;
  kv($("tl-kv"), [["State", t.running ? (t.stopping ? "stopping…" : "sharing") : "not sharing"], ["Mode", t.mode], ["Uploads", t.ticks], ["Local copy", t.out_dir], ["Last error", t.error]]);
  $("tl-url-wrap").hidden = !t.gist_url; if (t.gist_url) $("tl-url").value = t.gist_url;
  const m = $("tl-msgs"); m.hidden = !(t.messages && t.messages.length); m.textContent = (t.messages || []).join("\n");
}

async function pollState() {
  try { render(await get("/api/state")); } catch (e) { setChip("chip-adb", "companion offline", "bad"); }
}

/* ---------- device ---------- */
$("adb-set").onclick = async () => say(await post("/api/adb", { path: $("adb-path").value }), "adb updated");
$("dev-refresh").onclick = async () => { say(await get("/api/devices"), "Refreshed"); pollState(); };
$("w-ip").onclick = async () => { const r = await get("/api/wifi/ip"); if (r.ok && r.ip) { $("w-ip-out").textContent = r.ip; $("w-addr").value = r.ip; } else say(r, "Could not read an IP (is Wi-Fi on?)"); };
$("w-tcpip").onclick = async () => showOut("w-out", say(await post("/api/wifi/tcpip", { port: 5555 }), "Wi-Fi mode requested"));
$("w-connect").onclick = async () => { showOut("w-out", say(await post("/api/wifi/connect", { addr: $("w-addr").value }), "Connected")); pollState(); };
$("w-disc").onclick = async () => { let a = $("w-addr").value; if (a && !a.includes(":")) a += ":5555"; showOut("w-out", say(await post("/api/wifi/disconnect", { addr: a }), "Disconnected")); pollState(); };
$("p-go").onclick = async () => showOut("w-out", say(await post("/api/wifi/pair", { addr: $("p-addr").value, code: $("p-code").value }), "Paired"));

/* ---------- install ---------- */
async function listApks() {
  const r = await get("/api/apks?folder=" + encodeURIComponent($("apk-folder").value || ""));
  if (!r.ok) return say(r);
  $("apk-folder").value = r.folder; selectedApk = null;
  fill($("apk-items"), ...(r.apks.length ? r.apks.map((a, i) => el("li", {},
    el("input", { type: "radio", name: "apk", id: "apk" + i, ...(i === 0 ? { checked: "" } : {}), onchange: () => { selectedApk = a.path; } }),
    el("label", { for: "apk" + i, text: a.name + "  ·  " + (a.size / 1048576).toFixed(1) + " MB  ·  " + a.mtime })))
    : [el("li", { class: "muted", text: r.exists ? "No .apk files here." : "Folder not found." })]));
  if (r.apks.length) selectedApk = r.apks[0].path;
}
$("apk-list").onclick = listApks;
$("apk-latest").onclick = async () => { showOut("inst-out", say(await post("/api/install", { latest_in: $("apk-folder").value }), "Installed")); pollState(); };
$("apk-selected").onclick = async () => { if (!selectedApk) return toast("Pick an APK from the list", true); showOut("inst-out", say(await post("/api/install", { path: selectedApk }), "Installed")); pollState(); };
$("apk-upload").onclick = async () => {
  const f = $("apk-file").files[0]; if (!f) return toast("Choose an .apk file first", true);
  toast("Uploading and installing " + f.name + "…");
  const r = await fetch("/api/install_upload", { method: "POST", headers: { "X-QD-Token": TOKEN, "X-Filename": f.name }, body: f });
  const j = await r.json(); showOut("inst-out", say(j, "Installed")); pollState();
};
$("b-launch").onclick = async () => { showOut("inst-out", say(await post("/api/launch"), "Launched")); };
$("b-monitor").onclick = async () => { showOut("inst-out", say(await post("/api/monitor"), "Monitor mode requested")); };
$("b-stop").onclick = async () => { say(await post("/api/force_stop"), "Stopped"); };
$("b-clear").onclick = async () => {
  if (await confirmDialog("Clear QDisplay data?", "This erases QDisplay's settings and favorites on the headset. The app stays installed.", "Clear data"))
    showOut("inst-out", say(await post("/api/cleardata", { confirm: "clear data io.github.zombi3slayz.qdisplay" }), "Data cleared"));
};
$("b-uninstall").onclick = async () => {
  if (await confirmDialog("Uninstall QDisplay?", "This removes io.github.zombi3slayz.qdisplay and its data from the headset. You can reinstall it from the Install panel.", "Uninstall")) {
    showOut("inst-out", say(await post("/api/uninstall", { confirm: "uninstall io.github.zombi3slayz.qdisplay" }), "Uninstalled")); pollState();
  }
};

/* ---------- live ---------- */
$("live-toggle").onchange = async (e) => say(await post("/api/live/toggle", { enabled: e.target.checked }), e.target.checked ? "Live polling on" : "Live polling off");
$("live-snap").onclick = async () => { say(await post("/api/live/snapshot"), "Snapshot requested"); pollLive(); };
async function pollLive() {
  const r = await get("/api/live");
  const m = $("live-msg");
  if (!r.ok) return;
  if (!r.selected) { m.hidden = false; m.className = "msg warn"; m.textContent = "No headset selected."; }
  else if (r.error) { m.hidden = false; m.className = "msg warn"; m.textContent = r.error; }
  else if (r.stale) { m.hidden = false; m.className = "msg warn"; m.textContent = "Status is stale (" + (r.age_s === null ? "?" : Math.round(r.age_s)) + " s old). Is QDisplay open with Team link on?"; }
  else m.hidden = true;
  const st = r.status || {}, inp = st.input || {}, dev = st.device;
  const gp = (st.connected_gamepads || []).map((g) => (g && g.name) || String(g)).join(", ");
  kv($("live-kv"), [["Screen", st.screen], ["Focused element", st.focused_element], ["Active input", inp.active_source], ["Gamepads", gp || "(none)"],
    ["Theme", st.theme], ["App version", st.app_version], ["Device", dev && typeof dev === "object" ? dev.model : dev], ["Headset time", st.ts], ["Polled (UTC)", r.polled_utc]]);
  const errs = st.errors || [];
  fill($("live-errors"), ...(errs.length ? errs.map((e) => el("li", { class: "msg " + (e && e.level === "warn" ? "warn" : "danger"), text: e && typeof e === "object" ? (e.ts || "") + " " + (e.level || "error") + ": " + (e.message || JSON.stringify(e)) : String(e) })) : [el("li", { class: "muted", text: "(none)" })]));
  $("live-crash").textContent = (r.crash || "").trim() || "(none)";
  const rows = (st.last_inputs || []).slice().reverse();
  fill($("inputs-body"), ...(rows.length ? rows.map((x) => el("tr", {}, ...[x.ts, x.source, x.device_name, x.keycode_or_gesture, x.action].map((v) => el("td", { text: v === undefined ? "" : String(v) }))))
    : [el("tr", {}, el("td", { colspan: "5", class: "muted", text: "No inputs yet. Press a button or pinch in the headset." }))]));
}
$("lc-all").onchange = async (e) => { lcSeq = 0; lcLines = []; $("lc-out").textContent = ""; say(await post("/api/logcat/mode", { all: e.target.checked, enabled: true }), e.target.checked ? "Showing all tags" : "Filtered: QDisplay, Input, InputDevice"); };
$("lc-clear").onclick = async () => { lcLines = []; $("lc-out").textContent = ""; await post("/api/logcat/clear"); };
$("lc-filter").oninput = drawLog;
function drawLog() {
  const f = $("lc-filter").value.toLowerCase();
  const out = $("lc-out"), stick = out.scrollTop + out.clientHeight >= out.scrollHeight - 30;
  out.textContent = (f ? lcLines.filter((l) => l.toLowerCase().includes(f)) : lcLines).join("\n");
  if (stick) out.scrollTop = out.scrollHeight;
}
async function pollLog() {
  if ($("lc-pause").checked) return;
  const r = await get("/api/logcat?since=" + lcSeq);
  if (!r.ok) return;
  $("lc-mode").textContent = r.all ? "all tags" : "QDisplay + Input + InputDevice";
  if (r.seq < lcSeq) { lcLines = []; }
  lcSeq = r.seq;
  if (r.lines.length) { lcLines.push(...r.lines.map((x) => x[1])); if (lcLines.length > 1500) lcLines = lcLines.slice(-1500); drawLog(); }
}

/* ---------- screen ---------- */
let shotUtc = null;
function refreshShot(fresh) {
  if (!S || !S.screenshot.utc) { $("s-img").hidden = true; $("s-none").hidden = false; if (!fresh) return; }
  const img = $("s-img");
  img.onload = () => { img.hidden = false; $("s-none").hidden = true; img.classList.toggle("tiny", img.naturalWidth < 200); };
  img.onerror = () => { img.hidden = true; $("s-none").hidden = false; };
  img.src = "/api/screenshot?t=" + encodeURIComponent(TOKEN) + (fresh ? "&fresh=1" : "") + "&_=" + Date.now();
  if (S && S.screenshot.utc) $("s-info").textContent = S.screenshot.w + "×" + S.screenshot.h + " · " + S.screenshot.utc;
}
$("s-now").onclick = async () => { const r = await post("/api/screen/capture"); say(r, "Captured"); await pollState(); refreshShot(true); };
$("s-scrcpy").onclick = async () => say(await post("/api/scrcpy"), "scrcpy started");
$("s-scrcpy-stop").onclick = async () => say(await post("/api/scrcpy", { stop: true }), "scrcpy stopped");

/* ---------- team link ---------- */
$("tl-mode").onchange = () => S && renderTL(S);
$("tl-start").onclick = async () => say(await post("/api/teamlink/start", { mode: $("tl-mode").value, interval: Number($("tl-int").value), screens: $("tl-shots").checked }), "Sharing started");
$("tl-stop").onclick = async () => say(await post("/api/teamlink/stop"), "Stopping…");
$("tl-copy").onclick = async () => { const v = $("tl-url").value; try { await navigator.clipboard.writeText(v); toast("Copied"); } catch (e) { $("tl-url").select(); toast("Press Ctrl+C to copy"); } };
$("tl-del").onclick = async () => {
  const id = S && S.teamlink.gist_id; if (!id) return;
  if (await confirmDialog("Delete the gist?", "This permanently deletes the shared session gist on GitHub (needs the gh CLI).", "Delete gist"))
    say(await post("/api/teamlink/delete", { gist_id: id, confirm: "delete gist " + id }), "Gist deleted");
};

/* ---------- session files ---------- */
async function loadFile() {
  const name = $("f-name").value;
  const r = await fetch("/api/file?name=" + encodeURIComponent(name) + "&tail=300&t=" + encodeURIComponent(TOKEN));
  const out = $("f-out"); const stick = out.scrollTop + out.clientHeight >= out.scrollHeight - 30;
  out.textContent = r.ok ? (name === "session.md" ? await (await fetch("/api/session?t=" + encodeURIComponent(TOKEN))).text() : await r.text()) : "Could not load " + name;
  if (stick && name !== "session.md") out.scrollTop = out.scrollHeight;
}
$("f-load").onclick = loadFile; $("f-name").onchange = loadFile;

/* ---------- loops ---------- */
pollState(); setInterval(pollState, 2000);
setInterval(() => { if (activeTab === "live") { pollLive(); pollLog(); } }, 1200);
setInterval(() => { if (activeTab === "screen" && $("s-auto").checked) refreshShot(false); }, 3000);
setInterval(() => { if (activeTab === "session" && $("f-auto").checked) loadFile(); }, 2500);
