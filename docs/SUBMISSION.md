# Hackathon submission kit

Everything needed for the DoraHacks BUIDL form for **Build with CMC: API Hackathon, Round 2**.

**Status: submitted, Under Review.** DoraHacks BUIDL: https://dorahacks.io/build/53003 · Demo video: https://youtu.be/0uoQFdcge58 · Submission post on X: https://x.com/BlockchainArta/status/2128195633328648442

**Repository:** https://github.com/artablok/arta-blockchain-intelligence · **Team:** Arta Blockchain (https://artablockchain.in/) · support@artablockchain.in

**Submissions close: Wednesday, 9 December 2026, 23:59 UTC** (official CMC hackathon page).
Judging runs 10–25 December 2026, and results follow on 30 December 2026.

## DoraHacks BUIDL form: field by field

| Field | Value |
|---|---|
| BUIDL name | Arta Blockchain Intelligence |
| Team / profile | Arta Blockchain · https://artablockchain.in/ · support@artablockchain.in |
| Track | Data and Visualisation |
| Tagline (≤ 1 line) | Explainable token-risk and market-integrity scanner built on the CoinMarketCap API |
| Description | Section "Description" below |
| GitHub | https://github.com/artablok/arta-blockchain-intelligence |
| Demo video | https://youtu.be/0uoQFdcge58 (YouTube, unlisted, English captions) |
| CMC endpoints used | Table "CMC API endpoints used" below |
| Evidence of a real API call | https://github.com/artablok/arta-blockchain-intelligence/blob/main/docs/API_EVIDENCE.md |
| What the API made possible / where it got in the way | Section of the same name below |
| X post URL | https://x.com/BlockchainArta/status/2128195633328648442 (submission post: BUIDL + video + #BuildwithCMC). Earlier announcement: https://x.com/BlockchainArta/status/2128123258104881322 |
| Website | https://artablockchain.in/ |
| License | Source-available evaluation license, © 2026 Arta Blockchain. All rights reserved. |

## Links for announcements (Telegram, CMC Community, X)

- Launch announcement on X (2 Dec 2026): https://x.com/BlockchainArta/status/2128123258104881322

- Repository: https://github.com/artablok/arta-blockchain-intelligence
- DoraHacks BUIDL: https://dorahacks.io/build/53003
- Demo video: https://youtu.be/0uoQFdcge58
- Submission post on X: https://x.com/BlockchainArta/status/2128195633328648442
- Hashtag: `#BuildwithCMC` · mention `@CoinMarketCap` on X
- Wording: use "likely impersonator" / "unverified look-alike" / "warrants review", never "scam" for a named token.

## Track

**Data and Visualisation**: a dashboard and research tool that makes market-integrity and token-risk data legible,
with explainable scores, charts and exportable reports.

## One-liner

Arta Blockchain Intelligence turns the CoinMarketCap API into a market-integrity and token-risk scanner:
abnormal-turnover and de-peg detection across the market, an explainable 0–100 rug/honeypot score for any DEX token,
and a radar for unofficial tokens that copy a real asset's ticker, name, logo or website.

## Description (paste into DoraHacks)

Retail traders keep losing money to the same patterns: tokens you can buy but never sell, a "USDT" dropped into
your wallet that is not Tether, coins whose daily volume is several times their market cap. Every signal
needed to catch these already sits in the CoinMarketCap API. Arta connects them, and explains every score.

- **Market Anomalies.** Scans the top 100–1000 assets from `/v3/cryptocurrency/listings/latest` with robust
  (median/MAD) statistics: abnormal turnover, stablecoin de-pegs, price shocks, volume spikes, thin markets,
  dilution overhang, self-reported supply and ticker collisions.
- **Token Risk Scanner.** An explainable 0–100 score built from six DEX endpoints (token detail, security checks,
  pools, holder count, holder list) plus an identity check against the CMC asset that owns the ticker.
- **Impersonation Radar & Brand Protection.** Finds DEX tokens on any chain that copy a listed asset's ticker or name,
  including Unicode homoglyphs (`USDТ` with Cyrillic Т), punctuation tricks (`USD.T`) and affixes. Evidence tiers
  keep it fair: a token is a *likely impersonator* only with independent evidence (copied CMC logo or official
  website, spoofed characters, threat-feed match, ≈$0 liquidity behind a claimed cap). A token that only shares a
  ticker is an *unverified look-alike* to review, and bridged deployments with deep liquidity are recognised as such.
- **Reports and evidence.** One-click HTML/PDF, Markdown or JSON report with an appendix listing every CMC request
  behind it. A live API Evidence page shows endpoint, source, HTTP status, credits and CMC timestamp.

On 2 Dec 2026 the live API showed 41 unofficial tokens using the TRUMP ticker or name. 6 of them met the
*likely impersonator* bar: exact ticker and $1–4 of liquidity. The real PEPE, USDT and USDC contracts are recognised as
official, and bridged USDT on NEAR ($99M liquidity) is classed as an unverified deployment, not a scam.

Runs live with your own key, or keyless on the CMC Public API with no key at all.

## CMC API endpoints used

| Endpoint | Used for |
|---|---|
| `GET /v3/cryptocurrency/listings/latest` | market anomaly universe |
| `GET /v3/cryptocurrency/quotes/latest` | resolve a ticker to the canonical CMC asset |
| `GET /v2/cryptocurrency/info` | official contract addresses, websites, logo |
| `GET /v1/global-metrics/quotes/latest` | market overview |
| `GET /v3/fear-and-greed/latest`, `/v3/fear-and-greed/historical` | sentiment + 30-day history |
| `GET /v1/altcoin-season-index/latest` | altcoin season |
| `GET /v3/index/cmc100-latest` | CMC100 benchmark |
| `GET /v1/dex/search` | cross-chain token search, look-alike candidates |
| `GET /v1/dex/token` | price, liquidity, market cap, 5m–24h buy/sell flow, launch time |
| `GET /v1/dex/security/detail` | contract risk checks, honeypot, taxes |
| `GET /v1/dex/token/pools` | liquidity distribution |
| `GET /v1/dex/holders/count` | holder base |
| `POST /v1/dex/holders/list` | top-holder concentration |
| `POST /v1/dex/new/list` | new-launch triage (Startup tier) |
| `GET /v1/dex/platform/list` | platform ids for new-launch filters |
| `GET /v1/key/info` | key/plan verification (`arta check`) |

## Evidence of a real API call

[docs/API_EVIDENCE.md](API_EVIDENCE.md) has the code path plus short request/response excerpts from real calls made
with our key. The dashboard's *API Evidence* page and every report appendix list the live requests. The demo video shows
`arta check` and the request log live.

## What the API made possible, and where it got in the way

**Made possible**
- One key, one envelope, CEX **and** DEX data. Joining `/v2/cryptocurrency/info` contract lists with
  `/v1/dex/search` results is what makes impersonation detection possible. Doing that across two vendors
  would need fuzzy entity matching.
- `/v1/dex/security/detail` and the 5m/1h/4h/24h buy/sell breakdown in `/v1/dex/token` give honeypot-grade signals
  without running our own chain indexers.
- The Keyless Public API with the same response shape lets judges run the project without a key, with zero parser changes.

**Got in the way**
- Field naming differs sharply between API families: DEX endpoints use terse keys (`n`, `s`, `liqUsd`, `sts[].nb`) while
  CEX endpoints use descriptive ones. Numbers arrive as decimal strings in DEX and as floats in CEX.
- `tags` are strings in `/v3/cryptocurrency/listings/latest` but objects in `/v3/cryptocurrency/quotes/latest`.
- Units are ambiguous: price change is a fraction in `/v1/dex/token` (`-0.05`) but documented as a percent
  (`5.23` = 5.23%) in `/v1/dex/new/list`. Holder `percent` units are not documented.
- Holder count is sometimes `0` for active pools (we treat it as "not indexed").
- `urls.website` in `/v2/cryptocurrency/info` can contain social posts (an x.com status), which makes
  "official website" matching noisy unless social domains are excluded.
- The anonymous keyless quota ran out after ~15 calls (`error_code 1022`) with no reset time in the response.
  A `Retry-After` value would help.
- Plan-gated endpoints answer HTTP 403 with `error_code 1006`. A machine-readable "required plan" field would let clients
  degrade gracefully without hard-coding endpoint lists.

## How the project maps to the judging criteria

| Criterion (points) | Where it is demonstrated |
|---|---|
| Does it work (30) | Live dashboard on the user's own key; `arta check`; keyless mode for judges; 29 automated tests on GitHub Actions (Python 3.10–3.12), verified from a clean clone |
| Usefulness to a real person (25) | Pre-trade token check, wallet look-alike warning, listing due diligence, brand monitoring; one-click reports |
| Interesting use of the API (20) | 16 endpoints across CEX + DEX joined into one identity model; robust statistics on listings; security + flow + holders fused into an explainable score |
| Code quality and documentation (15) | Typed modules, one wrapper per endpoint, caching/rate limiting/backoff, no secrets or CMC data committed, architecture + evidence docs |
| Presentation (10) | Dark professional dashboard, 2-minute video, printable reports |

## Demo video

Published demo: https://youtu.be/0uoQFdcge58 (2:00, English narration and captions). Storyline:

1. **Hook.** "41 tokens are using the TRUMP ticker right now. Which ones are real?"
2. **Overview.** Live badge, market cap, Fear & Greed, integrity snapshot.
3. **Market Anomalies.** Scatter plot; hover the two outliers at 3.1× and 1.9× turnover vs a 0.048× median.
4. **Impersonation Radar → TRUMP.** 1 official contract, 6 likely impersonators, 35 unverified look-alikes. Explain tiers.
5. **Token Risk Scanner.** Scan the $1-liquidity "Official Trump": 100/100 with findings. Then real PEPE: 2.5/100, *official*.
6. **Reports.** Open the HTML report, scroll to the API evidence appendix.
7. **API Evidence + terminal.** Request log, credits, CMC timestamps; `arta check`.
8. **Close.** "Every number traced to a CoinMarketCap request. #BuildwithCMC"

## X / Twitter post (required)

The rules require a post *with a link to your DoraHacks submission, demo video, and the hashtag #BuildwithCMC*,
and its URL goes into the form. The 2 Dec announcement (https://x.com/BlockchainArta/status/2128123258104881322) links GitHub only, so publish this
**submission post** once the BUIDL page and the video exist, and paste *its* URL into the form. Optionally quote the
announcement.

> 41 tokens are using the $TRUMP ticker right now. Only one is official.
>
> Arta Blockchain Intelligence, built on the @CoinMarketCap API: explainable rug/honeypot scores for any DEX token,
> abnormal-turnover detection across the market, and a look-alike radar across every chain.
>
> 🎥 https://youtu.be/0uoQFdcge58
> 🔗 https://dorahacks.io/build/53003
> 💻 github.com/artablok/arta-blockchain-intelligence
>
> #BuildwithCMC

## Readiness checklist

- [x] Working product, verified on live data with our own key
- [x] Endpoints named explicitly (above, README, code)
- [x] Evidence of real API calls: code + response excerpts ([API_EVIDENCE.md](API_EVIDENCE.md)), live request log
- [x] API feedback note (above)
- [x] No API key or CoinMarketCap data in the repository or its history
- [x] License: proprietary source-available (judges may view and run; rights reserved)
- [x] Registered on DoraHacks
- [ ] Startup tier active (activation requested from the organisers; `arta check` reports it), then *New Launches* demo
- [x] Demo video uploaded: https://youtu.be/0uoQFdcge58 (unlisted, English captions)
- [x] Public GitHub repository: https://github.com/artablok/arta-blockchain-intelligence (verified without login, clean clone runs)
- [x] DoraHacks BUIDL submitted, track = Data and Visualisation: https://dorahacks.io/build/53003 (Under Review)
- [x] Launch announcement on X: https://x.com/BlockchainArta/status/2128123258104881322
- [x] Submission post on X with BUIDL link + video link + #BuildwithCMC: https://x.com/BlockchainArta/status/2128195633328648442
