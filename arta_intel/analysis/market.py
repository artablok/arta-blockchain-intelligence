"""Market-wide anomaly scanner over CoinMarketCap listings.

Input:  rows from ``GET /v3/cryptocurrency/listings/latest`` (the v1/v2 ``quote`` dict shape is also accepted).
Output: per-asset anomaly score (0-100) with explainable findings, plus market-level summary statistics.

Signals
-------
* Stablecoin de-peg                         (price vs $1 for USD stablecoins)
* Abnormal turnover (wash-trading indicator) (robust z-score of log10(volume / market cap))
* Volume spike                              (volume_change_24h)
* Price shock                               (robust z-score of 24h change, plus 1h move)
* Price/volume divergence                   (price up on falling volume — thin-book pump)
* Thin market                               (large cap on very few market pairs)
* Dilution overhang                         (FDV / market cap)
* Self-reported supply                      (market cap not verified by CMC)
* DEX-dominated volume                      (dex_volume_24h share)
* Ticker collision                          (same symbol used by several listed assets)
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any

from .models import Finding, num, risk_level
from .stats import percentile, robust_z, safe_log10

USD_STABLE_HINTS = {
    "USDT", "USDC", "DAI", "FDUSD", "PYUSD", "TUSD", "USDE", "USDS", "FRAX", "LUSD", "GHO", "CRVUSD", "USD1",
    "RLUSD", "USDD", "USDP", "BUSD", "USDB", "USDY", "USDX", "SUSD", "DOLA", "USD0", "USDG", "USDF",
}


def _usd_quote(row: dict) -> dict:
    q = row.get("quote")
    if isinstance(q, list):
        for item in q:
            if item.get("symbol") == "USD" or item.get("id") == 2781:
                return item
        return q[0] if q else {}
    if isinstance(q, dict):
        return q.get("USD") or next(iter(q.values()), {})
    return {}


def tag_slugs(row: dict) -> list[str]:
    """v3 listings return tags as strings, v3 quotes as {slug, name, category} objects."""
    out = []
    for t in row.get("tags") or []:
        out.append(t.get("slug", "") if isinstance(t, dict) else str(t))
    return out


def is_usd_stable(row: dict) -> bool:
    tags = set(tag_slugs(row))
    sym = (row.get("symbol") or "").upper()
    name = (row.get("name") or "").lower()
    if "stablecoin" not in tags and sym not in USD_STABLE_HINTS:
        return False
    if any(t in tags for t in ("tokenized-gold", "gold-backed", "eur-stablecoin")):
        return False
    return sym in USD_STABLE_HINTS or "usd" in sym.lower() or "dollar" in name


def normalize_listing(row: dict) -> dict[str, Any]:
    q = _usd_quote(row)
    mcap = num(q.get("market_cap"))
    vol = num(q.get("volume_24h"))
    fdv = num(q.get("fully_diluted_market_cap"))
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "symbol": row.get("symbol"),
        "slug": row.get("slug"),
        "rank": row.get("cmc_rank"),
        "tags": tag_slugs(row),
        "platform": (row.get("platform") or {}).get("name") if isinstance(row.get("platform"), dict) else None,
        "price": num(q.get("price")),
        "market_cap": mcap,
        "fdv": fdv,
        "volume_24h": vol,
        "volume_change_24h": num(q.get("volume_change_24h")),
        "dex_volume_24h": num(q.get("dex_volume_24h")),
        "cex_volume_24h": num(q.get("cex_volume_24h")),
        "pct_1h": num(q.get("percent_change_1h")),
        "pct_24h": num(q.get("percent_change_24h")),
        "pct_7d": num(q.get("percent_change_7d")),
        "num_market_pairs": row.get("num_market_pairs"),
        "self_reported_market_cap": num(row.get("self_reported_market_cap")),
        "circulating_supply": num(row.get("circulating_supply")),
        "total_supply": num(row.get("total_supply")),
        "max_supply": num(row.get("max_supply")),
        "date_added": row.get("date_added"),
        "turnover": (vol / mcap) if (vol is not None and mcap) else None,
    }


def scan_market(rows: list[dict]) -> dict[str, Any]:
    assets = [normalize_listing(r) for r in rows]
    stable_flags = [is_usd_stable(r) for r in rows]

    log_turn = [safe_log10(a["turnover"]) for a in assets]
    z_turn = robust_z(log_turn)
    z_24h = robust_z([a["pct_24h"] for a in assets])

    by_symbol: dict[str, list[dict]] = defaultdict(list)
    for a in assets:
        if a["symbol"]:
            by_symbol[a["symbol"].upper()].append(a)

    results = []
    for i, a in enumerate(assets):
        f: list[Finding] = []
        price, mcap, vol = a["price"], a["market_cap"], a["volume_24h"]

        # 1. Stablecoin de-peg
        if stable_flags[i] and price:
            dev = abs(price - 1.0)
            if dev > 0.10:
                f.append(Finding("STABLE_DEPEG", "Stablecoin de-peg", "critical", 60, f"Trading at ${price:.4f} ({dev:.1%} off peg)", {"price": price}))
            elif dev > 0.03:
                f.append(Finding("STABLE_DEPEG", "Stablecoin de-peg", "high", 35, f"Trading at ${price:.4f} ({dev:.1%} off peg)", {"price": price}))
            elif dev > 0.01:
                f.append(Finding("STABLE_DEPEG", "Stablecoin drifting from peg", "medium", 15, f"Trading at ${price:.4f} ({dev:.2%} off peg)", {"price": price}))

        # 2. Abnormal turnover (volume / market cap) — classic wash-trading tell
        zt, turn = z_turn[i], a["turnover"]
        if zt is not None and turn is not None and not stable_flags[i]:
            ev = {"turnover": round(turn, 4), "robust_z": round(zt, 2)}
            if turn > 3 and zt > 3.5:
                f.append(Finding("UNUSUAL_TURNOVER", "Extreme turnover", "critical", 40,
                                 f"24h volume is {turn:.1f}x market cap (robust z {zt:.1f}); a pattern seen in wash trading, worth review", ev))
            elif zt > 3.5 and turn > 0.5:
                f.append(Finding("UNUSUAL_TURNOVER", "Abnormal turnover", "high", 28,
                                 f"24h volume is {turn:.2f}x market cap (robust z {zt:.1f})", ev))
            elif zt > 2.5 and turn > 0.25:
                f.append(Finding("HIGH_TURNOVER", "Elevated turnover", "medium", 12,
                                 f"24h volume is {turn:.2f}x market cap (robust z {zt:.1f})", ev))

        # 3. Volume spike
        vc = a["volume_change_24h"]
        if vc is not None:
            if vc > 500:
                f.append(Finding("VOLUME_SPIKE", "Volume spike", "high", 20, f"Volume up {vc:,.0f}% in 24h", {"volume_change_24h": vc}))
            elif vc > 200:
                f.append(Finding("VOLUME_SPIKE", "Volume surge", "medium", 10, f"Volume up {vc:,.0f}% in 24h", {"volume_change_24h": vc}))

        # 4. Price shock
        z24, p24, p1 = z_24h[i], a["pct_24h"], a["pct_1h"]
        if z24 is not None and p24 is not None and abs(z24) > 3.5 and abs(p24) > 15:
            f.append(Finding("PRICE_SHOCK", "24h price shock", "high", 20,
                             f"{p24:+.1f}% in 24h vs market (robust z {z24:.1f})", {"pct_24h": p24, "robust_z": round(z24, 2)}))
        if p1 is not None and abs(p1) > 10 and not stable_flags[i]:
            f.append(Finding("INTRADAY_SHOCK", "1h price move", "medium", 12, f"{p1:+.1f}% in the last hour", {"pct_1h": p1}))

        # 5. Price up on falling volume
        if p24 is not None and vc is not None and p24 > 20 and vc < -20:
            f.append(Finding("PV_DIVERGENCE", "Price rising on falling volume", "medium", 10,
                             f"{p24:+.1f}% price with volume {vc:+.0f}% — thin-book move", {"pct_24h": p24, "volume_change_24h": vc}))

        # 6. Thin market
        pairs = a["num_market_pairs"]
        if pairs is not None and mcap and pairs <= 3 and mcap > 50_000_000:
            f.append(Finding("THIN_MARKET", "Large cap on very few markets", "medium", 12,
                             f"${mcap/1e6:,.0f}M market cap traded on {pairs} pair(s)", {"num_market_pairs": pairs}))

        # 7. Dilution overhang
        fdv = a["fdv"]
        if fdv and mcap and mcap > 0:
            ratio = fdv / mcap
            if ratio > 20:
                f.append(Finding("DILUTION", "Severe dilution overhang", "high", 18, f"FDV is {ratio:.0f}x circulating market cap", {"fdv_to_mcap": round(ratio, 2)}))
            elif ratio > 5:
                f.append(Finding("DILUTION", "Dilution overhang", "medium", 8, f"FDV is {ratio:.1f}x circulating market cap", {"fdv_to_mcap": round(ratio, 2)}))

        # 8. Self-reported supply
        if (not mcap) and a["self_reported_market_cap"]:
            f.append(Finding("SELF_REPORTED", "Market cap is self-reported", "medium", 10,
                             "Circulating supply not verified by CMC — market cap comes from the project", {}))

        # 9. DEX-dominated volume
        if vol and a["dex_volume_24h"] is not None and vol > 0:
            share = a["dex_volume_24h"] / vol
            if share > 0.8 and (a["rank"] or 9999) <= 300:
                f.append(Finding("DEX_DOMINANT", "Volume mostly on DEX", "low", 4, f"{share:.0%} of volume on-chain", {"dex_share": round(share, 3)}))

        # 10. Ticker collision with a higher-ranked asset
        same = by_symbol.get((a["symbol"] or "").upper(), [])
        if len(same) > 1:
            top = min(same, key=lambda x: x["rank"] or 1e9)
            if top is not a:
                f.append(Finding("TICKER_COLLISION", "Ticker shared with another asset", "low", 5,
                                 f"Symbol {a['symbol']} also belongs to {top['name']} (rank #{top['rank']})", {"other_id": top["id"]}))

        score = min(100.0, sum(x.points for x in f))
        results.append({**a, "is_stablecoin": stable_flags[i], "score": round(score, 1), "level": risk_level(score) if f else "none",
                        "findings": [x.to_dict() for x in f]})

    results.sort(key=lambda r: (-r["score"], r["rank"] or 1e9))
    turnovers = [a["turnover"] for a in assets if a["turnover"] is not None]
    levels: dict[str, int] = defaultdict(int)
    for r in results:
        levels[r["level"]] += 1
    code_counts: dict[str, int] = defaultdict(int)
    for r in results:
        for x in r["findings"]:
            code_counts[x["code"]] += 1

    return {
        "universe": len(assets),
        "flagged": sum(1 for r in results if r["findings"]),
        "levels": dict(levels),
        "signal_counts": dict(sorted(code_counts.items(), key=lambda kv: -kv[1])),
        "turnover_median": median(turnovers) if turnovers else None,
        "turnover_p95": percentile(turnovers, 0.95),
        "assets": results,
    }
