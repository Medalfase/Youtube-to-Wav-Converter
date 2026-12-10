/* CueReady web client. No framework, no external requests. */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const LS = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full or blocked */ } },
};

const state = {
  catalog: null,
  preset: LS.get("cueready.preset", "qlab"),
  files: [],
  jobs: new Map(),          // id -> { data, el }
  polling: false,
  health: null,
};

const FORMAT_LABEL = { wav: "WAV", aiff: "AIFF", flac: "FLAC", mp3: "MP3", m4a: "M4A (AAC)", original: "Original (no re-encode)" };
const MIME = { wav: "audio/wav", mp3: "audio/mpeg", flac: "audio/flac", m4a: "audio/mp4", aiff: "audio/aiff", opus: 'audio/ogg; codecs="opus"', ogg: "audio/ogg" };

// --------------------------------------------------------------------------- API
async function api(path, opts = {}) {
  const res = await fetch(path, { credentials: "same-origin", ...opts });
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) {
    const err = new Error((body && body.error) || `Request failed (${res.status})`);
    err.status = res.status; err.body = body;
    throw err;
  }
  return body;
}

// --------------------------------------------------------------------------- formatting
const fmtKhz = (r) => (r ? `${(r / 1000).toLocaleString(undefined, { maximumFractionDigits: 1 })} kHz` : "—");
const fmtBits = (b) => (b === "32f" ? "32-bit float" : b ? `${b}-bit` : null);
function fmtDur(s) {
  if (!s && s !== 0) return "—";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}
function fmtSize(n) {
  if (!n) return "—";
  const u = ["B", "KB", "MB", "GB"]; let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i >= 2 ? 1 : 0)} ${u[i]}`;
}
const fmtCh = (c) => (c === 1 ? "Mono" : c === 2 ? "Stereo" : c ? `${c} ch` : "—");
function hostOf(url) { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; } }

// --------------------------------------------------------------------------- presets & options
function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}

function renderPresets() {
  const box = $("#presets");
  const legend = box.querySelector("legend");
  box.replaceChildren(legend);
  const custom = el("input", { type: "radio", name: "preset", value: "custom", id: "preset-custom", class: "sr-only", tabindex: "-1" });
  custom.checked = state.preset === "custom";
  box.append(custom);
  const entries = Object.entries(state.catalog.presets);
  for (const [key, p] of entries) {
    const input = el("input", { type: "radio", name: "preset", value: key, id: `preset-${key}` });
    input.checked = key === state.preset;
    input.addEventListener("change", () => selectPreset(key));
    const short = p.description.replace("Keeps the source codec and quality (no re-encode)", "Source as-is");
    box.append(el("label", { class: "preset", for: `preset-${key}` }, input,
      el("span", {}, el("b", { text: p.label }), el("small", { text: short }))));
  }
}

function fillSelect(sel, items, current) {
  sel.replaceChildren(...items.map(([value, label]) => {
    const o = el("option", { value, text: label });
    if (String(value) === String(current ?? "")) o.selected = true;
    return o;
  }));
}

function currentOptions() {
  return {
    format: $("#optFormat").value,
    sample_rate: $("#optRate").value || null,
    bit_depth: $("#optDepth").value || null,
    channels: $("#optChannels").value,
    bitrate_kbps: $("#optBitrate").value || null,
  };
}

function applyOptionsToForm(o) {
  const c = state.catalog;
  fillSelect($("#optFormat"), c.formats.map((f) => [f, FORMAT_LABEL[f]]), o.format);
  syncDependentFields(o);
}

function syncDependentFields(o) {
  const c = state.catalog;
  const fmt = o.format;
  const lossless = c.lossless_depths[fmt];
  const maxRate = c.lossy_max_rate[fmt];
  const original = fmt === "original";
  const rates = [["", "Same as source"], ...c.sample_rates.filter((r) => !maxRate || r <= maxRate).map((r) => [r, fmtKhz(r)])];
  fillSelect($("#optRate"), rates, o.sample_rate ?? "");
  fillSelect($("#optDepth"), [["", "Match source"], ...(lossless || []).map((b) => [b, fmtBits(b)])], o.bit_depth ?? "");
  fillSelect($("#optChannels"), [["original", "Same as source"], ["stereo", "Stereo"], ["mono", "Mono"]], o.channels);
  const rateList = fmt === "mp3" ? c.mp3_bitrates : c.aac_bitrates;
  fillSelect($("#optBitrate"), rateList.map((b) => [b, `${b} kbps`]), o.bitrate_kbps ?? (fmt === "mp3" ? 320 : 256));
  $("#optRate").disabled = original; $("#optChannels").disabled = original;
  $("#optDepth").disabled = !lossless; $("#depthField").classList.toggle("off", !lossless);
  $("#optBitrate").disabled = !maxRate; $("#bitrateField").classList.toggle("off", !maxRate);
  $("#customHint").textContent = original
    ? "Original copies the source audio stream without re-encoding: the best fidelity, in the source's own format."
    : lossless
      ? "Higher sample rates or bit depths than the source add no detail; they only match your session settings."
      : `${fmt.toUpperCase()} is lossy. For QLab or Pro Tools, WAV or AIFF is recommended.`;
}

function selectPreset(key) {
  state.preset = key;
  LS.set("cueready.preset", key);
  if (key !== "custom") applyOptionsToForm(state.catalog.presets[key].options);
}

function onCustomChange(ev) {
  const o = currentOptions();
  if (ev.target.id === "optFormat") {
    // Reset fields that don't apply to the new format.
    o.bit_depth = state.catalog.lossless_depths[o.format] ? "24" : null;
    o.bitrate_kbps = null;
    if (o.format === "original") { o.sample_rate = null; o.channels = "original"; }
  }
  syncDependentFields(o);
  state.preset = "custom";
  LS.set("cueready.custom", currentOptions());
  LS.set("cueready.preset", "custom");
  document.querySelectorAll('input[name="preset"]').forEach((i) => { i.checked = i.value === "custom"; });
}

function requestBody() {
  if (state.preset !== "custom") return { preset: state.preset };
  const o = currentOptions();
  if (o.format === "original") return { options: { format: "original", channels: "original" } };
  if (!state.catalog.lossless_depths[o.format]) o.bit_depth = null; else o.bitrate_kbps = null;
  return { options: o };
}

// --------------------------------------------------------------------------- composer
const urlInput = () => $("#urlInput");
function urls() {
  return urlInput().value.split(/[\s,]+/).map((s) => s.trim()).filter((s) => /^https?:\/\//i.test(s));
}

function refreshComposer() {
  const u = urls();
  const hasText = urlInput().value.trim().length > 0;
  $("#consentRow").classList.toggle("hidden", !hasText);
  const n = u.length + state.files.length;
  const btn = $("#convertBtn");
  btn.textContent = n > 1 ? `Convert ${n} items` : "Convert";
  btn.disabled = n === 0 || (u.length > 0 && !$("#consent").checked);
  $("#formError").classList.add("hidden");
  // Auto-grow the text area.
  const ta = urlInput();
  ta.style.height = "auto";
  ta.style.height = `${Math.min(ta.scrollHeight, 180)}px`;
  renderFiles();
}

function renderFiles() {
  const list = $("#fileList");
  list.replaceChildren(...state.files.map((f, i) => {
    const rm = el("button", { type: "button", "aria-label": `Remove ${f.name}`, text: "✕" });
    rm.addEventListener("click", () => { state.files.splice(i, 1); refreshComposer(); });
    return el("li", {}, el("span", { text: `${f.name} · ${fmtSize(f.size)}` }), rm);
  }));
}

function addFiles(fileList) {
  for (const f of fileList) state.files.push(f);
  refreshComposer();
}

function showFormError(msg) {
  const e = $("#formError");
  e.textContent = msg;
  e.classList.remove("hidden");
}

async function convert() {
  const btn = $("#convertBtn");
  if (btn.disabled) return;
  const u = urls();
  const files = state.files.splice(0);
  const body = requestBody();
  btn.disabled = true;
  try {
    if (u.length) {
      LS.set("cueready.consent", true);
      const res = await api("/api/jobs/url", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ urls: u, authorized: $("#consent").checked, ...body }),
      });
      res.jobs.forEach(addJob);
      urlInput().value = "";
    }
    for (const f of files) uploadFile(f, body);
  } catch (err) {
    state.files.unshift(...files);
    showFormError(err.message);
  } finally {
    refreshComposer();
  }
}

function uploadFile(file, body) {
  // Show a card immediately; the server job replaces it after the upload.
  const tempId = `up-${Math.random().toString(36).slice(2)}`;
  addJob({ id: tempId, status: "uploading", progress: 0, title: file.name, kind: "upload", original_name: file.name, notes: [] });
  const params = new URLSearchParams({ filename: file.name });
  if (body.preset) params.set("preset", body.preset);
  if (body.options) params.set("options", JSON.stringify(body.options));
  const xhr = new XMLHttpRequest();
  xhr.open("POST", `/api/jobs/upload?${params}`);
  xhr.setRequestHeader("Content-Type", "application/octet-stream");
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) updateJob({ ...state.jobs.get(tempId).data, progress: e.loaded / e.total, detail: `${fmtSize(e.loaded)} of ${fmtSize(e.total)}` });
  };
  xhr.onload = () => {
    let res = null;
    try { res = JSON.parse(xhr.responseText); } catch { /* ignore */ }
    if (xhr.status === 200 && res) {
      replaceJob(tempId, res.jobs[0]);
    } else {
      updateJob({ ...state.jobs.get(tempId).data, status: "error", error: (res && res.error) || `Upload failed (${xhr.status})` });
    }
  };
  xhr.onerror = () => updateJob({ ...state.jobs.get(tempId).data, status: "error", error: "Upload failed: can't reach CueReady." });
  state.jobs.get(tempId).xhr = xhr;
  xhr.send(file);
}

// --------------------------------------------------------------------------- job cards
function addJob(data) {
  const node = $("#jobTpl").content.firstElementChild.cloneNode(true);
  const entry = { data, el: node };
  state.jobs.set(data.id, entry);
  $("#jobs").prepend(node);
  node.querySelector(".cancel").addEventListener("click", () => cancelJob(entry.data.id));
  node.querySelector(".another").addEventListener("click", convertAnother);
  node.querySelector(".again-btn").addEventListener("click", () => convertAgain(entry.data.id, node.querySelector(".again-select").value));
  updateJob(data);
  startPolling();
}

function replaceJob(oldId, data) {
  const entry = state.jobs.get(oldId);
  state.jobs.delete(oldId);
  entry.data = data;
  state.jobs.set(data.id, entry);
  updateJob(data);
  startPolling();
}

const PHASE = { queued: "Waiting…", uploading: "Uploading", downloading: "Retrieving", analyzing: "Reading source…", converting: "Converting", cancelled: "Cancelled" };

function presetLabel(d) {
  if (d.preset && state.catalog.presets[d.preset]) return state.catalog.presets[d.preset].label;
  const o = d.options || {};
  if (o.format === "original") return "Original";
  return [o.format && o.format.toUpperCase(), o.sample_rate && fmtKhz(o.sample_rate), fmtBits(o.bit_depth)].filter(Boolean).join(" · ") || "Custom";
}

function updateJob(d) {
  const entry = state.jobs.get(d.id);
  if (!entry) return;
  const prev = entry.data;
  entry.data = d;
  const n = entry.el;
  n.className = `job ${d.status}`;
  n.querySelector(".title").textContent = d.title || d.original_name || hostOf(d.source_url || "") || "Untitled";
  const src = d.source_url ? hostOf(d.source_url) : d.original_name ? `Upload · ${d.original_name}` : "Upload";
  n.querySelector(".meta").textContent = [d.artist, src, presetLabel(d)].filter(Boolean).join(" · ");

  const img = n.querySelector(".art img");
  const art = d.artwork_url || d.thumbnail;
  if (art && img.dataset.src !== art) {
    img.dataset.src = art;
    img.referrerPolicy = "no-referrer";
    img.onload = () => { img.hidden = false; };
    img.onerror = () => { img.hidden = true; };
    img.src = art;
  }

  const pct = Math.round((d.progress || 0) * 100);
  const bar = n.querySelector(".progress");
  bar.setAttribute("aria-valuenow", String(pct));
  n.querySelector(".bar").style.width = `${pct}%`;
  const indeterminate = d.status === "analyzing" || d.status === "queued" || (d.status === "downloading" && !d.progress);
  n.classList.toggle("indeterminate", indeterminate);
  const phase = n.querySelector(".phase");
  if (d.status === "error") phase.textContent = d.error || "Something went wrong.";
  else phase.textContent = [PHASE[d.status] || d.status, indeterminate ? null : `${pct}%`, d.detail].filter(Boolean).join(" · ");
  n.querySelector(".cancel").title = ["done", "error", "cancelled"].includes(d.status) ? "Remove" : "Cancel";

  if (d.status === "done" && (!prev || prev.status !== "done" || !n.dataset.rendered)) renderResult(n, d);
  if (d.status === "done" || d.status === "error") recordHistory(d);
}

function renderResult(n, d) {
  n.dataset.rendered = "1";
  const box = n.querySelector(".result");
  box.hidden = false;
  const o = d.output || {};
  const ext = (d.filename || "").split(".").pop().toLowerCase();
  const audioEl = box.querySelector("audio");
  const playable = audioEl.canPlayType(MIME[ext] || "") !== "";
  audioEl.src = playable ? `/api/jobs/${d.id}/audio` : `/api/jobs/${d.id}/preview`;

  const specs = [
    ["Format", ext.toUpperCase()],
    ["Sample rate", fmtKhz(o.sample_rate)],
    ["Bit depth", fmtBits(o.bit_depth) || (o.lossy && o.bit_rate ? `${Math.round(o.bit_rate / 1000)} kbps` : "—")],
    ["Channels", fmtCh(o.channels)],
    ["Duration", fmtDur(o.duration)],
    ["Size", fmtSize(o.size)],
  ];
  box.querySelector(".specs").replaceChildren(...specs.map(([k, v]) => el("div", {}, el("dt", { text: k }), el("dd", { text: v }))));
  const s = d.source || {};
  box.querySelector(".source-line").textContent = s.codec
    ? `Source: ${s.codec.toUpperCase()}${s.lossy && s.bit_rate ? ` ~${Math.round(s.bit_rate / 1000)} kbps` : ""} · ${fmtKhz(s.sample_rate)} · ${fmtBits(s.bits) || (s.lossy ? "lossy" : "?")} · ${fmtCh(s.channels)}`
    : "";
  box.querySelector(".notes").replaceChildren(...(d.notes || []).map((t) => el("li", { text: t })));
  const a = box.querySelector(".download");
  a.href = d.download_url;
  a.setAttribute("download", d.filename || "");
  a.textContent = `Download ${ext.toUpperCase()}`;
  a.title = d.filename || "";
  const sel = box.querySelector(".again-select");
  fillSelect(sel, Object.entries(state.catalog.presets).filter(([k]) => k !== d.preset).map(([k, p]) => [k, p.label]), "");
  box.querySelector(".again").hidden = !d.can_reconvert;
}

async function cancelJob(id) {
  const entry = state.jobs.get(id);
  if (!entry) return;
  const d = entry.data;
  if (entry.xhr && d.status === "uploading") entry.xhr.abort();
  if (["done", "error", "cancelled"].includes(d.status) || id.startsWith("up-")) {
    entry.el.remove();
    state.jobs.delete(id);
    return;
  }
  try { updateJob(await api(`/api/jobs/${id}/cancel`, { method: "POST" })); } catch { /* already gone */ }
}

async function convertAgain(id, preset) {
  if (!preset) return;
  try {
    const res = await api(`/api/jobs/${id}/reconvert`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preset }),
    });
    res.jobs.forEach(addJob);
    window.scrollTo({ top: $("#jobs").offsetTop - 20, behavior: "smooth" });
  } catch (err) { alert(err.message); }
}

function convertAnother() {
  urlInput().value = "";
  state.files = [];
  refreshComposer();
  window.scrollTo({ top: 0, behavior: "smooth" });
  urlInput().focus();
}

// --------------------------------------------------------------------------- polling
function startPolling() {
  if (state.polling) return;
  state.polling = true;
  const tick = async () => {
    const active = [...state.jobs.values()].filter((e) => ["queued", "downloading", "analyzing", "converting"].includes(e.data.status));
    if (!active.length && ![...state.jobs.values()].some((e) => e.data.status === "uploading")) { state.polling = false; return; }
    await Promise.all(active.map(async (e) => {
      try { updateJob(await api(`/api/jobs/${e.data.id}`)); }
      catch (err) { if (err.status === 404) updateJob({ ...e.data, status: "error", error: "This conversion is no longer on the server." }); }
    }));
    setTimeout(tick, 400);
  };
  setTimeout(tick, 300);
}

// --------------------------------------------------------------------------- history
function recordHistory(d) {
  const list = LS.get("cueready.history", []);
  if (list.some((h) => h.id === d.id)) return;
  list.unshift({
    id: d.id, title: d.filename || d.title || d.original_name, source_url: d.source_url || null,
    preset: presetLabel(d), status: d.status, at: Date.now(), error: d.error || null,
    spec: d.output ? [fmtKhz(d.output.sample_rate), fmtBits(d.output.bit_depth), fmtCh(d.output.channels), fmtSize(d.output.size)].filter(Boolean).join(" · ") : null,
  });
  LS.set("cueready.history", list.slice(0, 200));
}

async function openHistory() {
  const ul = $("#historyList");
  const list = LS.get("cueready.history", []);
  let live = new Set();
  try { live = new Set((await api("/api/jobs")).jobs.filter((j) => j.status === "done").map((j) => j.id)); } catch { /* offline */ }
  if (!list.length) ul.replaceChildren(el("li", { class: "empty", text: "Nothing converted yet." }));
  else ul.replaceChildren(...list.map((h) => {
    const when = new Date(h.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    const main = el("div", { class: "h-main" }, el("div", { class: "h-title", text: h.title || "Untitled" }),
      el("div", { class: "h-sub", text: [h.preset, h.spec, h.status === "error" ? "failed" : null, when].filter(Boolean).join(" · ") }));
    const li = el("li", {}, main);
    if (live.has(h.id)) li.append(el("a", { href: `/api/jobs/${h.id}/download`, download: h.title || "", text: "Download" }));
    else if (h.source_url) {
      const again = el("button", { type: "button", class: "ghost small", text: "Again" });
      again.addEventListener("click", () => { urlInput().value = h.source_url; $("#historyDlg").close(); refreshComposer(); urlInput().focus(); });
      li.append(again);
    } else li.append(el("span", { class: "h-sub", text: "expired" }));
    return li;
  }));
  $("#historyDlg").showModal();
}

// --------------------------------------------------------------------------- status
async function loadHealth() {
  const dot = $("#statusDot");
  try {
    const h = await api("/api/health");
    state.health = h;
    const ytOk = h.yt_dlp && h.js_runtime;
    dot.className = `dot ${h.ffmpeg.available ? (ytOk ? "ok" : "warn") : "err"}`;
    $("#banner").classList.add("hidden");
  } catch (err) {
    dot.className = "dot err";
    banner(err.status === 401 ? err.message : "Can't reach CueReady. Is it running on your Mac?");
  }
}

function banner(msg) { const b = $("#banner"); b.textContent = msg; b.classList.remove("hidden"); }

function openStatus() {
  const h = state.health;
  const rows = h ? [
    ["CueReady", h.version],
    ["FFmpeg", h.ffmpeg.available ? h.ffmpeg.version : "missing — brew install ffmpeg"],
    ["Resampler", h.ffmpeg.soxr ? "SoX (high quality)" : "FFmpeg built-in"],
    ["Link support", h.yt_dlp ? `yt-dlp ${h.yt_dlp}` : "off — pip install 'yt-dlp[default]'"],
    ["JS runtime", h.js_runtime || "missing — YouTube needs Deno: brew install deno"],
    ["Network", h.lan ? "Local network (token protected)" : "This computer only"],
    ["Limits", `${h.limits.max_upload_mb} MB · ${h.limits.max_duration_min} min · files kept ${h.limits.ttl_hours} h`],
  ] : [["Status", "Not connected"]];
  $("#statusList").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })]));
  $("#statusDlg").showModal();
}

// --------------------------------------------------------------------------- boot
async function boot() {
  const input = urlInput();
  input.addEventListener("input", refreshComposer);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); convert(); }
  });
  $("#consent").checked = LS.get("cueready.consent", false);
  $("#consent").addEventListener("change", refreshComposer);
  $("#convertBtn").addEventListener("click", convert);
  $("#fileInput").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  const paste = $("#pasteBtn");
  if (navigator.clipboard && navigator.clipboard.readText) {
    paste.addEventListener("click", async () => {
      try { input.value = (await navigator.clipboard.readText()).trim(); refreshComposer(); input.focus(); }
      catch { input.focus(); }
    });
  } else paste.hidden = true;

  // Drag and drop anywhere on the page.
  const zone = $("#dropZone");
  let depth = 0;
  window.addEventListener("dragenter", (e) => { if (e.dataTransfer?.types?.includes("Files")) { depth++; zone.classList.add("drag"); } });
  window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) zone.classList.remove("drag"); });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => {
    e.preventDefault(); depth = 0; zone.classList.remove("drag");
    if (e.dataTransfer?.files?.length) addFiles(e.dataTransfer.files);
    else { const t = e.dataTransfer?.getData("text/uri-list") || e.dataTransfer?.getData("text/plain"); if (t) { input.value = t; refreshComposer(); } }
  });
  // Paste anywhere puts links in the box.
  document.addEventListener("paste", (e) => {
    if (document.activeElement === input) return;
    if (e.clipboardData?.files?.length) { addFiles(e.clipboardData.files); return; }
    const t = e.clipboardData?.getData("text"); if (t) { input.value = t.trim(); refreshComposer(); input.focus(); }
  });

  $("#historyBtn").addEventListener("click", openHistory);
  $("#statusBtn").addEventListener("click", openStatus);
  $("#clearHistory").addEventListener("click", () => { LS.set("cueready.history", []); openHistory(); });
  document.querySelectorAll("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
  ["optFormat", "optRate", "optDepth", "optChannels", "optBitrate"].forEach((id) => $(`#${id}`).addEventListener("change", onCustomChange));

  try {
    state.catalog = await api("/api/presets");
  } catch (err) {
    banner(err.status === 401 ? err.message : "Can't reach CueReady. Is it running on your Mac?");
    return;
  }
  if (state.preset !== "custom" && !state.catalog.presets[state.preset]) state.preset = state.catalog.default_preset;
  renderPresets();
  if (state.preset === "custom") applyOptionsToForm(LS.get("cueready.custom", state.catalog.presets.qlab.options));
  else applyOptionsToForm(state.catalog.presets[state.preset].options);
  refreshComposer();
  loadHealth();

  // Re-attach jobs still on the server (e.g. after reloading the page).
  try {
    const { jobs } = await api("/api/jobs");
    jobs.reverse().forEach(addJob);
  } catch { /* ignore */ }

  // Shared to the app (PWA share target) or opened with ?url=
  const shared = new URLSearchParams(location.search).get("url") || new URLSearchParams(location.search).get("text");
  if (shared) { input.value = shared; history.replaceState(null, "", "/"); refreshComposer(); }

  if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
}

document.addEventListener("DOMContentLoaded", boot);
