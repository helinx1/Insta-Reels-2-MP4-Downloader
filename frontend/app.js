const ACTIVE = new Set(["queued", "working", "converting"]);

const CHIP_LABEL = {
  queued: "Queued",
  working: "Fetching",
  converting: "Converting",
  ready: "Ready",
  error: "Failed",
  cancelled: "Stopped",
};

function chipLabel(status) {
  return CHIP_LABEL[status] || status;
}

// Placeholder for a job that has no poster frame yet.
const PLAY_ICON = `<svg viewBox="0 0 24 24" width="30" height="30" fill="none" aria-hidden="true">
  <path d="M9 6.2v11.6L19 12z" fill="currentColor"/>
  <rect x="3.2" y="3.2" width="17.6" height="17.6" stroke="currentColor" stroke-width="1.4"/>
</svg>`;

const el = {
  form: document.getElementById("form"),
  url: document.getElementById("url"),
  go: document.getElementById("go"),
  formStatus: document.getElementById("formStatus"),
  formats: Array.from(document.querySelectorAll('input[name="format"]')),
  outputs: Array.from(document.querySelectorAll("[data-output]")),
  modeNote: document.getElementById("modeNote"),
  openSettings: document.getElementById("openSettings"),
  closeSettings: document.getElementById("closeSettings"),
  jobs: document.getElementById("jobs"),
  empty: document.getElementById("empty"),
  toast: document.getElementById("toast"),
  settings: document.getElementById("settings"),
  browser: document.getElementById("browser"),
  impersonate: document.getElementById("impersonate"),
  cookies: document.getElementById("cookies"),
  saveSettings: document.getElementById("saveSettings"),
  saveCookies: document.getElementById("saveCookies"),
  clearCookies: document.getElementById("clearCookies"),
  settingsStatus: document.getElementById("settingsStatus"),
  tools: document.getElementById("tools"),
  fineprint: document.getElementById("fineprint"),
  pasteBtn: document.getElementById("pasteBtn"),
  preview: document.getElementById("preview"),
  previewThumb: document.getElementById("previewThumb"),
  previewTitle: document.getElementById("previewTitle"),
  previewMeta: document.getElementById("previewMeta"),
};

const state = { jobs: [], timer: null, ticking: false, mode: "jobs", format: "mp4" };

function formatLabel(value) {
  return value === "mp3" ? "MP3" : "MP4";
}

function setFormat(value) {
  state.format = value === "mp3" ? "mp3" : "mp4";
  for (const input of el.formats) input.checked = input.value === state.format;
  for (const panel of el.outputs) panel.hidden = panel.dataset.output !== state.format;
  if (!el.go.disabled) el.go.textContent = `Convert to ${formatLabel(state.format)}`;
}

/* ---------- helpers ---------- */
function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}

function fmtSize(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value < 10 && unit > 0 ? 1 : 0)} ${units[unit]}`;
}

function fmtDuration(seconds) {
  if (!seconds) return "";
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = String(total % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

function fmtSpeed(bytesPerSec) {
  if (!bytesPerSec) return "";
  const units = ["B/s", "KB/s", "MB/s", "GB/s"];
  let value = bytesPerSec;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value < 10 && unit > 0 ? 1 : 0)} ${units[unit]}`;
}

function fmtEta(seconds) {
  if (!seconds || seconds < 1) return "";
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = String(total % 60).padStart(2, "0");
  return mins > 0 ? `${mins}:${secs}` : `${secs}s`;
}

function apiKey() {
  try { return sessionStorage.getItem("apiKey") || ""; } catch (_) { return ""; }
}

async function api(path, options) {
  const headers = { "Content-Type": "application/json", ...(options && options.headers ? options.headers : {}) };
  const key = apiKey();
  if (key) headers["X-API-Key"] = key;
  const res = await fetch(path, { ...options, headers });
  let data = {};
  try {
    data = await res.json();
  } catch (_) {
    data = {};
  }
  if (res.status === 401) {
    const entered = window.prompt("This server requires an API key. Paste it (stored in this tab only):", "");
    if (entered) {
      try { sessionStorage.setItem("apiKey", entered.trim()); } catch (_) {}
      return api(path, options);
    }
  }
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data;
}

let toastTimer = null;
function toast(message) {
  el.toast.textContent = message;
  el.toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.toast.hidden = true; }, 6000);
}

/* ---------- rendering ---------- */
function cardHtml(job) {
  const classes = ["card"];
  if (job.status === "ready") classes.push("is-ready");
  if (job.status === "cancelled") classes.push("is-cancelled");

  const format = job.format === "mp3" ? "mp3" : "mp4";
  const platform = job.platform === "youtube" ? "YouTube" : "Instagram";
  const title = job.title || "Instagram or YouTube video";
  const metaBits = [platform, formatLabel(format)];
  // The uploader often repeats the platform name (Instagram's own account);
  // only add it when it carries new information.
  if (job.uploader && job.uploader.toLowerCase() !== platform.toLowerCase()) metaBits.push(job.uploader);
  if (job.duration) metaBits.push(fmtDuration(job.duration));
  if (job.files && job.files.length > 1) metaBits.push(`${job.files.length} videos`);

  const meta = metaBits.length
    ? metaBits.map((bit) => `<span>${esc(bit)}</span>`).join("")
    : `<span>${esc(job.url)}</span>`;

  const progress = Math.max(0, Math.min(100, job.percent || 0));
  const inFlight = ACTIVE.has(job.status);
  const speedText = inFlight && job.speed
    ? ` · ${fmtSpeed(job.speed)}${job.eta ? ` · ETA ${fmtEta(job.eta)}` : ""}`
    : "";
  // Progress chrome only while a file is actually moving; a finished row is just
  // its frame, title and actions.
  const stageText = inFlight
    ? `<p class="stage">${esc(job.stage || "")} <span class="pct">${progress}%</span>${esc(speedText)}</p>`
    : "";
  const barHtml = inFlight
    ? `<div class="bar" role="progressbar" aria-label="Download progress"
        aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progress}"><span
        style="transform:scaleX(${(progress / 100).toFixed(3)})"></span></div>`
    : "";

  const errorBlock = job.error ? `<p class="error">${esc(job.error)}</p>` : "";
  const hintBlock = job.hint ? `<p class="hint">${esc(job.hint)}</p>` : "";

  const fileButtons = (job.files || []).map((file) => {
    const label = job.files.length > 1
      ? `Save part ${file.index + 1}`
      : (job.blobUrl && file.mode === "zip" ? "Save ZIP" : `Save ${formatLabel(format)}`);
    const href = job.blobUrl || `/api/jobs/${esc(job.id)}/files/${file.index}`;
    return `<a class="btn btn--primary" href="${href}"
      download="${esc(file.name)}"
      title="${esc(file.name)} (${esc(fmtSize(file.size))}, ${esc(file.mode)})"
      >${label}</a>`;
  }).join("");

  const actionBits = [];
  // A one-shot download has no server-side job to stop or reveal.
  if (!job.blobUrl && ACTIVE.has(job.status)) {
    actionBits.push(`<button class="btn btn--quiet" data-action="cancel" data-id="${esc(job.id)}">Stop</button>`);
  }
  if (!job.blobUrl && job.files && job.files.length) {
    actionBits.push(`<button class="btn btn--quiet" data-action="reveal" data-id="${esc(job.id)}">Show folder</button>`);
  }
  if (job.status === "error" || job.status === "cancelled") {
    actionBits.push(`<button class="btn btn--quiet" data-action="retry" data-id="${esc(job.id)}">Retry</button>`);
  }
  actionBits.push(`<button class="btn btn--quiet btn--danger" data-action="delete" data-id="${esc(job.id)}"
    title="Stops the download and deletes the ${formatLabel(format)}">Remove</button>`);

  return `<article class="${classes.join(" ")}">
    <div class="thumb">${job.thumbnail && /(^|\/\/)(i\.ytimg\.com|img\.youtube\.com|yt3\.)/.test(job.thumbnail)
      ? `<img src="${esc(job.thumbnail)}" alt="" referrerpolicy="no-referrer" decoding="async">`
      : PLAY_ICON}</div>
    <div class="card-body">
      <p class="chip-row"><span class="chip chip-${esc(job.status)}">${esc(chipLabel(job.status))}</span></p>
      <p class="card-title">${esc(title)}</p>
      <p class="meta">${meta}</p>
      ${barHtml}
      ${stageText}
      ${errorBlock}
      ${hintBlock}
    </div>
    <div class="actions">${fileButtons}${actionBits.join("")}</div>
  </article>`;
}

function wireThumbnails() {
  for (const img of el.jobs.querySelectorAll(".thumb img")) {
    const fail = () => { img.parentElement.innerHTML = PLAY_ICON; };
    if (img.complete && img.naturalWidth === 0) fail();
    else img.addEventListener("error", fail, { once: true });
  }
}

function render() {
  // Don't clobber DOM while a control inside #jobs has focus — re-rendering
  // every 250 ms would steal focus from buttons mid-interaction.
  if (el.jobs.contains(document.activeElement)) return;
  el.jobs.innerHTML = `<div class="job-list" data-ui>${state.jobs.map(cardHtml).join("")}</div>`;
  el.empty.hidden = state.jobs.length > 0;
  wireThumbnails();
}

/* ---------- polling ---------- */
function hasActive() {
  return state.jobs.some((job) => ACTIVE.has(job.status));
}

function schedule() {
  clearTimeout(state.timer);
  if (hasActive()) {
    state.timer = setTimeout(poll, 250);
  }
}

async function poll() {
  if (state.mode === "direct" || state.ticking) return;
  state.ticking = true;
  try {
    const data = await api("/api/jobs");
    state.jobs = data.jobs || [];
    render();
  } catch (_) {
    /* server restarting; keep the UI as-is */
  } finally {
    state.ticking = false;
    schedule();
  }
}

/* ---------- actions ---------- */
async function submitUrls(urls, format = state.format) {
  const list = urls.map((u) => u.trim()).filter(Boolean);
  if (!list.length) return;
  const outputFormat = format === "mp3" ? "mp3" : "mp4";
  el.go.disabled = true;
  el.go.textContent = list.length > 1 ? `Converting ${list.length}…` : "Converting…";
  if (el.formStatus) el.formStatus.textContent = "Starting the download…";
  const errors = [];
  try {
    el.url.value = "";
    hidePreview();
    for (const url of list) {
      try {
        if (state.mode === "direct") {
          const job = await directDownload(url, outputFormat);
          state.jobs = [job, ...state.jobs];
          render();
        } else {
          const job = await api("/api/jobs", {
            method: "POST",
            body: JSON.stringify({ url, format: outputFormat }),
          });
          state.jobs = [job, ...state.jobs.filter((item) => item.id !== job.id)];
          render();
          schedule();
        }
      } catch (error) {
        errors.push(`${url}: ${error.message}`);
      }
    }
  } finally {
    el.go.disabled = false;
    el.go.textContent = `Convert to ${formatLabel(state.format)}`;
  }
  if (el.formStatus) {
    el.formStatus.textContent = errors.length
      ? (errors.length === 1 ? "The download did not start." : `${errors.length} of ${list.length} links did not start.`)
      : "Download started.";
  }
  if (errors.length) {
    toast(errors.length === 1 ? errors[0] : `${errors.length} of ${list.length} failed. ${errors[0]}`);
  }
}

el.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const raw = el.url.value.trim();
  if (!raw) {
    el.url.focus();
    return;
  }
  const selected = document.querySelector('input[name="format"]:checked');
  state.format = selected && selected.value === "mp3" ? "mp3" : "mp4";
  const urls = raw.split(/[\s,]+/).map((s) => s.trim()).filter(Boolean);
  await submitUrls(urls, state.format);
});

for (const input of el.formats) {
  input.addEventListener("change", () => {
    if (input.checked) setFormat(input.value);
  });
}

setFormat("mp4");

el.url.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    el.url.value = "";
    event.preventDefault();
  }
});

el.url.addEventListener("focus", async () => {
  if (el.url.value.trim()) return;
  try {
    const text = await navigator.clipboard.readText();
    if (text && /instagram\.com|youtu\.be|youtube\.com/i.test(text)) {
      el.url.value = text.trim();
      el.url.dispatchEvent(new Event("input"));
    }
  } catch (_) {
    /* clipboard not available */
  }
});

if (el.pasteBtn) {
  el.pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        el.url.value = text.trim();
        el.url.dispatchEvent(new Event("input"));
        el.url.focus();
      }
    } catch (_) {
      el.url.focus();
    }
  });
}

/* ---------- link preview ---------- */
const LINK_RE = /instagram\.com|instagr\.am|ig\.me|youtu\.be|youtube\.com/i;
let previewTimer = null;
let previewSeq = 0;

function showPreview(data) {
  if (!el.preview) return;
  if (data.thumbnail) {
    el.previewThumb.src = data.thumbnail;
    el.previewThumb.style.display = "";
  } else {
    el.previewThumb.style.display = "none";
  }
  el.previewTitle.textContent = data.title || "";
  const bits = [];
  if (data.uploader) bits.push(data.uploader);
  if (data.duration) bits.push(fmtDuration(data.duration));
  el.previewMeta.textContent = bits.join(" · ");
  el.preview.hidden = false;
}

function hidePreview() {
  if (el.preview) el.preview.hidden = true;
}

el.url.addEventListener("input", () => {
  clearTimeout(previewTimer);
  hidePreview();
  const value = el.url.value.trim();
  if (!LINK_RE.test(value) || /\s/.test(value)) return;
  previewTimer = setTimeout(async () => {
    const seq = ++previewSeq;
    try {
      const data = await api("/api/preview", { method: "POST", body: JSON.stringify({ url: value }) });
      if (seq === previewSeq) showPreview(data);
    } catch (_) {
      /* bad link: the preview stays hidden; the submit reports the real error */
    }
  }, 500);
});

el.jobs.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const { action, id } = button.dataset;
  button.disabled = true;
  try {
    if (action === "cancel") {
      await api(`/api/jobs/${id}/cancel`, { method: "POST" });
    } else if (action === "retry") {
      const job = state.jobs.find((item) => item.id === id);
      if (job && job.url) {
        await submitUrls([job.url], job.format || state.format);
      }
    } else if (action === "reveal") {
      await api(`/api/jobs/${id}/reveal`, { method: "POST" });
    } else if (action === "delete") {
      const job = state.jobs.find((item) => item.id === id);
      if (job && job.blobUrl) {
        URL.revokeObjectURL(job.blobUrl);
      } else {
        await api(`/api/jobs/${id}`, { method: "DELETE" });
      }
      state.jobs = state.jobs.filter((job) => job.id !== id);
      render();
    }
    if (action !== "delete") await poll();
  } catch (error) {
    toast(error.message);
    button.disabled = false;
  }
});

/* ---------- settings ---------- */
function showTools(tools) {
  if (!tools) return;
  const parts = [
    `yt-dlp ${tools.yt_dlp || "missing"}`,
    `ffmpeg ${tools.ffmpeg ? "ok" : "missing"}`,
    `curl_cffi ${tools.curl_cffi ? "ok" : "missing"}`,
    `cookies.txt ${tools.cookiefile ? "present" : "none"}`,
  ];
  el.tools.textContent = parts.join(", ");
  if (!tools.ready) {
    el.tools.textContent += " — ffmpeg is required for MP4 conversion.";
  }
}

function flash(message) {
  el.settingsStatus.textContent = message;
  setTimeout(() => { el.settingsStatus.textContent = ""; }, 3200);
}

async function loadSettings() {
  try {
    const data = await api("/api/settings");
    const settings = data.settings || {};
    el.browser.value = settings.cookies_from_browser || "none";
    el.impersonate.checked = Boolean(settings.impersonate);
    el.cookies.placeholder = settings.use_cookiefile
      ? "cookies.txt saved — paste again to replace it"
      : "# Netscape HTTP Cookie File";
    showTools(data.tools);
  } catch (error) {
    showTools(null);
  }
}

el.saveSettings.addEventListener("click", async () => {
  try {
    const data = await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify({
        cookies_from_browser: el.browser.value,
        impersonate: el.impersonate.checked,
      }),
    });
    showTools(data.tools);
    flash("Saved");
  } catch (error) {
    toast(error.message);
  }
});

el.saveCookies.addEventListener("click", async () => {
  const text = el.cookies.value.trim();
  if (!text) {
    toast("Paste the contents of a cookies.txt file first.");
    return;
  }
  try {
    const data = await api("/api/cookies", { method: "POST", body: JSON.stringify({ text }) });
    el.cookies.value = "";
    showTools(data.tools);
    flash(`Saved ${data.lines} cookie lines`);
  } catch (error) {
    toast(error.message);
  }
});

el.clearCookies.addEventListener("click", async () => {
  try {
    const data = await api("/api/cookies", { method: "DELETE" });
    showTools(data.tools);
    flash("cookies.txt deleted");
  } catch (error) {
    toast(error.message);
  }
});

/* ---------- one-shot downloads (stateless host) ---------- */
function filenameFrom(disposition) {
  if (!disposition) return "";
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (utf8) {
    try { return decodeURIComponent(utf8[1].trim()); } catch (_) { return utf8[1].trim(); }
  }
  const plain = /filename="?([^";]+)"?/i.exec(disposition);
  return plain ? plain[1].trim() : "";
}

async function directDownload(url, format) {
  const outputFormat = format === "mp3" ? "mp3" : "mp4";
  const headers = { "Content-Type": "application/json" };
  const key = apiKey();
  if (key) headers["X-API-Key"] = key;
  const res = await fetch("/api/download", {
    method: "POST",
    headers,
    body: JSON.stringify({ url, format: outputFormat }),
  });
  if (!res.ok) {
    let detail = `Download failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") detail = data.detail;
    } catch (_) { /* non-JSON body */ }
    throw new Error(detail);
  }
  const blob = await res.blob();
  const zipped = blob.type === "application/zip";
  const platform = /youtu/.test(url) ? "youtube" : "instagram";
  const fallbackName = zipped
    ? `${platform}-videos.zip`
    : `${platform}-${outputFormat === "mp3" ? "audio.mp3" : "video.mp4"}`;
  const name = filenameFrom(res.headers.get("Content-Disposition")) || fallbackName;
  return {
    id: `direct-${Date.now()}`,
    url,
    platform,
    format: outputFormat,
    status: "ready",
    stage: "Ready",
    percent: 100,
    title: name.replace(/\.(mp4|mp3|zip)$/i, ""),
    uploader: null,
    thumbnail: null,
    duration: null,
    error: null,
    hint: null,
    files: [{
      index: 0,
      name,
      size: blob.size,
      mode: zipped ? "zip" : (outputFormat === "mp3" ? "audio" : "remux"),
      width: 0,
      height: 0,
    }],
    blobUrl: URL.createObjectURL(blob),
    created_at: Math.floor(Date.now() / 1000),
  };
}

/* ---------- settings dialog ---------- */
if (el.openSettings) {
  el.openSettings.addEventListener("click", () => el.settings.showModal());
}
if (el.closeSettings) {
  el.closeSettings.addEventListener("click", () => el.settings.close());
}
el.settings.addEventListener("click", (event) => {
  // A click on the backdrop lands on the dialog element itself.
  if (event.target === el.settings) el.settings.close();
});

/* ---------- focus marker ---------- */
// :focus and :focus-visible stop matching when the window itself is not
// focused (for example an automated design probe), so the ring vanished.
// Mirror the active element onto a data attribute and style that instead.
function markActiveFocus() {
  const active = document.activeElement;
  if (!(active instanceof Element) || active === document.body || active === document.documentElement) {
    if (document.hasFocus()) {
      for (const node of document.querySelectorAll("[data-focused]")) {
        node.removeAttribute("data-focused");
      }
    }
    return;
  }
  if (active.hasAttribute("data-focused")) return;
  for (const node of document.querySelectorAll("[data-focused]")) {
    if (node !== active) node.removeAttribute("data-focused");
  }
  active.setAttribute("data-focused", "");
}

// Programmatic focus can set activeElement without firing a focus event when
// the page is not the focused window; poll just enough to catch that.
setInterval(markActiveFocus, 100);
// Keyboard tabbing settles before keyup, so mark at once rather than waiting.
document.addEventListener("keyup", (event) => {
  if (event.key === "Tab") markActiveFocus();
}, true);

document.addEventListener("focusin", (event) => {
  if (!(event.target instanceof Element)) return;
  for (const node of document.querySelectorAll("[data-focused]")) {
    if (node !== event.target) node.removeAttribute("data-focused");
  }
  event.target.setAttribute("data-focused", "");
});
document.addEventListener("focusout", (event) => {
  const target = event.target;
  if (!(target instanceof Element)) return;
  // Keep the ring when the whole window loses focus (probes, app switching);
  // clear it only when focus has genuinely moved on inside the page.
  setTimeout(() => {
    if (document.activeElement !== target && document.hasFocus()) {
      target.removeAttribute("data-focused");
    }
  }, 0);
});

/* ---------- boot ---------- */
async function boot() {
  try {
    const health = await api("/api/health");
    state.mode = health.mode === "direct" ? "direct" : "jobs";
  } catch (_) {
    state.mode = "jobs";
  }
  if (state.mode === "direct") {
    // Nothing to persist on a stateless host, so the settings panel is unusable.
    el.settings.hidden = true;
    if (el.openSettings) el.openSettings.hidden = true;
    if (el.modeNote) el.modeNote.textContent = "Converted in the cloud; the file streams back";
    el.empty.textContent = "Paste a link above and the file comes straight back.";
    if (el.fineprint) el.fineprint.textContent = "The file downloads straight to your device.";
    return;
  }
  loadSettings();
  poll();
}

boot();
