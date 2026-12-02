"""Analytical report generation: Markdown, self-contained HTML (print-to-PDF ready) and JSON.

Each report ends with an *API evidence* appendix listing every CoinMarketCap request behind
the numbers (endpoint, parameters, data source, credits, CMC server timestamp).
"""

from __future__ import annotations

import html
import json
from typing import Any

BRAND = "Arta Blockchain Intelligence"
LEVEL_COLORS = {"critical": "#d92d20", "high": "#f04438", "medium": "#f79009", "low": "#12b76a", "none": "#98a2b3", "info": "#667085"}


def _usd(x: Any) -> str:
    if x is None:
        return "—"
    x = float(x)
    for unit, div in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(x) >= div:
            return f"${x / div:,.2f}{unit}"
    if abs(x) >= 1:
        return f"${x:,.2f}"
    return f"${x:.8f}".rstrip("0")


def _score(x: Any) -> str:
    """Risk score exactly as stored (one decimal): 100, 48, 2.5 — same format as the dashboard."""
    if x is None:
        return "—"
    return f"{float(x):g}"


def _pct(x: Any, frac: bool = False) -> str:
    if x is None:
        return "—"
    v = float(x) * (100 if frac else 1)
    return f"{v:+.2f}%"


def title_for(result: dict) -> str:
    k = result.get("kind")
    if k == "token_scan":
        t = result["token"]
        return f"Token Risk Report — {t.get('name')} ({t.get('symbol')}) on {t.get('platform')}"
    if k == "market_scan":
        return f"Market Integrity Report — top {result.get('universe')} assets"
    if k == "impersonation":
        t = result["target"]
        return f"Impersonation Report — {t.get('name')} ({t.get('symbol')})"
    if k == "brand_protection":
        return "Brand Protection Report — watchlist"
    if k == "new_launches":
        return "New DEX Launches — Risk Triage"
    return f"{BRAND} report"


def executive_summary(result: dict) -> list[str]:
    k = result.get("kind")
    out: list[str] = []
    if k == "token_scan":
        t = result["token"]
        out.append(f"Risk score **{result['score']}/100** — level **{result['level'].upper()}**.")
        ident = result.get("identity")
        if ident:
            label = {"official": "an official deployment of", "official_variant": "a CMC-mapped deployment of",
                     "likely_impersonator": "**NOT** an official contract (with independent impersonation evidence) of",
                     "unverified_lookalike": "**not** one of the official contracts of"}.get(ident["verdict"], "unrelated to (shares the ticker of)")
            out.append(f"Identity check: this contract is {label} {ident['matches_asset']} (CMC rank #{ident.get('rank')}).")
        out.append(f"Price {_usd(t['price'])}, market cap {_usd(t['market_cap'])}, liquidity {_usd(t['liquidity_usd'])}, 24h volume {_usd(t['volume_24h'])}.")
        if t.get("holders") is not None:
            out.append(f"{t['holders']:,} holders; token age {t['age_days'] if t['age_days'] is not None else '—'} days.")
        crit = [f["title"] for f in result["findings"] if f["severity"] in ("critical", "high")]
        if crit:
            out.append("Key risks: " + "; ".join(crit[:6]) + ".")
        else:
            out.append("No high-severity risk signals detected.")
    elif k == "market_scan":
        lv = result.get("levels", {})
        out.append(f"Scanned **{result['universe']}** assets; **{result['flagged']}** carry at least one anomaly signal.")
        out.append(f"Critical: {lv.get('critical', 0)}, high: {lv.get('high', 0)}, medium: {lv.get('medium', 0)}.")
        if result.get("turnover_median") is not None:
            out.append(f"Median volume/market-cap turnover {result['turnover_median']:.3f}; 95th percentile {result['turnover_p95']:.3f}.")
        top = [a for a in result["assets"] if a["level"] in ("critical", "high")][:5]
        if top:
            out.append("Top anomalies: " + ", ".join(f"{a['symbol']} ({_score(a['score'])})" for a in top) + ".")
    elif k == "impersonation":
        c = result.get("counts", {})
        t = result["target"]
        out.append(f"Canonical asset: {t['name']} ({t['symbol']}), CMC id {t['id']}, rank #{t.get('rank')}, {t.get('official_contracts')} official contracts.")
        out.append(f"Found {c.get('likely_impersonator', 0)} likely impersonators (independent evidence), {c.get('unverified_lookalike', 0)} unverified look-alikes to review, "
                   f"{c.get('unverified_deployment', 0)} unverified deployments with deep liquidity, "
                   f"{c.get('other_listed_asset', 0)} other listed assets with similar names, "
                   f"{c.get('official', 0) + c.get('official_variant', 0)} official deployments.")
    elif k == "brand_protection":
        for w in result.get("watchlist", []):
            out.append(f"{w['symbol']}: {w['counts'].get('likely_impersonator', 0)} likely impersonators, "
                       f"{w['counts'].get('unverified_lookalike', 0)} unverified look-alikes (max score {_score(w['max_score'])}).")
    elif k == "new_launches":
        toks = result.get("tokens", [])
        hi = [t for t in toks if t["level"] in ("critical", "high")]
        out.append(f"Triaged {len(toks)} new DEX tokens; {len(hi)} rated high or critical risk.")
    return out


# ---------------------------------------------------------------- markdown


def _findings_md(findings: list[dict]) -> list[str]:
    lines = ["| Severity | Signal | Points | Detail |", "|---|---|---:|---|"]
    for f in findings:
        lines.append(f"| {f['severity'].upper()} | {f['title']} | {f['points']:.0f} | {f['detail'].replace('|', '/')} |")
    return lines


def to_markdown(result: dict) -> str:
    L = [f"# {title_for(result)}", "", f"*{BRAND} · generated {result.get('generated_at')} · Data provided by [CoinMarketCap.com](https://coinmarketcap.com) ({result.get('data_source')})*", "",
         "> Risk screening, not an accusation: scores flag patterns that warrant review. They are not proof of fraud or investment advice.", "",
         "## Executive summary", ""]
    L += [f"- {s}" for s in executive_summary(result)]
    k = result.get("kind")
    if k == "token_scan":
        t = result["token"]
        L += ["", "## Token", "", f"- Contract: `{t['address']}` ({t['platform']})", f"- Creator: `{t.get('creator') or '—'}`  Owner: `{t.get('owner') or '—'}`",
              f"- 24h flow: {t['flow_24h']['buys']} buys / {t['flow_24h']['sells']} sells; {t['flow_24h']['unique_buyers']} unique buyers / {t['flow_24h']['unique_sellers']} unique sellers",
              "", "## Risk findings", ""]
        L += _findings_md(result["findings"])
        if result.get("security"):
            s = result["security"]
            L += ["", "## Contract security", "", f"- Security level: **{s.get('level')}**, {s['checks_flagged']}/{s['checks_total']} checks flagged",
                  f"- Buy tax {s.get('buy_tax')}, sell tax {s.get('sell_tax')}; honeypot: {s.get('honeypot')}; rug-pull: {s.get('rug_pull')}"]
        if result.get("pools"):
            L += ["", "## Liquidity pools", "", "| Pool | DEX | Pair | Liquidity | 24h volume |", "|---|---|---|---:|---:|"]
            for p in result["pools"]:
                L.append(f"| `{(p['address'] or '')[:10]}…` | {p['dex']} | {p['pair']} | {_usd(p['liquidity_usd'])} | {_usd(p['volume_24h'])} |")
    elif k == "market_scan":
        L += ["", "## Signal frequency", "", "| Signal | Assets |", "|---|---:|"]
        L += [f"| {c} | {n} |" for c, n in result["signal_counts"].items()]
        L += ["", "## Flagged assets", "", "| Rank | Asset | Score | Level | Signals |", "|---:|---|---:|---|---|"]
        for a in [a for a in result["assets"] if a["findings"]][:50]:
            L.append(f"| {a['rank']} | {a['name']} ({a['symbol']}) | {_score(a['score'])} | {a['level']} | {'; '.join(f['title'] for f in a['findings'])} |")
    elif k == "impersonation":
        L += ["", "## Candidates", "", "| Verdict | Token | Chain | Address | Liquidity | Score | Signals |", "|---|---|---|---|---:|---:|---|"]
        for c in result["candidates"]:
            L.append(f"| {c['verdict']} | {c['name']} ({c['symbol']}) | {c['platform']} | `{c['address']}` | {_usd(c['liquidity_usd'])} | {_score(c['score'])} | "
                     f"{'; '.join(f['title'] for f in c['findings'])} |")
    elif k == "brand_protection":
        for w in result["watchlist"]:
            L += ["", f"## {w['symbol']}", ""]
            for s in w["top_suspects"]:
                L.append(f"- **{s['name']} ({s['symbol']})** on {s['platform']} `{s['address']}` — score {_score(s['score'])}: {'; '.join(f['title'] for f in s['findings'])}")
    elif k == "new_launches":
        L += ["", "| Token | Chain | Liquidity | Holders | Score | Top signals |", "|---|---|---:|---:|---:|---|"]
        for r in result["tokens"]:
            t = r["token"]
            L.append(f"| {t['name']} ({t['symbol']}) | {t['platform']} | {_usd(t['liquidity_usd'])} | {t.get('holders') or '—'} | {_score(r['score'])} | "
                     f"{'; '.join(f['title'] for f in r['findings'][:3])} |")
    L += ["", "## Methodology", "", METHODOLOGY, "", "## API evidence", "", "| Endpoint | Source | HTTP | Credits | CMC timestamp |", "|---|---|---|---:|---|"]
    for c in result.get("api_calls", []):
        L.append(f"| `{c['method']} {c['endpoint']}` | {c['source']} | {c.get('http_status') or ''} | {c.get('credit_count') or 0} | {c.get('cmc_timestamp') or ''} |")
    L += ["", DISCLAIMER, "", f"*{BRAND} · © 2026 Arta Blockchain. All rights reserved. · https://artablockchain.in/*", ""]
    return "\n".join(L)


METHODOLOGY = (
    "Scores are additive and explainable: each signal contributes the points shown, capped at 100. "
    "Market anomalies use robust (median/MAD) z-scores across the scanned universe so that outliers do not mask each other. "
    "Token risk combines contract security checks (CMC DEX security endpoint), liquidity depth and distribution, 24h buy/sell flow, "
    "holder base and concentration, token age, and Arta Blockchain threat intelligence. Established assets (>10k holders, >$1M liquidity) "
    "receive a 50% adjustment unless a hard-fail signal (honeypot, fake token, no sells, known scam) is present."
)
DISCLAIMER = ("*This report is generated automatically from CoinMarketCap API data for risk-screening purposes. "
              "It is not investment advice and not a finding of wrongdoing: signals indicate patterns that warrant review, "
              "not proof of fraud. Verify contracts with the project's official channels. Data provided by CoinMarketCap.com.*")


# ---------------------------------------------------------------- html

CSS = """
:root{--bg:#0b1020;--panel:#121a2e;--line:#22304d;--text:#e6ebf5;--muted:#93a1bd;--accent:#3e7bfa}
*{box-sizing:border-box}body{margin:0;font:14px/1.55 Inter,Segoe UI,system-ui,sans-serif;background:#fff;color:#101828}
.wrap{max-width:1040px;margin:0 auto;padding:40px 36px}
header{border-bottom:3px solid #101828;padding-bottom:16px;margin-bottom:24px}
.brand{font-weight:700;letter-spacing:.08em;text-transform:uppercase;font-size:12px;color:#3e7bfa}
h1{font-size:26px;margin:6px 0 4px}h2{font-size:17px;margin:28px 0 10px;border-bottom:1px solid #e4e7ec;padding-bottom:6px}
.meta{color:#667085;font-size:12px}
.score{display:inline-flex;align-items:center;gap:12px;padding:10px 16px;border-radius:10px;color:#fff;font-weight:700;font-size:18px}
ul.sum li{margin:4px 0}
table{width:100%;border-collapse:collapse;font-size:12.5px;margin:8px 0}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #eaecf0;vertical-align:top}
th{background:#f9fafb;font-weight:600;color:#344054}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;color:#fff;font-size:11px;font-weight:600;text-transform:uppercase}
code{font:11.5px ui-monospace,Consolas,monospace;word-break:break-all}
.foot{margin-top:28px;color:#667085;font-size:11.5px}
@media print{.wrap{padding:0}h2{break-after:avoid}tr{break-inside:avoid}}
"""


def _pill(level: str) -> str:
    return f'<span class="pill" style="background:{LEVEL_COLORS.get(level, "#667085")}">{html.escape(level)}</span>'


def _md_inline(s: str) -> str:
    s = html.escape(s)
    parts = s.split("**")
    return "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))


def to_html(result: dict) -> str:
    e = html.escape
    k = result.get("kind")
    body: list[str] = []
    if k == "token_scan":
        body.append(f'<div class="score" style="background:{LEVEL_COLORS[result["level"]]}">{_score(result["score"])}/100 · {result["level"].upper()}</div>')
    body.append("<h2>Executive summary</h2><ul class='sum'>" + "".join(f"<li>{_md_inline(s)}</li>" for s in executive_summary(result)) + "</ul>")

    def table(head: list[str], rows: list[list[str]], num_cols: set[int] = set()) -> str:
        h = "".join(f"<th class='{'num' if i in num_cols else ''}'>{e(x)}</th>" for i, x in enumerate(head))
        r = "".join("<tr>" + "".join(f"<td class='{'num' if i in num_cols else ''}'>{c}</td>" for i, c in enumerate(row)) + "</tr>" for row in rows)
        return f"<table><thead><tr>{h}</tr></thead><tbody>{r}</tbody></table>"

    if k == "token_scan":
        t = result["token"]
        body.append("<h2>Token</h2>" + table(["Field", "Value"], [
            ["Contract", f"<code>{e(t['address'] or '')}</code> ({e(t['platform'] or '')})"],
            ["Price / Market cap", f"{_usd(t['price'])} / {_usd(t['market_cap'])}"],
            ["Liquidity / 24h volume", f"{_usd(t['liquidity_usd'])} / {_usd(t['volume_24h'])}"],
            ["Holders / Age", f"{t['holders'] if t['holders'] is not None else '—'} / {t['age_days'] if t['age_days'] is not None else '—'} days"],
            ["24h flow", f"{t['flow_24h']['buys']} buys · {t['flow_24h']['sells']} sells · {t['flow_24h']['unique_buyers']} buyers · {t['flow_24h']['unique_sellers']} sellers"],
            ["Creator / Owner", f"<code>{e(t.get('creator') or '—')}</code> / <code>{e(t.get('owner') or '—')}</code>"],
        ]))
        body.append("<h2>Risk findings</h2>" + table(["Severity", "Signal", "Points", "Detail"],
                    [[_pill(f["severity"]), e(f["title"]), f"{f['points']:.0f}", e(f["detail"])] for f in result["findings"]], {2}))
        if result.get("pools"):
            body.append("<h2>Liquidity pools</h2>" + table(["Pool", "DEX", "Pair", "Liquidity", "24h volume"],
                        [[f"<code>{e((p['address'] or '')[:14])}…</code>", e(p["dex"] or ""), e(p["pair"]), _usd(p["liquidity_usd"]), _usd(p["volume_24h"])] for p in result["pools"]], {3, 4}))
    elif k == "market_scan":
        body.append("<h2>Signal frequency</h2>" + table(["Signal", "Assets"], [[e(c), str(n)] for c, n in result["signal_counts"].items()], {1}))
        rows = [[str(a["rank"]), f"{e(a['name'])} <b>{e(a['symbol'])}</b>", _usd(a["market_cap"]), f"{a['turnover']:.3f}" if a["turnover"] is not None else "—",
                 f"{_score(a['score'])}", _pill(a["level"]), e("; ".join(f["title"] for f in a["findings"]))]
                for a in result["assets"] if a["findings"]][:60]
        body.append("<h2>Flagged assets</h2>" + table(["Rank", "Asset", "Mkt cap", "Turnover", "Score", "Level", "Signals"], rows, {0, 2, 3, 4}))
    elif k == "impersonation":
        rows = [[e(c["verdict"].replace("_", " ")), f"{e(c['name'] or '')} <b>{e(c['symbol'] or '')}</b>", e(c["platform"] or ""), f"<code>{e(c['address'])}</code>",
                 _usd(c["liquidity_usd"]), f"{_score(c['score'])}", e("; ".join(f["title"] for f in c["findings"]))] for c in result["candidates"]]
        body.append("<h2>Candidates</h2>" + table(["Verdict", "Token", "Chain", "Address", "Liquidity", "Score", "Signals"], rows, {4, 5}))
    elif k == "brand_protection":
        for w in result["watchlist"]:
            rows = [[f"{e(s['name'] or '')} <b>{e(s['symbol'] or '')}</b>", e(s["platform"] or ""), f"<code>{e(s['address'])}</code>", f"{_score(s['score'])}",
                     e("; ".join(f["title"] for f in s["findings"]))] for s in w["top_suspects"]]
            body.append(f"<h2>{e(w['symbol'])}</h2>" + (table(["Token", "Chain", "Address", "Score", "Signals"], rows, {3}) if rows else "<p>No unverified look-alikes found.</p>"))
    elif k == "new_launches":
        rows = [[f"{e(r['token']['name'] or '')} <b>{e(r['token']['symbol'] or '')}</b>", e(r["token"]["platform"] or ""), _usd(r["token"]["liquidity_usd"]),
                 str(r["token"].get("holders") or "—"), f"{_score(r['score'])}", _pill(r["level"]), e("; ".join(f["title"] for f in r["findings"][:3]))] for r in result["tokens"]]
        body.append("<h2>Tokens</h2>" + table(["Token", "Chain", "Liquidity", "Holders", "Score", "Level", "Top signals"], rows, {2, 3, 4}))

    body.append(f"<h2>Methodology</h2><p>{e(METHODOLOGY)}</p>")
    calls = result.get("api_calls", [])
    body.append("<h2>API evidence</h2>" + table(["Endpoint", "Params", "Source", "HTTP", "Credits", "CMC timestamp"],
                [[f"<code>{e(c['method'])} {e(c['endpoint'])}</code>", f"<code>{e(json.dumps(c.get('params') or {}))[:120]}</code>", e(c["source"]),
                  str(c.get("http_status") or ""), str(c.get("credit_count") or 0), e(c.get("cmc_timestamp") or "")] for c in calls], {4}))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(title_for(result))}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body><div class="wrap">
<header><div class="brand">{BRAND}</div><h1>{e(title_for(result))}</h1>
<div class="meta">Generated {e(result.get('generated_at') or '')} · Data provided by <a href="https://coinmarketcap.com">CoinMarketCap.com</a> ({e(result.get('data_source') or '')})</div>
<p class="meta"><b>Risk screening, not an accusation:</b> scores flag patterns that warrant review. They are not proof of fraud or investment advice.</p></header>
{''.join(body)}
<p class="foot">{e(DISCLAIMER.strip('*'))}</p>
<p class="foot">{BRAND} · © 2026 Arta Blockchain. All rights reserved. · <a href="https://artablockchain.in/">artablockchain.in</a></p></div></body></html>"""


def to_json(result: dict) -> str:
    return json.dumps(result, indent=2, default=str)
