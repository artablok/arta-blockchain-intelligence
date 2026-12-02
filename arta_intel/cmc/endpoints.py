"""Thin, explicit wrappers around the CoinMarketCap endpoints this product uses.

Every function names its endpoint literally so the integration is easy to audit
(the hackathon asks for the endpoints used to be named explicitly).
"""

from __future__ import annotations

from typing import Any

from .client import CMCClient

def key_info(c: CMCClient) -> dict:
    """GET /v1/key/info — plan, rate limits and credit usage of the configured key (costs 0 credits)."""
    return c.get("/v1/key/info", ttl=0).get("data") or {}


# ---------------------------------------------------------------- CEX / market data


def listings_latest(c: CMCClient, limit: int = 200, start: int = 1, sort: str = "market_cap") -> list[dict]:
    """GET /v3/cryptocurrency/listings/latest"""
    r = c.get("/v3/cryptocurrency/listings/latest", {"start": start, "limit": limit, "convert": "USD", "sort": sort})
    return r.get("data") or []


def quotes_latest(c: CMCClient, *, symbol: str | None = None, id: str | None = None) -> dict:
    """GET /v3/cryptocurrency/quotes/latest"""
    r = c.get("/v3/cryptocurrency/quotes/latest", {"symbol": symbol, "id": id, "convert": "USD", "skip_invalid": "true"})
    return r.get("data") or {}


def crypto_info(c: CMCClient, *, id: str | None = None, symbol: str | None = None, address: str | None = None) -> dict:
    """GET /v2/cryptocurrency/info (metadata incl. contract addresses per chain)"""
    r = c.get("/v2/cryptocurrency/info", {"id": id, "symbol": symbol, "address": address, "skip_invalid": "true"}, ttl=86400)
    return r.get("data") or {}


def crypto_map(c: CMCClient, symbol: str | None = None, limit: int = 5000) -> list[dict]:
    """GET /v1/cryptocurrency/map"""
    r = c.get("/v1/cryptocurrency/map", {"symbol": symbol, "limit": None if symbol else limit}, ttl=86400)
    return r.get("data") or []


def global_metrics(c: CMCClient) -> dict:
    """GET /v1/global-metrics/quotes/latest"""
    return c.get("/v1/global-metrics/quotes/latest", {"convert": "USD"}).get("data") or {}


def fear_and_greed(c: CMCClient) -> dict:
    """GET /v3/fear-and-greed/latest"""
    return c.get("/v3/fear-and-greed/latest").get("data") or {}


def fear_and_greed_history(c: CMCClient, limit: int = 30) -> list[dict]:
    """GET /v3/fear-and-greed/historical"""
    return c.get("/v3/fear-and-greed/historical", {"limit": limit}, ttl=3600).get("data") or []


def altcoin_season(c: CMCClient) -> dict:
    """GET /v1/altcoin-season-index/latest"""
    return c.get("/v1/altcoin-season-index/latest").get("data") or {}


def cmc100(c: CMCClient) -> dict:
    """GET /v3/index/cmc100-latest"""
    return c.get("/v3/index/cmc100-latest").get("data") or {}


def trending_gainers_losers(c: CMCClient, limit: int = 20) -> list[dict]:
    """GET /v1/cryptocurrency/trending/gainers-losers (Startup tier)"""
    return c.get("/v1/cryptocurrency/trending/gainers-losers", {"limit": limit, "time_period": "24h"}).get("data") or []


# ---------------------------------------------------------------- DEX / on-chain data


def dex_search(c: CMCClient, q: str, limit: int = 50, platform: str | None = None) -> list[dict]:
    """GET /v1/dex/search"""
    r = c.get("/v1/dex/search", {"q": q, "limit": limit, "platform": platform})
    data = r.get("data") or {}
    return data.get("tks") or []


def dex_token(c: CMCClient, platform: str, address: str) -> dict:
    """GET /v1/dex/token"""
    return c.get("/v1/dex/token", {"platform": platform, "address": address}).get("data") or {}


def dex_security(c: CMCClient, platform: str, address: str) -> dict:
    """GET /v1/dex/security/detail"""
    data = c.get("/v1/dex/security/detail", {"platformName": platform, "address": address}, ttl=3600).get("data")
    if isinstance(data, list):
        return data[0] if data else {}
    return data or {}


def dex_pools(c: CMCClient, platform: str, address: str, size: int = 10) -> list[dict]:
    """GET /v1/dex/token/pools"""
    return c.get("/v1/dex/token/pools", {"platform": platform, "address": address, "size": size}).get("data") or []


def dex_holder_count(c: CMCClient, platform: str, address: str) -> int | None:
    """GET /v1/dex/holders/count"""
    data = c.get("/v1/dex/holders/count", {"platform": platform, "tokenAddress": address}, ttl=900).get("data") or {}
    try:
        return int(data.get("count"))
    except (TypeError, ValueError):
        return None


def dex_holders(c: CMCClient, platform: str, address: str) -> list[dict]:
    """POST /v1/dex/holders/list"""
    body = {"tokenAddress": address, "platform": platform, "tag": "tag_all"}
    data = c.post("/v1/dex/holders/list", body, ttl=900).get("data") or {}
    return data.get("holders") or []


def dex_spot_pairs(c: CMCClient, network_slug: str = "ethereum", limit: int = 50, sort: str = "volume_24h") -> list[dict]:
    """GET /v4/dex/spot-pairs/latest"""
    r = c.get("/v4/dex/spot-pairs/latest", {"network_slug": network_slug, "limit": limit, "sort": sort, "sort_dir": "desc"})
    return r.get("data") or []


def dex_new_tokens(c: CMCClient, platform_ids: str = "1,14,16", page_size: int = 50) -> list[dict]:
    """POST /v1/dex/new/list (Startup tier) — freshly launched DEX tokens."""
    body: dict[str, Any] = {"platformIds": platform_ids, "pageSize": page_size, "sortBy": "pubAt", "sortType": "desc"}
    data = c.post("/v1/dex/new/list", body, ttl=60).get("data") or {}
    if isinstance(data, list):  # tolerate a bare list
        return data
    return data.get("leaderboardList") or data.get("list") or []
