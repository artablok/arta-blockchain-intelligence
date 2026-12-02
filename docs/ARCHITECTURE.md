# Architecture

```
            ┌───────────────────────── Browser ─────────────────────────┐
            │  Dashboard (vanilla JS, SVG charts, no build step)        │
            └───────────────▲───────────────────────────┬───────────────┘
                            │ JSON                      │ /api/report/{kind}?fmt=html|md|json
            ┌───────────────┴───────────────────────────▼───────────────┐
            │  FastAPI  (arta_intel/web/app.py)                         │
            │  /api/overview  /api/market/scan  /api/token/scan          │
            │  /api/search  /api/impersonation  /api/brand-protection    │
            │  /api/new-launches  /api/calls  /api/status                │
            └───────────────▲───────────────────────────────────────────┘
                            │
            ┌───────────────┴──────────── Intel service ─────────────────┐
            │  orchestrates calls, attaches `api_calls` evidence to      │
            │  every result (thread-local call collector)                │
            └──────┬─────────────────┬──────────────────┬────────────────┘
                   │                 │                  │
     ┌─────────────▼───┐  ┌──────────▼─────────┐  ┌─────▼────────────────┐
     │ analysis/market │  │ analysis/token_risk│  │ analysis/            │
     │ robust z-scores │  │ explainable score  │  │ impersonation        │
     └─────────────────┘  └────────────────────┘  │ skeletons, OSA dist. │
                                                  └──────────────────────┘
                   │
     ┌─────────────▼──────────────── CMCClient ───────────────────────────┐
     │ source: live (key) │ keyless (/public-api) │ replay (snapshots)    │
     │ disk cache + TTL · rate limiter · 429 backoff · plan detection     │
     │ graceful fallback: stale cache → recorded snapshot                 │
     │ call log (endpoint, params, source, HTTP, credits, CMC timestamp)  │
     └────────────────────────────────────────────────────────────────────┘
                   │
           pro-api.coinmarketcap.com
```

## Design decisions

**One client, three sources.** The CMC Keyless Public API returns the same JSON envelope as the keyed
Pro API, so the client only switches the base path (`/public-api`) and the header. Recorded snapshots use the same
envelope too. That gives us offline demos, deterministic tests and a working fallback, with no special-casing
in the analysis code. Recordings stay on the operator's machine (`demo/snapshots/` is git-ignored) because the CMC API
Terms of Use do not allow redistributing CoinMarketCap content. Tests use synthetic fixtures with the same shapes.

**Credits are a budget.** The Basic plan is 15,000 credits/month. The client caches every response on disk with
a TTL (metadata such as `/v2/cryptocurrency/info` for 24h, security checks for 1h, prices for 5 min), rate-limits itself
below the plan limit, and backs off on HTTP 429 or `error_code` 1008. On anonymous-quota error 1022 it stops retrying
immediately. A full token scan costs 5–7 credits the first time and 0 within the TTL.

**Explainability over black boxes.** Every score is the sum of `Finding` objects
(`code, title, severity, points, detail, evidence`). The UI, the reports and the JSON API all show the same findings,
so a compliance analyst can defend a decision. The weights live in one place per module and are easy to tune per customer.

**Robust statistics.** Market data is heavy-tailed. The anomaly scanner uses the Iglewicz–Hoaglin modified z-score
(`0.6745·(x−median)/MAD`, threshold 3.5) on log turnover and on 24h returns, so several extreme assets do not mask
each other the way they would with mean/stddev.

**Evidence tiers before accusations.** A shared ticker is never enough to call a token an impersonator:
projects deploy on chains CMC has not mapped yet, and bridges mint wrapped copies. Unlisted look-alikes become
`likely_impersonator` only with independent evidence (copied CMC logo or official website, mixed-script spoofing,
threat-feed match, or an exact ticker with under $10k liquidity behind a claimed cap over 1000× liquidity). Otherwise
they are `unverified_lookalike`, scored at 60% and worded as "verify before trading". Every report and the dashboard
state that scores are screening signals, not findings of wrongdoing.

**Identity is a first-class signal.** Most retail scams are not clever contracts. They are tokens that borrow
a trusted name. The token scanner resolves the ticker against CMC (`/v3/cryptocurrency/quotes/latest` →
highest-ranked asset → `/v2/cryptocurrency/info` contract list) and flags contracts that use a listed asset's ticker
without being one of its deployments. Deep-liquidity unmapped contracts are classed as `unverified_deployment`
rather than scams. Bridged stablecoins on NEAR and similar chains are the usual case.

**Security.** The key comes from the environment and is only ever placed in a request header. The call log stores
endpoint and query parameters only. All API-sourced strings are HTML-escaped in the dashboard and reports, and logo
URLs are only rendered when they are `https`.

## Extending

- New signal: add a `Finding` in the relevant `analysis/*` module and a test in `tests/test_analysis.py`.
- New endpoint: add one function to `cmc/endpoints.py`. Keyless availability and Startup-only gating are declared in
  `cmc/client.py` (`KEYLESS`, `STARTUP_ONLY`).
- New data source for threat intelligence: `ARTA_THREAT_FEED_URL` accepts a comma-separated list of JSON feeds.
