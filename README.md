# Arta Blockchain Intelligence

[![tests](https://github.com/artablok/arta-blockchain-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/artablok/arta-blockchain-intelligence/actions/workflows/ci.yml)

**Market-integrity and token-risk analytics on the CoinMarketCap API.**
Spot abnormal turnover, de-pegs and price shocks across the market, score any DEX token for rug and honeypot
risk, and find unofficial tokens that copy a real asset's ticker, name, logo or website, each backed by
an audit trail of the CoinMarketCap requests behind every number.

> Built for the **CoinMarketCap API Hackathon 2026 (Round 2)** · Track: **Data and Visualisation** ·
> submissions close **9 December 2026, 23:59 UTC** · By **Arta Blockchain** ([artablockchain.in](https://artablockchain.in/)) · `#BuildwithCMC`
>
> Data provided by [CoinMarketCap.com](https://coinmarketcap.com).

---

## Hackathon submission

| | |
|---|---|
| Status | Submitted · **Under Review** |
| Track | Data and Visualisation |
| DoraHacks BUIDL | https://dorahacks.io/build/53003 |
| Demo video (2 min) | https://youtu.be/0uoQFdcge58 |
| Submission post on X | https://x.com/BlockchainArta/status/2128195633328648442 |
| Repository | https://github.com/artablok/arta-blockchain-intelligence |

## Why

Retail users lose money to the same patterns over and over: a token that can be bought but never sold,
a "USDT" airdropped into a wallet that is not Tether, a coin whose volume is ten times its market cap.
The data needed to spot all of these is already in the CoinMarketCap API. CEX market data, DEX
liquidity, order flow, holders and contract-security checks all come from one API, under one key.
Arta turns that data into explainable risk signals that a wallet user, exchange listing team or community
moderator can act on in seconds.

## What it does

| Module | What you get | CMC endpoints |
|---|---|---|
| **Market Overview** | Total cap, volume, dominance, Fear & Greed (30-day), Altcoin Season, CMC100 | `/v1/global-metrics/quotes/latest`, `/v3/fear-and-greed/latest`, `/v3/fear-and-greed/historical`, `/v1/altcoin-season-index/latest`, `/v3/index/cmc100-latest` |
| **Market Anomalies** | Robust-statistics scan of the top 100–1000 assets: abnormal (wash-trading-style) turnover, stablecoin de-pegs, price shocks, volume spikes, price/volume divergence, thin markets, dilution overhang, self-reported supply, ticker collisions | `/v3/cryptocurrency/listings/latest` |
| **Token Risk Scanner** | Explainable 0–100 risk score for any DEX token: contract security, honeypot/tax, liquidity depth and distribution, 24h buy/sell flow, holder concentration, age, **identity check against the CMC asset that owns the ticker** | `/v1/dex/search`, `/v1/dex/token`, `/v1/dex/security/detail`, `/v1/dex/token/pools`, `/v1/dex/holders/count`, `POST /v1/dex/holders/list`, `/v3/cryptocurrency/quotes/latest`, `/v2/cryptocurrency/info` |
| **Impersonation Radar** | For any listed asset, every DEX token across all chains that copies its ticker or name: exact, homoglyph (Cyrillic `Т`), punctuation (`USD.T`), affix (`USDTX`). Evidence tiers separate *likely impersonators* (copied CMC logo or official website, spoofed characters, threat-feed match, ≈$0 liquidity behind a claimed cap) from *unverified look-alikes* that only share a ticker | `/v3/cryptocurrency/quotes/latest`, `/v2/cryptocurrency/info`, `/v1/dex/search` |
| **Brand Protection** | The radar run over a watchlist (an exchange's listings, a wallet's default tokens, a project's own token) | same as above |
| **New Launches** *(Startup tier)* | Freshly launched DEX tokens auto-triaged for rug patterns: top-holder and developer share, liquidity, flow | `POST /v1/dex/new/list` |
| **Reports** | One-click HTML (print to PDF), Markdown and JSON report for every analysis, with an *API evidence* appendix | n/a |
| **API Evidence** | Live log of every CMC request: endpoint, params, source (live / cache / replay), HTTP status, credits, CMC timestamp | `/v1/key/info` (`arta check`) |

### What the live API showed (2 Dec 2026)

- **TRUMP:** 41 unofficial tokens use the ticker or name. Only **6** reach *likely impersonator*: exact ticker,
  **$1–4 of liquidity** behind a claimed market cap over 1000× higher. The other 35 are *unverified look-alikes* for review.
  A token named "Official Trump" with $1 of liquidity scores **100/100** in the token scanner.
- **PEPE / USDT / USDC:** the real contracts are recognised as *official* (PEPE scores 2.5/100: one blacklist function,
  578k holders, $25M liquidity). Bridged USDT on NEAR with $99M liquidity is classed as an *unverified deployment*,
  not a scam.
- **Market:** in the top 200, two assets trade at **3.1× and 1.9× their market cap** in 24h against a 0.048× median,
  a turnover pattern that warrants further investigation.

> Scores are screening signals, not accusations. See [How the scores work](#how-the-scores-work).

## Quick start

Requires Python 3.10+.

```bash
git clone https://github.com/artablok/arta-blockchain-intelligence.git
cd arta-blockchain-intelligence
python -m venv .venv
.venv/Scripts/activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -e ".[dev]"
cp .env.example .env              # then paste your key after CMC_API_KEY=
arta check                        # verifies the key: plan, limits, one live call
arta serve                        # dashboard at http://127.0.0.1:8000
```

**No key? Three ways to run it:**

| Mode | How | Data |
|---|---|---|
| `live` | `CMC_API_KEY` set in `.env` | Pro API with your key |
| `keyless` | no key | CMC [Keyless Public API](https://coinmarketcap.com/api/documentation/pro-api-reference/keyless-public-api/), IP rate-limited |
| `replay` | `ARTA_RECORD=1` once, then `ARTA_MODE=replay` | your own recorded responses in `demo/snapshots/` (git-ignored, never published) |

`ARTA_MODE=auto` (default) uses the key if present, else keyless, and falls back to stale cache or a recorded
snapshot if the API is unavailable or rate-limited. **Judges can run it with no key at all** (keyless mode).
CoinMarketCap data is never committed to this repository, in line with the CMC API Terms of Use.

### CLI

```bash
arta market --limit 500 --report reports/market.html
arta token solana FGNyEcb4HDr4f2xwy8LGauyJacYSddzAZ8SMfm5Zpump --report reports/fake-trump.md
arta impersonation USDT
arta brand USDT USDC PEPE TRUMP
arta search pepe
arta new                      # Startup tier (arta check reports whether it is active)
arta overview --json
```

## How the scores work

All scores are **additive and explainable**: every point is attached to a finding with its evidence. Scores are capped at 100.
Levels: `low` < 25 ≤ `medium` < 50 ≤ `high` < 75 ≤ `critical`.

- **Market anomalies** use *modified z-scores* (median/MAD) instead of mean/stddev. Crypto data is heavy-tailed,
  and a few extreme tokens would otherwise mask each other. Turnover is analysed in log space.
- **Token risk** combines contract security (each red flag +20, yellow +5, capped at 45), honeypot/rug/fake-token
  flags (+40–60), punitive taxes, liquidity (<$10k +20), liquidity vs market cap, a single-pool concentration check,
  buys-without-sells (+45, honeypot signature), volume/liquidity (wash), holders and top-10 concentration (pools and burn
  addresses excluded), age, the Arta Blockchain threat feed (Arta Security Lab), and the ticker identity check.
  Established assets (>10k holders and >$1M liquidity) get a 50% adjustment, **unless** a hard-fail signal is present.
- **Impersonation** compares Unicode-normalised *skeletons* (NFKC, case-fold, TR39 confusables, punctuation stripped),
  optimal-string-alignment distance and affix rules, then classifies each match as `official`, `official_variant` (CMC maps
  it to the same asset), `other_listed_asset`, `unverified_deployment` (unmapped but ≥$500k liquidity, usually a bridge)
  `unverified_lookalike` (shares the ticker, nothing more: *review, not an accusation*) or `likely_impersonator`
  (requires independent evidence: copied CMC logo or official website, mixed-script spoofing, threat-feed match, or an
  exact ticker with <$10k liquidity behind a claimed cap >1000× liquidity). Social and hosting domains (x.com,
  t.me, github.com …) never count as an official-website match.

Full methodology: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Evidence of real API calls

See [docs/API_EVIDENCE.md](docs/API_EVIDENCE.md) for code paths, request/response excerpts and the request log.
Every report also ends with the exact list of CMC requests behind it, and the dashboard's **API Evidence** page shows them live.

## Project layout

```
arta_intel/
  cmc/client.py         HTTP client: live / keyless / replay, cache, rate limiter, retries, call log
  cmc/endpoints.py      one function per CMC endpoint (explicitly named)
  analysis/market.py    market anomaly scanner
  analysis/token_risk.py  token risk score
  analysis/impersonation.py  ticker / name / logo impersonation detection
  analysis/stats.py     robust statistics
  service.py            orchestration + API evidence envelope
  reports.py            HTML / Markdown / JSON reports
  threatfeed.py         Arta Blockchain public scam-token feed (optional)
  web/app.py            FastAPI JSON API + dashboard
  web/static/           dashboard (vanilla JS, no build step)
  cli.py                `arta` command
demo/snapshots/         local recordings for offline demo (git-ignored)
tests/                  pytest suite (synthetic fixtures, mocked transport)
docs/                   architecture, API evidence, submission kit
```

## Tests

```bash
pytest -q        # 29 tests, no network, no credits
```

## Web API access controls

The API applies per-peer request and work-unit budgets (defaults: 30 requests/minute and 20 work units/minute per client; 120 work units/minute globally), caps market scans at 500 assets by default, bounds watchlists and launch platform lists, and isolates generated report state by a random HttpOnly browser-session cookie. The \`/api/calls\` operational evidence endpoint is disabled unless \`ARTA_API_ADMIN_KEY\` is configured; when enabled it requires the \`X-ARTA-ADMIN-KEY\` header and uses constant-time comparison.

The built-in limiter is process-local and uses the transport peer IP. It is defence-in-depth for a single process, not a distributed quota service. For public multi-worker deployments, place a shared Redis/API-gateway limiter and an explicit trusted-proxy configuration in front of the app. Do not trust arbitrary \`X-Forwarded-For\` values. Set a strong admin key through the deployment secret manager; never commit it.

## Security notes

- The API key is read from `.env` (git-ignored), sent only as the `X-CMC_PRO_API_KEY` header, and never logged,
  cached, recorded in snapshots or shown in the UI.
- All token names and symbols are HTML-escaped. Scam tokens carry hostile names.
- Output is risk screening, not investment advice. A signal is a pattern that warrants review, not proof of fraud.

## Data and attribution

Data provided by [CoinMarketCap.com](https://coinmarketcap.com) and used under the CoinMarketCap API Terms of Use.
Bring your own API key. The repository contains no CoinMarketCap data: test fixtures are synthetic.

## License

**Proprietary, source-available for evaluation.** © 2026 Arta Blockchain. All rights reserved.
You may view and run the code to evaluate it (including hackathon judging). Commercial use, modification and
redistribution require written permission. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Commercial licensing: support@artablockchain.in

---

**Arta Blockchain Intelligence** is a product of **Arta Blockchain** · Arta Blockchain Team ·
[artablockchain.in](https://artablockchain.in/) · support@artablockchain.in
