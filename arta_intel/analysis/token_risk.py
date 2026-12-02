"""Explainable on-chain token risk score (0 = clean, 100 = almost certainly unsafe).

Data sources (all CoinMarketCap DEX API):
  GET  /v1/dex/token            — price, market cap, liquidity, 5m/1h/4h/24h buy/sell flow, launch time
  GET  /v1/dex/security/detail  — contract risk items, honeypot / rug-pull flags, buy/sell tax
  GET  /v1/dex/token/pools      — liquidity distribution across pools
  GET  /v1/dex/holders/count    — holder count
  POST /v1/dex/holders/list     — top-holder concentration

The scoring model follows the approach of Arta Blockchain's Telegram security scanner
(component scores, then a discount for established assets) but is rebuilt on CMC data
and every point is attached to a human-readable finding with its evidence.
"""

from __future__ import annotations

import time
from typing import Any

from .models import Finding, num, risk_level

ZERO_ADDRESSES = {"", "0x0000000000000000000000000000000000000000", "0x000000000000000000000000000000000000dead"}


def _stat(token: dict, period: str) -> dict:
    for s in token.get("sts") or []:
        if s.get("tp") == period:
            return s
    return {}


def security_summary(sec: dict) -> dict[str, Any]:
    items = sec.get("securityItems") or []
    hits = [
        {"code": i.get("code"), "risk_code": i.get("riskCode"), "level": i.get("riskyLevel"), "group": i.get("groupId"),
         "description": i.get("des")}
        for i in items if i.get("isHit") and i.get("riskyLevel") in ("y", "r")
    ]
    extra = sec.get("extra") or {}
    evm = sec.get("evmDisplay") or {}
    return {
        "level": sec.get("securityLevel"),
        "checks_total": len(items),
        "checks_flagged": len(hits),
        "flagged": hits,
        "buy_tax": num(extra.get("buyTax")),
        "sell_tax": num(extra.get("sellTax")),
        "source": extra.get("source"),
        "honeypot": evm.get("honeypotStatus"),
        "rug_pull": evm.get("rugPullStatus"),
        "fake_token": evm.get("fakeTokenStatus"),
        "unverified_contract": evm.get("unverifiedContractStatus"),
    }


def holder_concentration(holders: list[dict], exclude: set[str]) -> dict[str, Any]:
    """Share of supply held by the top-10 wallets, excluding pools and burn addresses."""
    rows = []
    for h in holders:
        addr = (h.get("walletAddress") or "").lower()
        if addr in exclude or addr in ZERO_ADDRESSES:
            continue
        p = num(h.get("percent"))
        if p is None:
            bal, sup = num(h.get("balance")), num(h.get("totalSupply"))
            p = (bal / sup) if bal and sup else None
        if p is not None:
            rows.append((addr, p, h.get("tags") or ""))
    if not rows:
        return {"top10_share": None, "top1_share": None, "sampled": 0}
    # API may return fractions (0.05) or percents (5.0); normalise to fraction.
    if sum(p for _, p, _ in rows) > 1.5:
        rows = [(a, p / 100.0, t) for a, p, t in rows]
    rows.sort(key=lambda r: -r[1])
    return {
        "top10_share": round(sum(p for _, p, _ in rows[:10]), 4),
        "top1_share": round(rows[0][1], 4),
        "sampled": len(rows),
        "top": [{"address": a, "share": round(p, 5), "tags": t} for a, p, t in rows[:10]],
    }


def score_token(
    token: dict,
    security: dict | None = None,
    pools: list[dict] | None = None,
    holder_count: int | None = None,
    holders: list[dict] | None = None,
    threat_hit: dict | None = None,
    now_ms: float | None = None,
    extra: list[Finding] | None = None,
) -> dict[str, Any]:
    security = security or {}
    if holder_count == 0:  # a token with a pool always has holders: 0 means "not indexed"
        holder_count = None
    pools = pools or token.get("pls") or []
    now_ms = now_ms or time.time() * 1000
    f: list[Finding] = []

    price = num(token.get("p"))
    mcap = num(token.get("mcap"), 0.0) or 0.0
    liq = num(token.get("liqUsd"), 0.0) or 0.0
    s24 = _stat(token, "24h")
    vol24 = num(s24.get("vu"), 0.0) or 0.0
    buys, sells = int(num(s24.get("nb"), 0) or 0), int(num(s24.get("ns"), 0) or 0)
    ubuy, usell = int(num(s24.get("but"), 0) or 0), int(num(s24.get("sut"), 0) or 0)
    pc24 = num(s24.get("pc"))
    # pubAt = contract publication, lchAt = CMC launch/listing time; the token's true age is the earlier one.
    stamps = [t for t in (num(token.get("pubAt")), num(token.get("lchAt"))) if t]
    launched = min(stamps) if stamps else None
    age_days = (now_ms - launched) / 86_400_000 if launched else None

    # ---- contract security --------------------------------------------------
    sec = security_summary(security) if security else None
    if sec:
        if (sec["honeypot"] or "").lower() == "yes":
            f.append(Finding("HONEYPOT", "Honeypot flagged by security scan", "critical", 60, "CMC security scan reports the token may not be sellable", {}))
        if (sec["rug_pull"] or "").lower() == "yes":
            f.append(Finding("RUG_PULL", "Rug-pull risk flagged", "critical", 40, "Security scan flags rug-pull capability", {}))
        if (sec["fake_token"] or "").lower() == "yes":
            f.append(Finding("FAKE_TOKEN", "Fake-token flag from security scan", "critical", 50, "CMC security scan flags this contract as a possible counterfeit", {}))
        contract_pts = 0.0
        for h in sec["flagged"]:
            pts = 20 if h["level"] == "r" else 5
            contract_pts += pts
            f.append(Finding(f"CONTRACT_{(h['risk_code'] or 'risk').upper()}", h["code"] or "Contract risk",
                             "high" if h["level"] == "r" else "low", pts, h["description"] or "", {"group": h["group"]}))
        if contract_pts > 45:  # cap the contract-items component
            f.append(Finding("CONTRACT_CAP", "Contract risk component capped", "info", 45 - contract_pts, "", {}))
        for side, tax in (("Sell", sec["sell_tax"]), ("Buy", sec["buy_tax"])):
            if tax is None:
                continue
            t = tax * 100 if tax <= 1 else tax  # fraction or percent
            mult = 1.0 if side == "Sell" else 0.5
            if t > 30:
                f.append(Finding(f"{side.upper()}_TAX", f"{side} tax {t:.0f}%", "critical", 40 * mult, "Punitive transfer tax", {"tax_pct": t}))
            elif t > 10:
                f.append(Finding(f"{side.upper()}_TAX", f"{side} tax {t:.0f}%", "high", 20 * mult, "High transfer tax", {"tax_pct": t}))
            elif t > 5:
                f.append(Finding(f"{side.upper()}_TAX", f"{side} tax {t:.1f}%", "medium", 8 * mult, "", {"tax_pct": t}))
    else:
        f.append(Finding("NO_SECURITY_DATA", "No contract security data", "low", 5, "Security scan unavailable for this token", {}))

    # ---- liquidity ------------------------------------------------------------
    if liq < 10_000:
        f.append(Finding("LOW_LIQUIDITY", "Very low liquidity", "high", 20, f"${liq:,.0f} pooled liquidity", {"liquidity_usd": liq}))
    elif liq < 50_000:
        f.append(Finding("LOW_LIQUIDITY", "Low liquidity", "medium", 10, f"${liq:,.0f} pooled liquidity", {"liquidity_usd": liq}))
    if mcap > 1_000_000 and liq / mcap < 0.005:
        f.append(Finding("THIN_VS_MCAP", "Liquidity thin relative to market cap", "medium", 10,
                         f"Liquidity is {liq / mcap:.2%} of market cap — price is easy to move", {"liq_to_mcap": round(liq / mcap, 5)}))
    pool_liq = [num(p.get("liqUsd"), 0.0) or 0.0 for p in pools]
    total_pool = sum(pool_liq)
    top_pool_share = (max(pool_liq) / total_pool) if total_pool else None
    if top_pool_share is not None and top_pool_share > 0.95 and len(pool_liq) >= 1 and liq < 1_000_000:
        f.append(Finding("SINGLE_POOL", "Liquidity concentrated in one pool", "low", 4,
                         f"{top_pool_share:.0%} of liquidity in a single pool", {"top_pool_share": round(top_pool_share, 3)}))

    # ---- trading flow ---------------------------------------------------------
    if buys >= 20 and sells == 0:
        f.append(Finding("NO_SELLS", "Buys but no sells in 24h", "critical", 45,
                         f"{buys} buys and 0 sells — typical honeypot signature", {"buys": buys, "sells": sells}))
    elif ubuy >= 20 and usell / max(ubuy, 1) < 0.1:
        f.append(Finding("FEW_SELLERS", "Very few sellers", "high", 18,
                         f"{usell} unique sellers vs {ubuy} unique buyers", {"unique_buyers": ubuy, "unique_sellers": usell}))
    if liq > 0 and vol24 / liq > 20:
        f.append(Finding("WASH_VOLUME", "Volume extreme relative to liquidity", "high", 15,
                         f"24h volume is {vol24 / liq:.0f}x pooled liquidity", {"vol_to_liq": round(vol24 / liq, 1)}))
    elif liq > 0 and vol24 / liq > 5:
        f.append(Finding("HIGH_VOLUME_RATIO", "High volume relative to liquidity", "medium", 7,
                         f"24h volume is {vol24 / liq:.1f}x pooled liquidity", {"vol_to_liq": round(vol24 / liq, 1)}))
    if pc24 is not None and abs(pc24) > 0.8:
        f.append(Finding("PRICE_SWING", "Extreme 24h price swing", "medium", 10, f"{pc24:+.0%} in 24h", {"pct_24h": pc24}))

    # ---- holders ----------------------------------------------------------------
    if holder_count is not None:
        if holder_count < 50:
            f.append(Finding("FEW_HOLDERS", "Very few holders", "high", 15, f"{holder_count} holders", {"holders": holder_count}))
        elif holder_count < 500:
            f.append(Finding("FEW_HOLDERS", "Small holder base", "medium", 8, f"{holder_count} holders", {"holders": holder_count}))
    exclude = {(p.get("addr") or "").lower() for p in pools}
    conc = holder_concentration(holders or [], exclude) if holders else {"top10_share": None, "sampled": 0}
    t10 = conc.get("top10_share")
    if t10 is not None:
        if t10 > 0.8:
            f.append(Finding("WHALE_CONCENTRATION", "Extreme holder concentration", "high", 20, f"Top-10 wallets hold {t10:.0%}", {"top10_share": t10}))
        elif t10 > 0.5:
            f.append(Finding("WHALE_CONCENTRATION", "High holder concentration", "medium", 10, f"Top-10 wallets hold {t10:.0%}", {"top10_share": t10}))

    # ---- age ---------------------------------------------------------------------
    if age_days is not None:
        if age_days < 1:
            f.append(Finding("NEW_TOKEN", "Launched in the last 24h", "medium", 12, f"Age {age_days * 24:.1f} hours", {"age_days": round(age_days, 3)}))
        elif age_days < 7:
            f.append(Finding("NEW_TOKEN", "Launched this week", "low", 6, f"Age {age_days:.1f} days", {"age_days": round(age_days, 2)}))

    # ---- threat intelligence --------------------------------------------------------
    if threat_hit:
        f.append(Finding("THREAT_FEED", "Listed in Arta Blockchain threat database", "critical", 60,
                         f"Flagged {threat_hit.get('risk') or 'high'} risk on {threat_hit.get('network')}", threat_hit))

    f.extend(extra or [])
    raw = max(0.0, sum(x.points for x in f))
    established = (holder_count or 0) > 10_000 and liq > 1_000_000
    hard_fail = any(x.code in ("HONEYPOT", "FAKE_TOKEN", "THREAT_FEED", "NO_SELLS", "IMPERSONATION") for x in f)
    score = raw
    if established and not hard_fail:
        score = raw * 0.5
        f.append(Finding("ESTABLISHED", "Established-asset adjustment", "info", 0,
                         f"Score halved: {holder_count:,} holders and ${liq:,.0f} liquidity. Technical flags above still apply.", {}))
    score = min(100.0, score)

    s1h = _stat(token, "1h")
    return {
        "token": {
            "name": token.get("n"), "symbol": token.get("sym"), "address": token.get("addr"), "platform": token.get("plt"),
            "price": price, "market_cap": mcap, "liquidity_usd": liq, "volume_24h": vol24, "pct_24h": pc24,
            "holders": holder_count, "age_days": round(age_days, 2) if age_days is not None else None,
            "creator": token.get("crt"), "owner": token.get("own"), "website": token.get("web"), "twitter": token.get("tw"),
            "telegram": token.get("tg"), "logo": token.get("lg"),
            "flow_24h": {"buys": buys, "sells": sells, "unique_buyers": ubuy, "unique_sellers": usell,
                         "buy_volume": num(s24.get("bvu")), "sell_volume": num(s24.get("svu"))},
            "flow_1h": {"buys": int(num(s1h.get("nb"), 0) or 0), "sells": int(num(s1h.get("ns"), 0) or 0)},
        },
        "score": round(score, 1),
        "raw_score": round(raw, 1),
        "level": risk_level(score),
        "established": established,
        "findings": sorted((x.to_dict() for x in f), key=lambda d: -d["points"]),
        "security": sec,
        "pools": [
            {"address": p.get("addr"), "dex": p.get("exn"), "liquidity_usd": num(p.get("liqUsd")), "volume_24h": num(p.get("v24")),
             "pair": f"{(p.get('t0') or {}).get('sym')}/{(p.get('t1') or {}).get('sym')}"}
            for p in pools[:10]
        ],
        "top_pool_share": round(top_pool_share, 3) if top_pool_share is not None else None,
        "holder_concentration": conc,
    }
