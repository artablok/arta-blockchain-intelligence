"""Name / ticker impersonation detection.

Scam tokens borrow the identity of real assets: the exact ticker on another chain, a
Unicode homoglyph (Cyrillic "Т" in USDТ), punctuation tricks (USD.T, U-S-D-T), an
affix (USDTX, USDT2) or the official logo URL. This module compares DEX tokens found
via ``GET /v1/dex/search`` against the canonical asset resolved from
``GET /v3/cryptocurrency/quotes/latest`` + ``GET /v2/cryptocurrency/info`` and classifies
every candidate as official, another listed asset, or a probable impersonator.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any
from urllib.parse import urlparse

from .models import Finding, num, risk_level

# Visually confusable characters → ASCII (subset of Unicode TR39 confusables relevant to tickers).
CONFUSABLES = {
    # Cyrillic
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t",
    "у": "y", "х": "x", "ѕ": "s", "і": "i", "ј": "j", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ь": "b", "г": "r",
    # Greek
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t",
    "υ": "u", "χ": "x", "ζ": "z", "μ": "u",
    # Misc lookalikes
    "ł": "l", "ø": "o", "đ": "d", "ß": "ss", "ƒ": "f", "＄": "s",
}
# Verdicts, from most to least concerning:
#   likely_impersonator   unlisted look-alike WITH independent evidence (spoofed script, copied logo/site, threat feed,
#                         exact ticker + claimed market cap >1000x liquidity)
#   unverified_lookalike  unlisted look-alike with nothing beyond the name match — needs review, not an accusation
#   unverified_deployment unlisted but >= $500k liquidity — usually a bridged/wrapped deployment
#   other_listed_asset    a different CMC-listed asset that shares the ticker/name
#   official / official_variant
# Score multiplier per verdict. Official deployments are not scored at all.
SCORED_VERDICTS = {"likely_impersonator": 1.0, "unverified_lookalike": 0.6, "unverified_deployment": 0.4, "other_listed_asset": 0.3}
STRONG_EVIDENCE = {"MIXED_SCRIPT", "LOGO_REUSE", "SITE_REUSE", "THREAT_FEED"}
DEEP_LIQUIDITY_USD = 500_000
STRONG_MAX_LIQUIDITY_USD = 10_000
MATCH_TITLES = {
    "exact": "Same ticker as {sym}", "homoglyph": "Disguised copy of the {sym} ticker", "lookalike": "Ticker look-alike of {sym}",
    "affix": "{sym} ticker with extra characters", "name_exact": "Same name as {sym}", "name_contains": "Name contains {sym}'s name",
    "name_lookalike": "Name look-alike of {sym}",
}

LOOSE_DIGITS = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "$": "s", "l": "i"}


def skeleton(s: str | None) -> str:
    """Strict skeleton: NFKC, case-fold, homoglyphs → ASCII, drop everything that is not a letter or digit."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s).casefold()
    s = "".join(CONFUSABLES.get(ch, ch) for ch in s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", s)


def loose_skeleton(s: str | None) -> str:
    """Loose skeleton additionally folds digit lookalikes (0→o, 1→i, 5→s ...)."""
    return "".join(LOOSE_DIGITS.get(ch, ch) for ch in skeleton(s))


def damerau_levenshtein(a: str, b: str) -> int:
    """Optimal string alignment distance (transpositions count as one edit)."""
    la, lb = len(a), len(b)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[la][lb]


def has_mixed_script(s: str | None) -> bool:
    """True when a string mixes Latin letters with Cyrillic/Greek letters — a strong spoofing tell."""
    if not s:
        return False
    scripts = set()
    for ch in s:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            if name.startswith("LATIN"):
                scripts.add("latin")
            elif name.startswith("CYRILLIC"):
                scripts.add("cyrillic")
            elif name.startswith("GREEK"):
                scripts.add("greek")
    return len(scripts) > 1 or (bool(scripts) and "latin" not in scripts and any(c.isascii() for c in s if c.isalpha()))


def match_symbol(candidate: str | None, target: str | None) -> tuple[str | None, float]:
    """Classify how a candidate ticker relates to the target ticker. Returns (match_type, similarity)."""
    if not candidate or not target:
        return None, 0.0
    if candidate.strip().upper() == target.strip().upper():
        return "exact", 1.0
    cs, ts = skeleton(candidate), skeleton(target)
    if not cs or not ts:
        return None, 0.0
    if cs == ts:
        return "homoglyph", 0.97
    if loose_skeleton(candidate) == loose_skeleton(target):
        return "lookalike", 0.9
    if len(ts) >= 3 and (cs.startswith(ts) or cs.endswith(ts)) and 0 < len(cs) - len(ts) <= 3:
        return "affix", 0.7  # USDTX, XUSDT, USDT2 — the real ticker with extra characters
    if len(ts) >= 4 and damerau_levenshtein(cs, ts) == 1:
        return "lookalike", 0.85
    return None, 0.0


def match_name(candidate: str | None, target: str | None) -> tuple[str | None, float]:
    cs, ts = skeleton(candidate), skeleton(target)
    if not cs or not ts or len(ts) < 4:
        return None, 0.0
    if cs == ts:
        return "name_exact", 0.95
    if ts in cs and len(cs) - len(ts) <= 12:
        return "name_contains", 0.6
    if len(ts) >= 6 and damerau_levenshtein(cs, ts) <= 1:
        return "name_lookalike", 0.8
    return None, 0.0


# Shared platforms: matching the domain proves nothing, only an identical URL does.
GENERIC_DOMAINS = {
    "x.com", "twitter.com", "t.me", "telegram.me", "discord.gg", "discord.com", "github.com", "medium.com", "youtube.com",
    "youtu.be", "instagram.com", "facebook.com", "reddit.com", "linktr.ee", "en.wikipedia.org", "wikipedia.org",
    "docs.google.com", "bit.ly", "tiktok.com", "pump.fun", "dexscreener.com", "coinmarketcap.com", "gitbook.io",
}


def _norm_url(url: str | None) -> str:
    if not url:
        return ""
    u = url.strip().lower().split("#")[0].split("?")[0].rstrip("/")
    for p in ("https://", "http://"):
        u = u.removeprefix(p)
    return u.removeprefix("www.")


def _domain(url: str | None) -> str:
    if not url:
        return ""
    try:
        host = urlparse(url if "://" in url else "https://" + url).hostname or ""
    except ValueError:
        return ""
    return host.lower().removeprefix("www.")


def assess_candidates(target: dict[str, Any], candidates: list[dict], threat_index: dict | None = None) -> dict[str, Any]:
    """Classify DEX search results against a canonical CMC asset.

    ``target`` = {id, name, symbol, contracts: [(platform, address)], websites: [...], logo}
    ``candidates`` = items from ``/v1/dex/search`` (``tks``): n, s, addr, plt, cid, liq, v24h, mc, l, w ...
    """
    official = {a.lower() for _, a in target.get("contracts", [])}
    official_domains = {_domain(w) for w in target.get("websites", []) if w} - GENERIC_DOMAINS
    official_domains.discard("")
    official_urls = {_norm_url(w) for w in target.get("websites", []) if w}
    tid = target.get("id")
    logo_marker = f"/coins/64x64/{tid}.png" if tid else None
    threat_index = threat_index or {}

    rows = []
    seen = set()
    for c in candidates:
        addr = (c.get("addr") or "").strip()
        key = ((c.get("plt") or "").lower(), addr.lower())
        if not addr or key in seen:
            continue
        seen.add(key)
        s_type, s_sim = match_symbol(c.get("s"), target.get("symbol"))
        n_type, n_sim = match_name(c.get("n"), target.get("name"))
        if not s_type and not n_type:
            continue
        cid = c.get("cid")
        liq, vol, mc = num(c.get("liq"), 0.0), num(c.get("v24h"), 0.0), num(c.get("mc"), 0.0)
        findings: list[Finding] = []

        if addr.lower() in official:
            verdict = "official"
        elif cid and tid and int(cid) == int(tid):
            verdict = "official_variant"  # CMC maps this contract to the same asset (bridged / wrapped)
        elif cid:
            verdict = "other_listed_asset"
        elif liq >= DEEP_LIQUIDITY_USD:
            # Not mapped by CMC, but deep liquidity is expensive to fake: usually a bridged/wrapped deployment.
            verdict = "unverified_deployment"
        else:
            verdict = "unlisted"  # resolved below into likely_impersonator / unverified_lookalike

        if verdict in SCORED_VERDICTS or verdict == "unlisted":
            base = {"exact": 30, "homoglyph": 45, "lookalike": 30, "affix": 15}.get(s_type or "", 0)
            if n_type == "name_exact":
                base = max(base, 30)
            elif n_type:
                base = max(base, 12)
            findings.append(Finding(
                "NAME_MATCH", MATCH_TITLES.get(s_type or n_type or "", "Similar to {sym}").format(sym=target.get("symbol")),
                "high" if base >= 30 else "medium" if base >= 12 else "low", base,
                f"'{c.get('n')}' ({c.get('s')}) vs official '{target.get('name')}' ({target.get('symbol')})",
                {"symbol_match": s_type, "name_match": n_type},
            ))
            if has_mixed_script(c.get("s")) or has_mixed_script(c.get("n")):
                findings.append(Finding("MIXED_SCRIPT", "Mixed-script characters (homoglyph spoof)", "critical", 35,
                                        "Ticker/name mixes Latin with Cyrillic/Greek letters", {"symbol": c.get("s")}))
            if logo_marker and logo_marker in (c.get("l") or ""):
                findings.append(Finding("LOGO_REUSE", "Uses the official CMC logo", "high", 25,
                                        "Logo URL points to the canonical asset's CMC logo", {"logo": c.get("l")}))
            dom = _domain(c.get("w"))
            if dom and (dom in official_domains or _norm_url(c.get("w")) in official_urls):
                findings.append(Finding("SITE_REUSE", "Claims the official website", "high", 20,
                                        f"Website {dom} belongs to the official asset", {"website": c.get("w")}))
            if verdict == "unlisted":
                if liq < 1_000:
                    findings.append(Finding("NO_LIQUIDITY", "Negligible liquidity", "medium", 10, f"${liq:,.0f} liquidity", {"liquidity_usd": liq}))
                if mc and liq and mc / max(liq, 1) > 1_000:
                    findings.append(Finding("INFLATED_MCAP", "Claimed market cap far exceeds liquidity", "high", 15,
                                            f"Market cap ${mc:,.0f} vs liquidity ${liq:,.0f}", {"mcap_to_liq": round(mc / max(liq, 1))}))
        hit = threat_index.get(addr.lower())
        if verdict == "unlisted":
            # Only call something a likely impersonator when there is evidence beyond a shared ticker:
            # projects legitimately deploy on chains CMC has not mapped yet.
            codes = {f.code for f in findings}
            # An inflated cap alone is weak (bridged tokens report full supply over thin pools); it only counts
            # together with an exact/disguised ticker and essentially no liquidity.
            strong = bool(codes & STRONG_EVIDENCE) or bool(hit) or (
                "INFLATED_MCAP" in codes and s_type in ("exact", "homoglyph") and liq < STRONG_MAX_LIQUIDITY_USD)
            verdict = "likely_impersonator" if strong else "unverified_lookalike"
        # Weaker verdicts keep their signals, at reduced weight.
        factor = SCORED_VERDICTS.get(verdict, 1.0)
        if factor != 1.0:
            for f in findings:
                f.points = round(f.points * factor, 1)
                if f.severity in ("critical", "high") and f.points < 15:
                    f.severity = "medium" if f.points >= 8 else "low"
        if hit:
            findings.append(Finding("THREAT_FEED", "Listed in Arta Blockchain threat database", "critical", 60,
                                    f"{hit.get('symbol') or ''} flagged {hit.get('risk') or 'high'} on {hit.get('network')}", hit))

        score = min(100.0, sum(f.points for f in findings))
        rows.append({
            "name": c.get("n"), "symbol": c.get("s"), "address": addr, "platform": c.get("plt"), "cmc_id": cid,
            "liquidity_usd": liq, "volume_24h": vol, "market_cap": mc, "price": num(c.get("pu")),
            "website": c.get("w"), "logo": c.get("l"), "created_ms": c.get("pt") or c.get("fpct"),
            "symbol_match": s_type, "name_match": n_type, "similarity": round(max(s_sim, n_sim), 2),
            "verdict": verdict, "score": round(score, 1),
            "level": "none" if verdict.startswith("official") and not hit else risk_level(score),
            "findings": [f.to_dict() for f in findings],
        })

    order = {"likely_impersonator": 0, "unverified_lookalike": 1, "unverified_deployment": 2, "other_listed_asset": 3,
             "official_variant": 4, "official": 5}
    rows.sort(key=lambda r: (order[r["verdict"]], -r["score"], -(r["liquidity_usd"] or 0)))
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    return {"target": {k: v for k, v in target.items() if k != "contracts"} | {"official_contracts": len(official)},
            "counts": counts, "candidates": rows}
