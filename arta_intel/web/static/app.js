/* Arta Blockchain Intelligence — dashboard (vanilla JS, no build step).
 * All values coming from the API are HTML-escaped before rendering: scam tokens
 * routinely carry hostile names, so nothing from the data is trusted. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const LEVEL_COLOR = { critical: "#ef4444", high: "#f97316", medium: "#f59e0b", low: "#22c55e", none: "#64748b", info: "#64748b" };

function usd(x) {
  if (x === null || x === undefined || isNaN(x)) return "—";
  const a = Math.abs(x);
  for (const [u, d] of [["T", 1e12], ["B", 1e9], ["M", 1e6], ["K", 1e3]]) if (a >= d) return "$" + (x / d).toFixed(2) + u;
  if (a >= 1) return "$" + x.toLocaleString("en-US", { maximumFractionDigits: 2 });
  if (a === 0) return "$0";
  return "$" + x.toPrecision(4);
}
const pct = (x, frac = false) => (x === null || x === undefined || isNaN(x)) ? "—" : `${(x * (frac ? 100 : 1)) >= 0 ? "+" : ""}${(x * (frac ? 100 : 1)).toFixed(2)}%`;
const pctCls = (x) => (x === null || x === undefined) ? "" : x >= 0 ? "up" : "down";
const scoreTxt = (v) => (v === null || v === undefined || isNaN(v)) ? "—" : (Number.isInteger(+v) ? String(+v) : (+v).toFixed(1));
const int = (x) => (x === null || x === undefined) ? "—" : Number(x).toLocaleString("en-US");
const pill = (lvl) => `<span class="pill ${esc(lvl)}">${esc(lvl)}</span>`;
const short = (a) => a && a.length > 16 ? `${a.slice(0, 8)}…${a.slice(-6)}` : (a || "");
const safeImg = (u) => /^https:\/\//.test(u || "") ? `<img src="${esc(u)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.visibility='hidden'">` : `<img alt="">`;
const loading = (msg = "Loading") => `<div class="card empty"><span class="spinner"></span>${esc(msg)}…</div>`;

async function api(path) {
  const r = await fetch(path);
  let body;
  try { body = await r.json(); } catch { body = {}; }
  refreshStatus();
  if (!r.ok) {
    const e = new Error((body.error && body.error.message) || `HTTP ${r.status}`);
    e.status = r.status; e.code = body.error && body.error.code;
    throw e;
  }
  return body;
}
function errBox(e) {
  const hint = e.status === 402 ? " Register for the hackathon on DoraHacks with your CMC account email to unlock the free Startup tier." :
    e.status === 429 ? " Rate limit reached — wait a minute and retry." : "";
  return `<div class="notice err">${esc(e.message)}${esc(hint)}</div>`;
}
function errorsNote(res) {
  if (!res.errors || !res.errors.length) return "";
  return `<div class="notice mt">${res.errors.map((x) => `${esc(x.section)}: ${esc(x.message)}`).join("<br>")}</div>`;
}
function reportLinks(kind) {
  $$(`.report-links[data-kind="${kind}"]`).forEach((el) => {
    el.innerHTML = `<a href="/api/report/${kind}?fmt=html" target="_blank" rel="noopener">HTML report</a>
      <a href="/api/report/${kind}?fmt=md">Markdown</a><a href="/api/report/${kind}?fmt=json">JSON</a>`;
  });
}

/* ---------------- status ---------------- */
let statusTimer;
function refreshStatus() {
  clearTimeout(statusTimer);
  statusTimer = setTimeout(async () => {
    try {
      const s = await (await fetch("/api/status")).json();
      const src = s.settings.effective_source;
      const b = $("#src-badge");
      b.className = `badge ${src}`;
      b.textContent = src === "live" ? "● Live · API key" : src === "keyless" ? "● Keyless public API" : "● Offline replay";
      $("#calls-badge").textContent = `${s.usage.total_calls} calls · ${s.usage.credits_used} credits`;
      $("#ver").textContent = `v${s.version}` + (s.threat_feed_entries ? ` · ${s.threat_feed_entries} threat-feed IOCs` : "");
    } catch { /* ignore */ }
  }, 150);
}

/* ---------------- navigation ---------------- */
const VIEWS = {
  overview: ["Market Overview", "Global market state and integrity snapshot"],
  anomalies: ["Market Anomalies", "Abnormal turnover, de-pegs, price shocks and dilution across the top assets"],
  scanner: ["Token Risk Scanner", "Explainable 0–100 risk score for any DEX token"],
  impersonation: ["Impersonation Radar", "Unofficial tokens that copy a real asset's ticker, name, logo or website"],
  brand: ["Brand Protection", "Look-alike monitoring for a watchlist of assets"],
  launches: ["New Launches", "Risk triage of freshly launched DEX tokens"],
  evidence: ["API Evidence", "Every CoinMarketCap request behind the numbers"],
};
const loaded = {};
function show(view) {
  $$("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  $$("section.view").forEach((s) => s.classList.toggle("active", s.id === `v-${view}`));
  $("#view-title").textContent = VIEWS[view][0];
  $("#view-sub").textContent = VIEWS[view][1];
  history.replaceState(null, "", `#${view}`);
  if (!loaded[view] && INIT[view]) { loaded[view] = true; INIT[view](); }
  if (view === "evidence") loadEvidence();
}
document.addEventListener("click", (e) => {
  const nav = e.target.closest("#nav button");
  if (nav) show(nav.dataset.view);
  const go = e.target.closest("[data-goto]");
  if (go) { e.preventDefault(); show(go.dataset.goto); }
});

/* ---------------- charts ---------------- */
const tip = $("#tip");
function bindTips(root) {
  $$("[data-tip]", root).forEach((el) => {
    el.addEventListener("mousemove", (ev) => {
      tip.innerHTML = el.dataset.tip; tip.style.display = "block";
      tip.style.left = Math.min(ev.clientX + 14, innerWidth - 300) + "px"; tip.style.top = ev.clientY + 14 + "px";
    });
    el.addEventListener("mouseleave", () => (tip.style.display = "none"));
  });
}
function gauge(score, level, label = "RISK SCORE") {
  const r = 58, c = 2 * Math.PI * r, frac = Math.max(0, Math.min(1, score / 100)) * 0.75;
  return `<svg class="gauge" viewBox="0 0 150 150" role="img" aria-label="${label} ${score}">
    <circle cx="75" cy="75" r="${r}" fill="none" stroke="#24314f" stroke-width="12" stroke-dasharray="${c * 0.75} ${c}" transform="rotate(135 75 75)" stroke-linecap="round"/>
    <circle cx="75" cy="75" r="${r}" fill="none" stroke="${LEVEL_COLOR[level] || "#4c8dff"}" stroke-width="12" stroke-dasharray="${c * frac} ${c}" transform="rotate(135 75 75)" stroke-linecap="round"/>
    <text x="75" y="80" text-anchor="middle" class="val">${scoreTxt(score)}</text>
    <text x="75" y="102" text-anchor="middle" class="cap">${esc(label)}</text>
    <text x="75" y="134" text-anchor="middle" style="font-size:12px;font-weight:700;fill:${LEVEL_COLOR[level] || "#8c9ab6"}">${esc(String(level).toUpperCase())}</text></svg>`;
}
function sparkline(values, w = 300, h = 60, color = "#4c8dff") {
  if (!values.length) return "";
  const mn = Math.min(...values), mx = Math.max(...values), rng = mx - mn || 1;
  const pts = values.map((v, i) => `${(i / (values.length - 1 || 1)) * w},${h - 4 - ((v - mn) / rng) * (h - 8)}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
}
function meter(value, max = 100, stops = ["#ef4444", "#f59e0b", "#22c55e"]) {
  const p = Math.max(0, Math.min(100, (value / max) * 100));
  return `<div style="position:relative;height:10px;border-radius:99px;background:linear-gradient(90deg,${stops.join(",")});margin:10px 0 4px">
    <div style="position:absolute;left:calc(${p}% - 7px);top:-4px;width:14px;height:18px;border-radius:4px;background:#e7ecf6;border:2px solid #0a0f1c"></div></div>`;
}
function hbars(entries, labelMap = {}) {
  const mx = Math.max(1, ...entries.map((e) => e[1]));
  return entries.map(([k, n]) => `<div class="hbar"><span title="${esc(k)}">${esc(labelMap[k] || k)}</span><div class="track"><div class="fill" style="width:${(n / mx) * 100}%"></div></div><span class="n">${n}</span></div>`).join("");
}
function scatter(assets) {
  const pts = assets.filter((a) => a.market_cap > 0 && a.turnover > 0);
  if (!pts.length) return `<div class="empty">No data</div>`;
  const W = 760, H = 330, P = { l: 52, r: 14, t: 12, b: 38 };
  const xs = pts.map((a) => Math.log10(a.market_cap)), ys = pts.map((a) => Math.log10(a.turnover));
  const x0 = Math.floor(Math.min(...xs)), x1 = Math.ceil(Math.max(...xs)), y0 = Math.floor(Math.min(...ys)), y1 = Math.ceil(Math.max(...ys));
  const sx = (v) => P.l + ((v - x0) / (x1 - x0 || 1)) * (W - P.l - P.r), sy = (v) => H - P.b - ((v - y0) / (y1 - y0 || 1)) * (H - P.t - P.b);
  let g = "";
  for (let x = x0; x <= x1; x++) g += `<line x1="${sx(x)}" x2="${sx(x)}" y1="${P.t}" y2="${H - P.b}" stroke="#1c2742"/><text x="${sx(x)}" y="${H - P.b + 16}" fill="#8c9ab6" font-size="11" text-anchor="middle">${usd(10 ** x)}</text>`;
  for (let y = y0; y <= y1; y++) g += `<line x1="${P.l}" x2="${W - P.r}" y1="${sy(y)}" y2="${sy(y)}" stroke="#1c2742"/><text x="${P.l - 8}" y="${sy(y) + 4}" fill="#8c9ab6" font-size="11" text-anchor="end">${10 ** y >= 1 ? (10 ** y) + "x" : (10 ** y).toString()}</text>`;
  const order = { none: 0, low: 1, medium: 2, high: 3, critical: 4 };
  const dots = pts.map((a, i) => ({ a, x: xs[i], y: ys[i] })).sort((p, q) => order[p.a.level] - order[q.a.level]).map(({ a, x, y }) => {
    const t = `<b>${esc(a.name)} (${esc(a.symbol)})</b><br>Rank #${a.rank} · ${usd(a.market_cap)}<br>Turnover ${a.turnover.toFixed(3)}x · score ${a.score}<br>${a.findings.map((f) => esc(f.title)).join("<br>")}`;
    const r = a.level === "none" ? 3.2 : 5.5;
    return `<circle cx="${sx(x)}" cy="${sy(y)}" r="${r}" fill="${LEVEL_COLOR[a.level]}" fill-opacity="${a.level === "none" ? 0.45 : 0.9}" stroke="#0a0f1c" data-tip="${esc(t)}"/>`;
  }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" width="100%">${g}
    <text x="${(W + P.l) / 2}" y="${H - 4}" fill="#5d6b88" font-size="11" text-anchor="middle">Market cap (log)</text>
    <text x="12" y="${H / 2}" fill="#5d6b88" font-size="11" text-anchor="middle" transform="rotate(-90 12 ${H / 2})">24h volume / market cap (log)</text>${dots}</svg>
    <div class="legend">${["critical", "high", "medium", "low", "none"].map((l) => `<span><i style="background:${LEVEL_COLOR[l]}"></i>${l === "none" ? "no signal" : l}</span>`).join("")}</div>`;
}
function findingsList(findings) {
  if (!findings.length) return `<div class="empty">No risk signals.</div>`;
  return `<div class="findings">${findings.map((f) => `<div class="finding"><div class="bar" style="background:${LEVEL_COLOR[f.severity]}"></div>
    <div><div class="t">${esc(f.title)} ${pill(f.severity)}</div><div class="x">${esc(f.detail)}</div></div>
    <div class="p">${f.points > 0 ? "+" : ""}${Math.round(f.points)} pts</div></div>`).join("")}</div>`;
}

/* ---------------- overview ---------------- */
let marketCache = null;
async function getMarket(limit = 200) {
  if (marketCache && marketCache.universe === limit) return marketCache;
  marketCache = await api(`/api/market/scan?limit=${limit}`);
  reportLinks("market_scan");
  return marketCache;
}
async function initOverview() {
  $("#ov-kpis").innerHTML = `<div class="card kpi"><span class="spinner"></span>Loading market data…</div>`;
  try {
    const o = await api("/api/overview");
    const g = o.global;
    $("#ov-kpis").innerHTML = [
      ["Total market cap", usd(g.total_market_cap), g.market_cap_change_24h],
      ["24h volume", usd(g.total_volume_24h), null],
      ["BTC dominance", g.btc_dominance != null ? g.btc_dominance.toFixed(2) + "%" : "—", null, g.eth_dominance != null ? `ETH ${g.eth_dominance.toFixed(2)}%` : ""],
      ["Stablecoin market cap", usd(g.stablecoin_market_cap), null, g.active_cryptocurrencies ? `${int(g.active_cryptocurrencies)} active assets` : ""],
    ].map(([l, v, d, extra]) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${v}</div>
      <div class="d ${pctCls(d)}">${d != null ? pct(d) + " 24h" : `<span class="muted">${esc(extra || "")}</span>`}</div></div>`).join("");
    const f = o.fear_greed || {};
    const hist = (o.fear_greed_history || []).slice().reverse().map((h) => h.value);
    $("#ov-fng").innerHTML = f.value != null ? `<div class="kpi"><div class="v">${f.value} <span class="muted" style="font-size:14px">${esc(f.value_classification || "")}</span></div></div>
      ${meter(f.value)}<div class="legend"><span>Extreme fear</span><span style="margin-left:auto">Extreme greed</span></div>
      <div class="mt faint" style="font-size:12px">30-day history</div>${sparkline(hist)}` : `<div class="empty">Unavailable</div>`;
    const a = o.altcoin_season || {};
    const av = a.altcoin_index ?? a.value ?? a.index;
    $("#ov-alt").innerHTML = av != null ? `<div class="kpi"><div class="v">${Math.round(av)}</div><div class="l">${av >= 75 ? "Altcoin season" : av <= 25 ? "Bitcoin season" : "Neutral"}</div></div>
      ${meter(av, 100, ["#f7931a", "#64748b", "#7c5cff"])}<div class="legend"><span>Bitcoin season</span><span style="margin-left:auto">Altcoin season</span></div>` : `<div class="empty">Unavailable</div>`;
    const c = o.cmc100 || {};
    const cv = c.value ?? c.index_value;
    $("#ov-cmc100").innerHTML = cv != null ? `<div class="kpi"><div class="v">${Number(cv).toLocaleString("en-US", { maximumFractionDigits: 2 })}</div>
      <div class="d ${pctCls(c.value_24h_percentage_change)}">${pct(c.value_24h_percentage_change)} 24h</div></div>
      <div class="mt muted" style="font-size:12px">Top-100 crypto benchmark index by CoinMarketCap.</div>` : `<div class="empty">Unavailable</div>`;
    if (o.errors.length) $("#ov-kpis").insertAdjacentHTML("afterend", errorsNote(o));
  } catch (e) { $("#ov-kpis").innerHTML = errBox(e); }
  try {
    const m = await getMarket(200);
    const lv = m.levels;
    $("#ov-integrity").innerHTML = `<div class="grid g2">
      <div class="kpi"><div class="l">Assets flagged</div><div class="v">${m.flagged}<span class="muted" style="font-size:14px"> / ${m.universe}</span></div></div>
      <div class="kpi"><div class="l">Median turnover</div><div class="v">${m.turnover_median != null ? m.turnover_median.toFixed(3) + "x" : "—"}</div></div></div>
      <div class="mt">${hbars(["critical", "high", "medium", "low"].map((l) => [l, lv[l] || 0]))}</div>
      <div class="mt">${hbars(Object.entries(m.signal_counts).slice(0, 6))}</div>`;
    const top = m.assets.filter((a) => a.findings.length).slice(0, 8);
    $("#ov-top").innerHTML = top.length ? `<div class="tbl-wrap"><table><thead><tr><th>#</th><th>Asset</th><th class="num">Score</th><th>Level</th><th>Signals</th></tr></thead><tbody>
      ${top.map((a) => `<tr><td>${a.rank}</td><td><span class="sym">${esc(a.symbol)}</span> <span class="muted">${esc(a.name)}</span></td><td class="num">${a.score}</td><td>${pill(a.level)}</td>
      <td>${a.findings.map((f) => `<span class="tag">${esc(f.title)}</span>`).join(" ")}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">No anomalies in the current market.</div>`;
  } catch (e) { $("#ov-integrity").innerHTML = errBox(e); $("#ov-top").innerHTML = ""; }
}

/* ---------------- anomalies ---------------- */
function renderAnomalies(m) {
  $("#an-scatter").innerHTML = scatter(m.assets);
  bindTips($("#an-scatter"));
  const sig = Object.entries(m.signal_counts);
  $("#an-signals").innerHTML = sig.length ? hbars(sig) + `<div class="mt muted" style="font-size:12px">Median turnover ${m.turnover_median?.toFixed(3)}x · p95 ${m.turnover_p95?.toFixed(3)}x across ${m.universe} assets.</div>` : `<div class="empty">No signals.</div>`;
  const f = $("#an-filter").value;
  const rows = m.assets.filter((a) => f === "all" || (f === "flagged" ? a.findings.length : ["high", "critical"].includes(a.level)));
  $("#an-count").textContent = `${rows.length} shown`;
  $("#an-table").innerHTML = rows.length ? `<table><thead><tr><th class="num">Rank</th><th>Asset</th><th class="num">Price</th><th class="num">24h</th><th class="num">Market cap</th>
    <th class="num">Volume 24h</th><th class="num">Turnover</th><th class="num">Score</th><th>Level</th><th>Signals</th></tr></thead><tbody>
    ${rows.slice(0, 300).map((a) => `<tr><td class="num">${a.rank ?? ""}</td><td><span class="sym">${esc(a.symbol)}</span> <span class="muted">${esc(a.name)}</span></td>
      <td class="num">${usd(a.price)}</td><td class="num ${pctCls(a.pct_24h)}">${pct(a.pct_24h)}</td><td class="num">${usd(a.market_cap)}</td><td class="num">${usd(a.volume_24h)}</td>
      <td class="num">${a.turnover != null ? a.turnover.toFixed(3) + "x" : "—"}</td><td class="num">${a.score}</td><td>${pill(a.level)}</td>
      <td>${a.findings.map((x) => `<span class="tag" title="${esc(x.detail)}">${esc(x.title)}</span>`).join(" ") || '<span class="faint">—</span>'}</td></tr>`).join("")}
    </tbody></table>` : `<div class="empty">No assets match the filter.</div>`;
}
async function runAnomalies() {
  const btn = $("#an-run"); btn.disabled = true;
  $("#an-table").innerHTML = `<div class="empty"><span class="spinner"></span>Scanning…</div>`;
  try { renderAnomalies(await getMarket(Number($("#an-limit").value))); }
  catch (e) { $("#an-table").innerHTML = errBox(e); }
  btn.disabled = false;
}
$("#an-run").onclick = () => { marketCache = null; runAnomalies(); };
$("#an-filter").onchange = () => marketCache && renderAnomalies(marketCache);

/* ---------------- token scanner ---------------- */
async function doSearch() {
  const q = $("#sc-q").value.trim();
  if (!q) return;
  $("#sc-report").innerHTML = "";
  $("#sc-results").innerHTML = loading("Searching DEX tokens");
  try {
    const r = await api(`/api/search?q=${encodeURIComponent(q)}`);
    if (!r.results.length) { $("#sc-results").innerHTML = `<div class="card empty">No tokens found for “${esc(q)}”.</div>`; return; }
    $("#sc-results").innerHTML = `<div class="card"><h3>Search results <span class="sub">click a token to run a full risk scan</span></h3><div class="tbl-wrap"><table>
      <thead><tr><th>Token</th><th>Chain</th><th>Contract</th><th class="num">Price</th><th class="num">Liquidity</th><th class="num">Volume 24h</th><th>CMC listed</th></tr></thead><tbody>
      ${r.results.map((t) => `<tr class="click" data-plat="${esc(t.platform_slug)}" data-addr="${esc(t.address)}">
        <td><div class="tokcell">${safeImg(t.logo)}<span><span class="sym">${esc(t.symbol)}</span> <span class="muted">${esc(t.name)}</span></span></div></td>
        <td>${esc(t.platform)}</td><td class="addr">${esc(short(t.address))}</td><td class="num">${usd(t.price)}</td><td class="num">${usd(t.liquidity_usd)}</td>
        <td class="num">${usd(t.volume_24h)}</td><td>${t.threat ? pill("critical") + " known scam" : t.cmc_id ? `<span class="pill official">#${esc(t.cmc_id)}</span>` : '<span class="faint">no</span>'}</td></tr>`).join("")}
      </tbody></table></div></div>`;
    $$("#sc-results tr.click").forEach((tr) => tr.onclick = () => scanToken(tr.dataset.plat, tr.dataset.addr));
  } catch (e) { $("#sc-results").innerHTML = errBox(e); }
}
async function scanToken(platform, address) {
  $("#sc-report").innerHTML = loading("Running token risk scan (5 API calls)");
  $("#sc-report").scrollIntoView({ behavior: "smooth", block: "start" });
  try {
    const r = await api(`/api/token/scan?platform=${encodeURIComponent(platform)}&address=${encodeURIComponent(address)}`);
    const t = r.token, fl = t.flow_24h, sec = r.security, hc = r.holder_concentration || {};
    const tot = (fl.buys + fl.sells) || 1;
    $("#sc-report").innerHTML = `<div class="grid g12 mt">
      <div class="card"><div class="scorebox">${gauge(r.score, r.level)}<div>
        <div class="tokcell" style="font-size:17px">${safeImg(t.logo)}<b>${esc(t.name)}</b>&nbsp;<span class="muted">${esc(t.symbol)}</span></div>
        <div class="addr mt">${esc(t.address)}</div><div class="muted">${esc(t.platform)}</div>
        ${r.identity ? `<div class="mt">${r.identity.verdict.startsWith("official")
          ? `<span class="pill official">✓ official ${esc(r.identity.matches_asset)}</span>`
          : r.identity.verdict === "likely_impersonator" ? `<span class="pill suspect">✗ likely impersonates ${esc(r.identity.matches_asset)}</span>`
          : r.identity.verdict === "unverified_lookalike" ? `<span class="pill medium">⚠ not an official ${esc(r.identity.matches_asset)} contract</span>`
          : `<span class="pill other">ticker shared with ${esc(r.identity.matches_asset)}</span>`}</div>` : ""}
        ${r.established ? '<div class="mt"><span class="pill info">established asset</span></div>' : ""}
        <div class="report-links mt" data-kind="token_scan"></div></div></div>
        <dl class="facts mt">
          <dt>Price</dt><dd>${usd(t.price)} <span class="${pctCls(t.pct_24h)}">${pct(t.pct_24h, true)}</span></dd>
          <dt>Market cap</dt><dd>${usd(t.market_cap)}</dd><dt>Liquidity</dt><dd>${usd(t.liquidity_usd)}</dd>
          <dt>Volume 24h</dt><dd>${usd(t.volume_24h)}</dd><dt>Holders</dt><dd>${int(t.holders)}</dd>
          <dt>Age</dt><dd>${t.age_days != null ? (t.age_days < 2 ? (t.age_days * 24).toFixed(1) + " hours" : Math.round(t.age_days).toLocaleString() + " days") : "—"}</dd>
          <dt>Top-10 holders</dt><dd>${hc.top10_share != null ? (hc.top10_share * 100).toFixed(1) + "%" : "—"}</dd>
          <dt>Owner</dt><dd class="addr">${esc(t.owner || "—")}</dd>
        </dl>
        <h3 class="mt">24h order flow</h3>
        <div class="flowbar"><div class="b" style="width:${(fl.buys / tot) * 100}%"></div><div class="s" style="width:${(fl.sells / tot) * 100}%"></div></div>
        <div class="legend"><span><i style="background:var(--ok)"></i>${int(fl.buys)} buys · ${int(fl.unique_buyers)} buyers</span><span><i style="background:var(--critical)"></i>${int(fl.sells)} sells · ${int(fl.unique_sellers)} sellers</span></div>
      </div>
      <div class="card"><h3>Risk findings <span class="sub">raw ${r.raw_score} → final ${r.score}</span></h3>${findingsList(r.findings)}
        ${sec ? `<h3 class="mt">Contract security <span class="sub">${sec.checks_flagged}/${sec.checks_total} checks flagged · source ${esc(sec.source || "CMC")}</span></h3>
          <div class="tags">${[["Level", sec.level], ["Honeypot", sec.honeypot], ["Rug-pull", sec.rug_pull], ["Fake token", sec.fake_token], ["Buy tax", sec.buy_tax], ["Sell tax", sec.sell_tax]]
            .map(([k, v]) => `<span class="tag">${k}: <b>${esc(v ?? "—")}</b></span>`).join("")}</div>` : ""}
        ${r.pools.length ? `<h3 class="mt">Liquidity pools <span class="sub">top pool holds ${r.top_pool_share != null ? Math.round(r.top_pool_share * 100) + "%" : "—"}</span></h3>
          <div class="tbl-wrap"><table><thead><tr><th>Pair</th><th>DEX</th><th class="num">Liquidity</th><th class="num">Volume 24h</th></tr></thead><tbody>
          ${r.pools.map((p) => `<tr><td>${esc(p.pair)}</td><td>${esc(p.dex)}</td><td class="num">${usd(p.liquidity_usd)}</td><td class="num">${usd(p.volume_24h)}</td></tr>`).join("")}</tbody></table></div>` : ""}
        ${errorsNote(r)}
      </div></div>`;
    reportLinks("token_scan");
  } catch (e) { $("#sc-report").innerHTML = errBox(e); }
}
$("#sc-search").onclick = doSearch;
$("#sc-q").onkeydown = (e) => e.key === "Enter" && doSearch();
$("#sc-scan").onclick = () => { const a = $("#sc-addr").value.trim(); if (a) { $("#sc-results").innerHTML = ""; scanToken($("#sc-plat").value, a); } };

/* ---------------- impersonation ---------------- */
const VERDICT = { likely_impersonator: ["suspect", "Likely impersonator"], unverified_lookalike: ["medium", "Unverified look-alike"], unverified_deployment: ["other", "Unverified (deep liquidity)"], other_listed_asset: ["other", "Other listed asset"], official_variant: ["variant", "Official (variant)"], official: ["official", "Official"] };
async function runImpersonation(sym) {
  sym = (sym || $("#im-sym").value).trim();
  if (!sym) return;
  $("#im-sym").value = sym.toUpperCase();
  $("#im-out").innerHTML = loading(`Resolving ${sym.toUpperCase()} and searching every chain`);
  try {
    const r = await api(`/api/impersonation?symbol=${encodeURIComponent(sym)}`);
    const t = r.target, c = r.counts;
    const showOfficial = $("#im-out").dataset.showOfficial === "1";
    const rows = r.candidates.filter((x) => showOfficial || !x.verdict.startsWith("official"));
    $("#im-out").innerHTML = `<div class="grid g4">
      <div class="card kpi"><div class="l">Canonical asset</div><div class="tokcell">${safeImg(t.logo)}<div class="v" style="font-size:19px">${esc(t.symbol)}</div></div><div class="d muted">${esc(t.name)} · CMC rank #${esc(t.rank)} · ${t.official_contracts} contracts</div></div>
      <div class="card kpi"><div class="l">Likely impersonators</div><div class="v down">${c.likely_impersonator || 0}</div><div class="d muted">+ ${c.unverified_lookalike || 0} unverified look-alikes to review</div></div>
      <div class="card kpi"><div class="l">Other look-alikes</div><div class="v">${(c.other_listed_asset || 0) + (c.unverified_deployment || 0)}</div><div class="d muted">${c.other_listed_asset || 0} CMC-listed · ${c.unverified_deployment || 0} unverified</div></div>
      <div class="card kpi"><div class="l">Official deployments found</div><div class="v up">${(c.official || 0) + (c.official_variant || 0)}</div></div></div>
      <div class="notice info mt">Screening, not an accusation. <b>Likely impersonator</b> requires evidence beyond a shared ticker (spoofed characters, copied CMC logo or official website, threat-feed match, or a claimed market cap over 1000× liquidity). <b>Unverified look-alike</b> means the contract is not in CMC's official list; projects sometimes deploy on chains CMC has not mapped yet, so verify with the project.</div>
      <div class="card mt"><h3>Candidates <span class="sub"><label><input type="checkbox" id="im-off" ${showOfficial ? "checked" : ""}> show official deployments</label></span></h3>
      ${rows.length ? `<div class="tbl-wrap"><table><thead><tr><th>Verdict</th><th>Token</th><th>Chain</th><th>Contract</th><th>Match</th><th class="num">Liquidity</th><th class="num">Mkt cap (claimed)</th><th class="num">Score</th><th>Signals</th></tr></thead><tbody>
        ${rows.map((x) => `<tr><td><span class="pill ${VERDICT[x.verdict][0]}">${VERDICT[x.verdict][1]}</span></td>
          <td><div class="tokcell">${safeImg(x.logo)}<span><span class="sym">${esc(x.symbol)}</span> <span class="muted">${esc(x.name)}</span></span></div></td>
          <td>${esc(x.platform)}</td><td class="addr" title="${esc(x.address)}">${esc(short(x.address))}</td><td>${esc(x.symbol_match || x.name_match || "")}</td>
          <td class="num">${usd(x.liquidity_usd)}</td><td class="num">${usd(x.market_cap)}</td><td class="num">${x.score}</td>
          <td>${x.findings.map((f) => `<span class="tag" title="${esc(f.detail)}">${esc(f.title)}</span>`).join(" ")}</td></tr>`).join("")}</tbody></table></div>`
        : `<div class="empty">No look-alike tokens found.</div>`}</div>`;
    $("#im-off").onchange = (e) => { $("#im-out").dataset.showOfficial = e.target.checked ? "1" : "0"; runImpersonation(sym); };
    reportLinks("impersonation");
  } catch (e) { $("#im-out").innerHTML = errBox(e); }
}
$("#im-chips").innerHTML = ["USDT", "USDC", "PEPE", "SOL", "TRUMP"].map((s) => `<button class="chip" data-sym="${s}">${s}</button>`).join(" ");
$("#im-chips").onclick = (e) => { const b = e.target.closest("[data-sym]"); if (b) runImpersonation(b.dataset.sym); };
$("#im-run").onclick = () => runImpersonation();
$("#im-sym").onkeydown = (e) => e.key === "Enter" && runImpersonation();

/* ---------------- brand protection ---------------- */
$("#br-run").onclick = async () => {
  const btn = $("#br-run"); btn.disabled = true;
  $("#br-out").innerHTML = loading("Scanning watchlist");
  try {
    const r = await api(`/api/brand-protection?symbols=${encodeURIComponent($("#br-syms").value)}`);
    $("#br-out").innerHTML = `<div class="grid g3">${r.watchlist.map((w) => {
      const n = w.counts.likely_impersonator || 0, nr = w.counts.unverified_lookalike || 0;
      return `<div class="card"><h3><span>${esc(w.symbol)} <span class="sub">${esc(w.target.name)}</span></span>${pill(n ? "high" : nr ? "medium" : "low")}</h3>
        <div class="kpi"><div class="v ${n ? "down" : "up"}">${n}</div><div class="l">likely impersonators · ${nr} to review · max score ${scoreTxt(w.max_score)}</div></div>
        ${w.top_suspects.map((s) => `<div class="finding mt" style="grid-template-columns:6px 1fr auto"><div class="bar" style="background:${LEVEL_COLOR[s.level]}"></div>
          <div><div class="t">${esc(s.symbol)} <span class="muted">${esc(s.name)}</span></div><div class="x">${esc(s.platform)} · <span class="addr">${esc(short(s.address))}</span></div>
          <div class="x">${s.findings.map((f) => esc(f.title)).join(" · ")}</div></div><div class="p">${scoreTxt(s.score)}</div></div>`).join("")}
      </div>`;
    }).join("")}</div>${errorsNote(r)}`;
    reportLinks("brand_protection");
  } catch (e) { $("#br-out").innerHTML = errBox(e); }
  btn.disabled = false;
};

/* ---------------- new launches ---------------- */
$("#nl-run").onclick = async () => {
  $("#nl-out").innerHTML = loading("Fetching new DEX launches");
  try {
    const r = await api(`/api/new-launches?platform_ids=${encodeURIComponent($("#nl-chain").value)}`);
    if (r.plan_required) {
      $("#nl-out").innerHTML = `<div class="notice">This view uses <span class="mono">POST /v1/dex/new/list</span>, which requires the CoinMarketCap <b>Startup</b> tier.
        Hackathon participants get it free: register on DoraHacks with the email of your CoinMarketCap account and your existing key is upgraded automatically.</div>`;
      return;
    }
    $("#nl-out").innerHTML = `<div class="card"><div class="tbl-wrap"><table><thead><tr><th>Token</th><th>Chain</th><th>Source</th><th>Age</th><th class="num">Liquidity</th><th class="num">Mkt cap</th>
      <th class="num">Holders</th><th class="num">Score</th><th>Level</th><th>Top signals</th></tr></thead><tbody>
      ${r.tokens.map((x) => { const t = x.token; return `<tr class="click" data-plat="${esc((t.platform || "").toLowerCase())}" data-addr="${esc(t.address)}">
        <td><div class="tokcell">${safeImg(t.logo)}<span><span class="sym">${esc(t.symbol)}</span> <span class="muted">${esc(t.name)}</span></span></div></td>
        <td>${esc(t.platform)}</td><td>${esc(t.source || "")}</td><td>${t.age_days != null ? (t.age_days * 24).toFixed(1) + "h" : "—"}</td>
        <td class="num">${usd(t.liquidity_usd)}</td><td class="num">${usd(t.market_cap)}</td><td class="num">${int(t.holders)}</td><td class="num">${x.score}</td><td>${pill(x.level)}</td>
        <td>${x.findings.slice(0, 3).map((f) => `<span class="tag">${esc(f.title)}</span>`).join(" ")}</td></tr>`; }).join("")}</tbody></table></div></div>`;
    $$("#nl-out tr.click").forEach((tr) => tr.onclick = () => { show("scanner"); scanToken(tr.dataset.plat, tr.dataset.addr); });
    reportLinks("new_launches");
  } catch (e) { $("#nl-out").innerHTML = errBox(e); }
};

/* ---------------- evidence ---------------- */
async function loadEvidence() {
  try {
    const r = await (await fetch("/api/calls")).json();
    const u = r.usage;
    $("#ev-kpis").innerHTML = [["Requests this session", u.total_calls], ["Credits used", u.credits_used], ["Distinct endpoints", Object.keys(u.endpoints).length],
      ["Served from cache", u.by_source.cache || 0]].map(([l, v]) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${v}</div></div>`).join("");
    $("#ev-endpoints").innerHTML = hbars(Object.entries(u.endpoints).sort((a, b) => b[1] - a[1])) || `<div class="empty">No calls yet.</div>`;
    $("#ev-log").innerHTML = r.calls.length ? `<table><thead><tr><th>Time (UTC)</th><th>Request</th><th>Source</th><th>HTTP</th><th class="num">Credits</th><th class="num">ms</th><th>CMC timestamp</th></tr></thead><tbody>
      ${r.calls.slice(0, 200).map((c) => `<tr><td class="mono">${esc(c.ts.slice(11, 19))}</td><td><span class="mono">${esc(c.method)} ${esc(c.endpoint)}</span>
        <div class="addr">${esc(JSON.stringify(c.params))}</div>${c.note ? `<div class="faint" style="font-size:11px">${esc(c.note)}</div>` : ""}</td>
        <td><span class="src ${esc(c.source)}">${esc(c.source)}</span></td><td>${esc(c.http_status ?? "")}${c.error_code && c.error_code !== "0" ? ` <span class="down">err ${esc(c.error_code)}</span>` : ""}</td>
        <td class="num">${esc(c.credit_count ?? "")}</td><td class="num">${esc(c.elapsed_ms)}</td><td class="mono">${esc(c.cmc_timestamp || "")}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">No API calls yet — open another view.</div>`;
  } catch (e) { $("#ev-log").innerHTML = errBox(e); }
}

const INIT = { overview: initOverview, anomalies: runAnomalies };
refreshStatus();
window.addEventListener("hashchange", () => { const v = location.hash.slice(1); if (v in VIEWS) show(v); });
const startView = location.hash.slice(1);
show(startView in VIEWS ? startView : "overview");
