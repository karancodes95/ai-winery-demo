// Winery AI Analyst: owner console. Static port of the Flutter chat-to-data
// client. Boots a /session, streams answers from /chat over SSE, and renders
// the data tables + a revenue donut from the same backend.

// ---- Config -------------------------------------------------------------
// BASE_URL: where the winery backend runs. API_KEY must match the backend's
// API_KEY (the low-value demo gate, not a real secret). Override either via
// query string (?api=... &key=...) or window globals before this script.
const params = new URLSearchParams(location.search);
// Only honor ?api= when it points at a local dev origin, so a shared link
// cannot redirect the session + API key to an attacker-controlled host.
const _apiParam = params.get("api");
const _localApi = _apiParam && /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(_apiParam) ? _apiParam : null;
const BASE_URL = _localApi || window.WINERY_BASE_URL || "https://demo-api.bytcra.com/winery";
// Public low-value demo gate (independently revocable multi-key). For local dev
// override both: ?api=http://localhost:8000&key=<your-local-key>
const API_KEY = params.get("key") || window.WINERY_API_KEY || "f7d4d4f537c2d9e808510931891fbd6cb657db7768f635d1475bfa06b1333a8d";
const VERTICAL = "alcohol";
// -------------------------------------------------------------------------

const state = { sessionId: null, maxInput: 2000, busy: false, dataCache: {} };

const $ = (id) => document.getElementById(id);
const msgs = $("chat-msgs");
const input = $("chat-text");
const form = $("chat-form");
const sendBtn = $("chat-send");
const quotaEl = $("quota");

// ---- HTTP helpers -------------------------------------------------------
function headers(extra) {
  return { "X-API-Key": API_KEY, ...(state.sessionId ? { "X-Session-Id": state.sessionId } : {}), ...(extra || {}) };
}
async function apiGet(path) {
  const res = await fetch(BASE_URL + path, { headers: headers() });
  if (!res.ok) throw new Error(`${path} -> ${res.status}`);
  return res.json();
}

// ---- Injection-safe markdown (subset) -----------------------------------
function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function renderMarkdown(text) {
  let s = escapeHtml(text);
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|\n)\s*[-*]\s+/g, "$1• ");
  s = s.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
  return s;
}

// ---- Chat bubbles -------------------------------------------------------
function addUser(text) {
  const el = document.createElement("div");
  el.className = "msg user";
  el.textContent = text;
  msgs.appendChild(el);
  msgs.scrollTop = msgs.scrollHeight;
}
function addBot() {
  const el = document.createElement("div");
  el.className = "msg bot";
  el.innerHTML = '<span class="status">Thinking...</span>';
  msgs.appendChild(el);
  msgs.scrollTop = msgs.scrollHeight;
  return { el, text: "", sql: null, rows: null, statusShown: true };
}
function renderBot(b, streaming) {
  let html = renderMarkdown(b.text);
  if (streaming) html += '<span class="cursor">▍</span>';
  if (b.sql) {
    const meta = b.rows != null ? ` · ${b.rows} rows` : "";
    html += `<span class="sqltoggle" data-sql="1">Show SQL${meta}</span>`;
    html += `<pre class="sql" hidden>${escapeHtml(b.sql)}</pre>`;
  }
  b.el.innerHTML = html;
  msgs.scrollTop = msgs.scrollHeight;
}

// ---- SSE parsing --------------------------------------------------------
function parseRecord(record) {
  let event = "message";
  const data = [];
  for (const line of record.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) {
      let d = line.slice(5);
      if (d.startsWith(" ")) d = d.slice(1);
      data.push(d);
    }
  }
  return { event, data: data.join("\n") };
}

function updateQuota(used, cap) {
  if (cap == null || !Number.isFinite(cap)) return;
  const left = Math.max(0, cap - used);
  quotaEl.hidden = false;
  quotaEl.textContent = `${left} of ${cap} questions left today`;
}

function showRateLimit(msg) {
  if (msg) $("overlay-msg").textContent = msg;
  $("rate-overlay").hidden = false;
}

async function ask(question) {
  if (state.busy || !question.trim()) return;
  state.busy = true; setEnabled(false);
  addUser(question);
  const b = addBot();

  let res;
  try {
    res = await fetch(BASE_URL + "/chat", {
      method: "POST",
      headers: headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ question }),
    });
  } catch (e) {
    b.text = "Could not reach the server. Is the backend running?";
    b.el.classList.add("error"); renderBot(b, false);
    state.busy = false; setEnabled(true); return;
  }

  // Quota headers (emitted on the response itself).
  const qc = res.headers.get("X-Quota-Cap");
  if (qc) updateQuota(Number(res.headers.get("X-Quota-Used") || 0), Number(qc));

  if (res.status === 429) {
    let m = "You've reached today's demo limit. Come back tomorrow.";
    try { m = (await res.json()).message || m; } catch (e) {}
    b.el.remove(); showRateLimit(m);
    state.busy = false; setEnabled(true); return;
  }
  if (!res.ok || !res.body) {
    b.text = "Something went wrong."; b.el.classList.add("error"); renderBot(b, false);
    state.busy = false; setEnabled(true); return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let refreshData = false;
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const record = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      const { event, data } = parseRecord(record);
      handleEvent(b, event, data, () => { refreshData = true; });
    }
  }
  renderBot(b, false);
  state.busy = false; setEnabled(true); input.focus();
  if (refreshData) { loadChart(); invalidateTables(); }
}

function handleEvent(b, event, data, markRefresh) {
  switch (event) {
    case "quota": {
      try { const q = JSON.parse(data); updateQuota(q.used, q.cap); } catch (e) {}
      break;
    }
    case "status":
      if (!b.text) { b.el.innerHTML = `<span class="status">${escapeHtml(prettyStatus(data))}</span>`; }
      break;
    case "out_of_scope":
      break;
    case "sql":
      b.sql = data; markRefresh(); break;
    case "rows":
      try { b.rows = JSON.parse(data).count; } catch (e) {}
      break;
    case "token":
      b.text += data; renderBot(b, true); break;
    case "usage":
      break;
    case "done":
      renderBot(b, false); break;
    case "error": {
      let m = "Something went wrong.";
      try { m = JSON.parse(data).message || m; } catch (e) { if (data) m = data; }
      b.text = b.text || m; b.el.classList.add("error"); renderBot(b, false); break;
    }
    case "rate_limited": {
      let m = null; try { m = JSON.parse(data).message; } catch (e) {}
      b.el.remove(); showRateLimit(m); break;
    }
  }
}
function prettyStatus(s) {
  return { generating_sql: "Generating SQL...", running_query: "Running query...",
           writing_answer: "Writing answer..." }[s] || "Working...";
}

function setEnabled(on) {
  input.disabled = !on; sendBtn.disabled = !on;
  document.querySelectorAll(".chip").forEach((c) => (c.disabled = !on));
}

// ---- Data tables --------------------------------------------------------
const money = (v) => (v == null ? "" : "$" + Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const day = (v) => (v ? new Date(v).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "");
const pct = (v) => (v == null ? "" : Number(v).toFixed(1) + "%");
const ml = (v) => (v == null ? "" : v + " ml");
const itemsList = (arr) => (Array.isArray(arr) ? arr.map((i) => `${i.qty}× ${i.sku}`).join(", ") : "");

const BADGE = {
  active: "#3f7d3f", paid: "#3f7d3f", sent: "#3f7d3f", scheduled: "#6B4226",
  paused: "#8C6E1C", refunded: "#8C6E1C", skipped: "#8C6E1C",
  cancelled: "#7c2d2d", failed: "#7c2d2d",
  founder: "#8C6E1C", reserve: "#6B1F35", standard: "#6B4226",
};
const badgeHtml = (v) => `<span class="badge" style="background:${BADGE[v] || "#6B4226"}">${escapeHtml(v)}</span>`;
const badge = (v) => (v ? { h: badgeHtml(v) } : "");
// Render a table cell value. A {h} marker (from badge()) is trusted, already-
// escaped HTML; every other value is escaped. Single choke point so no column
// can accidentally inject raw data into innerHTML.
const cell = (v) => (v && typeof v === "object" && "h" in v) ? v.h : escapeHtml(v == null ? "" : String(v));

const TABLES = {
  club_members: {
    path: "/alcohol/club_members?limit=200",
    cols: (r) => [`${r.first_name} ${r.last_name}`, r.tier ? badge(r.tier) : "", badge(r.status)],
    detail: (r) => [["Email", r.email], ["Phone", r.phone], ["Joined", day(r.joined_at)],
      ["Ships to", [r.shipping_city, r.shipping_state].filter(Boolean).join(", ")],
      ["Paused until", day(r.paused_until)], ["Cancelled", day(r.cancelled_at)], ["Notes", r.notes]],
  },
  products: {
    path: "/alcohol/products?limit=200",
    cols: (r) => [r.name, r.type || "", money(r.price)],
    detail: (r) => [["SKU", r.sku], ["Category", r.category], ["Subtype", r.subtype],
      ["Vintage", r.vintage], ["ABV", pct(r.abv)], ["Volume", ml(r.volume_ml)],
      ["Unit", r.unit], ["In stock", r.stock_units], ["Released", day(r.released_at)]],
  },
  orders: {
    path: "/alcohol/orders?limit=500",
    cols: (r) => [r.member_name || "walk-in", day(r.order_date), money(r.total)],
    detail: (r) => [["Channel", r.channel], ["Status", badge(r.status)], ["Subtotal", money(r.subtotal)],
      ["Shipping", money(r.shipping)], ["Tax", money(r.tax)], ["Ships to", r.shipping_state],
      ["Items", itemsList(r.items)]],
  },
  shipments: {
    path: "/alcohol/shipments?limit=200",
    cols: (r) => [r.member_name || "", r.release_name || "", badge(r.status)],
    detail: (r) => [["Scheduled", day(r.scheduled_date)], ["Sent", day(r.sent_at)], ["Total", money(r.total)],
      ["Skip reason", r.skip_reason], ["Items", itemsList(r.items)]],
  },
};

function invalidateTables() { state.dataCache = {}; const active = document.querySelector(".dtab.active"); if (active) loadTable(active.dataset.table); }

async function loadTable(name) {
  const body = $("data-body");
  const def = TABLES[name];
  let rows = state.dataCache[name];
  if (!rows) {
    body.innerHTML = '<div class="empty">Loading...</div>';
    try { rows = await apiGet(def.path); state.dataCache[name] = rows; }
    catch (e) { body.innerHTML = '<div class="empty">Could not load data.</div>'; return; }
  }
  if (!rows.length) { body.innerHTML = '<div class="empty">No rows yet. Ask a question to seed activity.</div>'; return; }
  body.innerHTML = "";
  rows.forEach((r) => {
    const row = document.createElement("div");
    row.className = "drow";
    const cols = def.cols(r).map((c, i) => `<span class="col" style="flex:${i === 0 ? 4 : 2}">${cell(c)}</span>`).join("");
    const dl = def.detail(r).filter(([, v]) => v != null && v !== "")
      .map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${cell(v)}</dd>`).join("");
    row.innerHTML = `<div class="drow-head">${cols}</div><dl class="drow-detail">${dl}</dl>`;
    row.querySelector(".drow-head").onclick = () => row.classList.toggle("open");
    body.appendChild(row);
  });
}

// ---- Donut chart (revenue by SKU, paid orders) --------------------------
const PALETTE = ["#6B1F35", "#9C7A1F", "#6B4226", "#A8456A", "#8B5E3C", "#C9A14A"];

async function loadChart() {
  const el = $("chart");
  let orders;
  try { orders = state.dataCache.orders || await apiGet("/alcohol/orders?limit=500"); state.dataCache.orders = orders; }
  catch (e) { el.innerHTML = '<div class="empty">Chart unavailable.</div>'; return; }

  const rev = {};
  for (const o of orders) {
    if (o.status !== "paid" || !Array.isArray(o.items)) continue;
    for (const it of o.items) rev[it.sku] = (rev[it.sku] || 0) + (it.qty || 0) * (it.unit_price || 0);
  }
  let entries = Object.entries(rev).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  if (!entries.length) { el.innerHTML = '<div class="empty">No paid orders yet.</div>'; return; }
  if (entries.length > 6) {
    const other = entries.slice(5).reduce((s, [, v]) => s + v, 0);
    entries = entries.slice(0, 5); entries.push(["Other", other]);
  }
  const total = entries.reduce((s, [, v]) => s + v, 0);
  renderDonut(el, entries, total);
}

function renderDonut(el, entries, total) {
  const r = 55, C = 2 * Math.PI * r;
  let offset = 0;
  const segs = entries.map(([label, val], i) => {
    const frac = total ? val / total : 0;
    const seg = `<circle cx="75" cy="75" r="${r}" fill="none" stroke="${PALETTE[i % PALETTE.length]}"
      stroke-width="20" stroke-dasharray="${(frac * C).toFixed(2)} ${C.toFixed(2)}"
      stroke-dashoffset="${(-offset * C).toFixed(2)}" transform="rotate(-90 75 75)"></circle>`;
    offset += frac; return seg;
  }).join("");
  const legend = entries.map(([label, val], i) =>
    `<div class="legend-row"><span class="legend-swatch" style="background:${PALETTE[i % PALETTE.length]}"></span>
     <span class="legend-name">${escapeHtml(label)}</span><span class="legend-val">${money(val)}</span></div>`).join("");
  el.innerHTML =
    `<div class="donut-wrap"><svg viewBox="0 0 150 150" width="150" height="150">${segs}</svg>
      <div class="donut-center"><span class="donut-total">${money(total)}</span><span class="donut-label">total</span></div>
     </div><div class="legend">${legend}</div>`;
}

// ---- Sample prompts -----------------------------------------------------
function renderPrompts(prompts) {
  const wrap = $("sample-prompts");
  wrap.innerHTML = "";
  (prompts || []).slice(0, 6).forEach((p) => {
    const c = document.createElement("button");
    c.className = "chip"; c.type = "button"; c.textContent = p;
    c.onclick = () => { if (!state.busy) { input.value = p; ask(p); input.value = ""; } };
    wrap.appendChild(c);
  });
}

// ---- Boot ---------------------------------------------------------------
async function boot() {
  try {
    const res = await fetch(BASE_URL + `/session?vertical=${VERTICAL}`, { method: "POST", headers: headers() });
    if (!res.ok) throw new Error("session " + res.status);
    const s = await res.json();
    state.sessionId = s.session_id;
    state.maxInput = s.max_input_chars || 2000;
    input.setAttribute("maxlength", state.maxInput);
  } catch (e) {
    addBotError("Could not start a session. Set the backend URL with ?api=http://host:port and confirm it is running.");
    return;
  }
  addBotWelcome();
  try { const q = await apiGet("/quota"); updateQuota(q.used, q.cap); } catch (e) {}
  try { const sc = await apiGet(`/schema?vertical=${VERTICAL}`); renderPrompts(sc.sample_prompts); } catch (e) {}
  loadTable("club_members");
  loadChart();
}
function addBotWelcome() {
  const b = addBot();
  b.text = "Ask me about your winery. For example: **top 10 club members by lifetime spend**, or **which releases got skipped last quarter**.";
  renderBot(b, false);
}
function addBotError(text) { const b = addBot(); b.text = text; b.el.classList.add("error"); renderBot(b, false); }

// ---- Wiring -------------------------------------------------------------
form.addEventListener("submit", (e) => { e.preventDefault(); const q = input.value.trim(); if (q) { ask(q); input.value = ""; autosize(); } });
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } });
input.addEventListener("input", autosize);
function autosize() { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 140) + "px"; }

msgs.addEventListener("click", (e) => {
  const t = e.target;
  if (t.classList && t.classList.contains("sqltoggle")) {
    const pre = t.parentElement.querySelector("pre.sql");
    if (pre) pre.hidden = !pre.hidden;
  }
});

$("data-tabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".dtab"); if (!btn) return;
  document.querySelectorAll(".dtab").forEach((b) => b.classList.toggle("active", b === btn));
  loadTable(btn.dataset.table);
});

$("mobile-tabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".tab"); if (!btn) return;
  document.querySelectorAll(".mobile-tabs .tab").forEach((b) => b.classList.toggle("active", b === btn));
  $("pane-chat").hidden = btn.dataset.pane !== "chat";
  $("pane-viz").hidden = btn.dataset.pane !== "viz";
});
function applyMobileDefault() {
  if (window.matchMedia("(max-width: 899px)").matches) { $("pane-viz").hidden = true; }
  else { $("pane-chat").hidden = false; $("pane-viz").hidden = false; }
}
window.addEventListener("resize", applyMobileDefault);

$("theme-toggle").addEventListener("click", () => {
  const cur = document.documentElement.getAttribute("data-theme");
  const dark = cur ? cur === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.setAttribute("data-theme", dark ? "light" : "dark");
});

applyMobileDefault();
boot();
