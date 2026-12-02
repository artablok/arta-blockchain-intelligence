"""Application service layer: orchestrates CMC API calls and the analysis modules.

Every public method returns a JSON-serialisable dict that includes ``api_calls`` —
the exact CMC requests (endpoint, params, source, credits, CMC timestamp) behind the result.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from .analysis.impersonation import assess_candidates
from .analysis.market import scan_market
from .analysis.models import Finding, num, risk_level
from .analysis.token_risk import score_token
from .cmc import endpoints as ep
from .cmc.client import CMCClient, CMCError, PlanRequired
from .config import Settings
from .threatfeed import ThreatFeed

PLATFORM_ALIASES = {
    "eth": "ethereum", "ethereum": "ethereum", "erc20": "ethereum",
    "bsc": "bsc", "bnb": "bsc", "bnb smart chain": "bsc", "bnb smart chain (bep20)": "bsc", "bep20": "bsc",
    "sol": "solana", "solana": "solana",
    "base": "base", "arbitrum": "arbitrum", "arbitrum one": "arbitrum", "polygon": "polygon", "tron": "tron",
    "trx": "tron", "avalanche": "avalanche", "avalanche c-chain": "avalanche", "optimism": "optimism", "sui": "sui",
    "sui network": "sui", "ton": "ton", "aptos": "aptos",
}

# Default "brand protection" watchlist: the assets most often impersonated in wallet dust attacks.
DEFAULT_WATCHLIST = ["USDT", "USDC", "ETH", "PEPE", "TRUMP"]


def platform_slug(name: str | None) -> str:
    n = (name or "").strip().lower()
    return PLATFORM_ALIASES.get(n, n.split(" ")[0] if n else "")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _calls(bucket) -> list[dict]:
    return [
        {"endpoint": c.endpoint, "method": c.method, "params": c.params, "source": c.source, "http_status": c.http_status,
         "error_code": c.error_code, "credit_count": c.credit_count, "elapsed_ms": c.elapsed_ms, "cmc_timestamp": c.cmc_timestamp,
         "note": c.note}
        for c in bucket
    ]


class Intel:
    def __init__(self, settings: Settings | None = None, client: CMCClient | None = None, feed: ThreatFeed | None = None):
        self.settings = settings or Settings()
        self.client = client or CMCClient(self.settings)
        self.feed = feed or ThreatFeed(self.settings)

    # ------------------------------------------------------------------ helpers
    def _safe(self, fn: Callable[[], Any], errors: list, label: str):
        try:
            return fn()
        except CMCError as exc:
            errors.append({"section": label, "code": exc.code, "message": str(exc)})
            return None

    def _envelope(self, kind: str, bucket, payload: dict, errors: list | None = None) -> dict:
        return {"kind": kind, "generated_at": _now(), "data_source": self.settings.effective_source(),
                **payload, "errors": errors or [], "api_calls": _calls(bucket)}

    # ------------------------------------------------------------------ overview
    def overview(self) -> dict:
        errors: list = []
        with self.client.collect() as bucket:
            gm = self._safe(lambda: ep.global_metrics(self.client), errors, "global_metrics")
            fng = self._safe(lambda: ep.fear_and_greed(self.client), errors, "fear_and_greed")
            fng_hist = self._safe(lambda: ep.fear_and_greed_history(self.client, 30), errors, "fear_and_greed_history")
            alt = self._safe(lambda: ep.altcoin_season(self.client), errors, "altcoin_season")
            idx = self._safe(lambda: ep.cmc100(self.client), errors, "cmc100")
        q = {}
        if gm:
            quote = gm.get("quote") or {}
            q = quote.get("USD") if isinstance(quote, dict) else (quote[0] if quote else {})
        return self._envelope("overview", bucket, {
            "global": {
                "total_market_cap": num(q.get("total_market_cap")) if q else None,
                "total_volume_24h": num(q.get("total_volume_24h")) if q else None,
                "market_cap_change_24h": num(q.get("total_market_cap_yesterday_percentage_change")) if q else None,
                "stablecoin_market_cap": num(q.get("stablecoin_market_cap")) if q else None,
                "defi_market_cap": num(q.get("defi_market_cap")) if q else None,
                "btc_dominance": num(gm.get("btc_dominance")) if gm else None,
                "eth_dominance": num(gm.get("eth_dominance")) if gm else None,
                "active_cryptocurrencies": gm.get("active_cryptocurrencies") if gm else None,
                "active_exchanges": gm.get("active_exchanges") if gm else None,
            },
            "fear_greed": fng,
            "fear_greed_history": fng_hist,
            "altcoin_season": alt,
            "cmc100": idx,
        }, errors)

    # ------------------------------------------------------------------ market anomalies
    def market_scan(self, limit: int = 200) -> dict:
        limit = max(10, min(int(limit), 5000))
        with self.client.collect() as bucket:
            rows = ep.listings_latest(self.client, limit=limit)
        result = scan_market(rows)
        return self._envelope("market_scan", bucket, result)

    # ------------------------------------------------------------------ token deep scan
    def token_scan(self, platform: str, address: str, deep: bool = True) -> dict:
        plat = platform_slug(platform)
        errors: list = []
        with self.client.collect() as bucket:
            token = ep.dex_token(self.client, plat, address)
            if not token:
                raise CMCError(f"Token {address} not found on {plat}", code="NOT_FOUND")
            sec = self._safe(lambda: ep.dex_security(self.client, plat, address), errors, "security")
            pools = self._safe(lambda: ep.dex_pools(self.client, plat, address, 10), errors, "pools") or token.get("pls")
            count = self._safe(lambda: ep.dex_holder_count(self.client, plat, address), errors, "holders_count")
            holders = self._safe(lambda: ep.dex_holders(self.client, plat, address), errors, "holders_list") if deep else None
            identity = self._identity_check(token, errors)
        hit = self.feed.lookup(address)
        result = score_token(token, sec, pools, count, holders, hit, extra=identity["findings"])
        result["platform_slug"] = plat
        result["identity"] = identity["summary"]
        return self._envelope("token_scan", bucket, result, errors)

    def _identity_check(self, token: dict, errors: list) -> dict:
        """Does this contract carry the ticker of a CMC-listed asset without being one of its deployments?"""
        sym = (token.get("sym") or "").strip()
        out: dict = {"findings": [], "summary": None}
        if not sym or len(sym) > 20:
            return out
        try:
            target = self.resolve_target(sym)
        except CMCError as exc:
            if exc.code != "NOT_FOUND":
                errors.append({"section": "identity", "code": exc.code, "message": str(exc)})
            return out
        cand = {"n": token.get("n"), "s": sym, "addr": token.get("addr"), "plt": token.get("plt"), "liq": token.get("liqUsd"),
                "mc": token.get("mcap"), "l": token.get("lg"), "w": token.get("web"), "cid": token.get("cid")}
        rows = assess_candidates(target, [cand])["candidates"]
        if not rows:
            return out
        row = rows[0]
        out["summary"] = {"matches_asset": f"{target['name']} ({target['symbol']})", "cmc_id": target["id"], "rank": target.get("rank"),
                          "verdict": row["verdict"]}
        why = f"Uses the ticker {sym} but is not one of the {len(target['contracts'])} official contracts of CMC asset #{target['id']}"
        if row["verdict"] == "likely_impersonator":
            out["findings"].append(Finding("IMPERSONATION", f"Likely impersonates {target['name']} (CMC rank #{target.get('rank')})", "critical", 40,
                                           why + "; independent evidence below", {"cmc_id": target["id"]}))
            for f in row["findings"]:
                if f["code"] in ("MIXED_SCRIPT", "LOGO_REUSE", "SITE_REUSE", "INFLATED_MCAP"):
                    out["findings"].append(Finding(f["code"], f["title"], f["severity"], f["points"], f["detail"], f["evidence"]))
        elif row["verdict"] == "unverified_lookalike":
            # A shared ticker alone is a reason to verify, not an accusation: no hard fail.
            out["findings"].append(Finding("TICKER_SHARED", f"Not an official {target['symbol']} contract", "medium", 15,
                                           why + ". Verify the contract before trading.", {"cmc_id": target["id"]}))
        return out

    # ------------------------------------------------------------------ search
    def search(self, q: str, limit: int = 30) -> dict:
        with self.client.collect() as bucket:
            tks = ep.dex_search(self.client, q, limit=limit)
        rows = [{
            "name": t.get("n"), "symbol": t.get("s"), "address": t.get("addr"), "platform": t.get("plt"),
            "platform_slug": platform_slug(t.get("plt")), "cmc_id": t.get("cid"), "price": num(t.get("pu")),
            "liquidity_usd": num(t.get("liq")), "volume_24h": num(t.get("v24h")), "market_cap": num(t.get("mc")),
            "logo": t.get("l"), "threat": self.feed.lookup(t.get("addr")),
        } for t in tks]
        return self._envelope("search", bucket, {"query": q, "results": rows})

    # ------------------------------------------------------------------ impersonation
    def resolve_target(self, symbol: str) -> dict:
        data = ep.quotes_latest(self.client, symbol=symbol.upper())
        items = data if isinstance(data, list) else (data.get(symbol.upper()) or [])
        if isinstance(items, dict):
            items = [items]
        if not items:
            raise CMCError(f"No CoinMarketCap asset with symbol {symbol}", code="NOT_FOUND")
        best = min(items, key=lambda x: x.get("cmc_rank") or 1e9)
        info = ep.crypto_info(self.client, id=str(best["id"])).get(str(best["id"])) or {}
        contracts = [((c.get("platform") or {}).get("name", ""), c.get("contract_address", "")) for c in info.get("contract_address") or []]
        plat = best.get("platform") or info.get("platform")
        if isinstance(plat, dict) and plat.get("token_address"):
            contracts.append((plat.get("name", ""), plat["token_address"]))
        return {"id": best["id"], "name": best.get("name"), "symbol": best.get("symbol"), "slug": best.get("slug"),
                "rank": best.get("cmc_rank"), "contracts": contracts, "websites": (info.get("urls") or {}).get("website") or [],
                "logo": info.get("logo")}

    def impersonation(self, symbol: str, limit: int = 50) -> dict:
        with self.client.collect() as bucket:
            target = self.resolve_target(symbol)
            cands = ep.dex_search(self.client, target["symbol"], limit=limit)
            if target["name"] and target["name"].strip().upper() != target["symbol"].upper():
                try:
                    cands += ep.dex_search(self.client, target["name"], limit=limit)
                except CMCError:
                    pass
        result = assess_candidates(target, cands, self.feed.index())
        return self._envelope("impersonation", bucket, result)

    def brand_protection(self, symbols: list[str] | None = None) -> dict:
        symbols = [s.strip().upper() for s in (symbols or DEFAULT_WATCHLIST) if s.strip()][:10]
        out, errors = [], []
        with self.client.collect() as bucket:
            for s in symbols:
                try:
                    r = self.impersonation(s)
                except CMCError as exc:
                    errors.append({"section": s, "code": exc.code, "message": str(exc)})
                    continue
                likely = [c for c in r["candidates"] if c["verdict"] == "likely_impersonator"]
                review = [c for c in r["candidates"] if c["verdict"] == "unverified_lookalike"]
                out.append({"symbol": s, "target": r["target"], "counts": r["counts"],
                            "max_score": max((c["score"] for c in likely + review), default=0),
                            "top_suspects": (likely + review)[:5]})
        return self._envelope("brand_protection", bucket, {"watchlist": out}, errors)

    # ------------------------------------------------------------------ new launches (Startup tier)
    def new_launches(self, platform_ids: str = "1,14,16,199", limit: int = 50) -> dict:
        """Platform ids from GET /v1/dex/platform/list: 1 Ethereum, 14 BSC, 16 Solana, 199 Base."""
        with self.client.collect() as bucket:
            try:
                rows = ep.dex_new_tokens(self.client, platform_ids, limit)
            except PlanRequired as exc:
                return self._envelope("new_launches", bucket, {"tokens": [], "plan_required": True},
                                      [{"section": "new_launches", "code": exc.code, "message": str(exc)}])
        tokens = []
        for t in rows:
            # /v1/dex/new/list documents sts[].pc in percent (5.23 = +5.23%); score_token expects a fraction.
            t = {**t, "sts": [{**s, "pc": (num(s.get("pc")) / 100 if num(s.get("pc")) is not None else None)} for s in t.get("sts") or []]}
            holder_count = t.get("hcnt") or t.get("hld")
            r = score_token(t, None, [], int(holder_count) if holder_count else None, None, self.feed.lookup(t.get("addr")))
            extra: list[Finding] = []
            thr, dhr = num(t.get("thr")), num(t.get("dhr"))
            if thr is not None:
                thr_f = thr / 100 if thr > 1 else thr
                if thr_f > 0.3:
                    extra.append(Finding("TOP_HOLDER", "Single wallet holds a large share", "high", 15, f"Top holder {thr_f:.0%}", {"top_holder_rate": thr_f}))
            if dhr is not None:
                dhr_f = dhr / 100 if dhr > 1 else dhr
                if dhr_f > 0.1:
                    extra.append(Finding("DEV_HOLDING", "Developer still holds supply", "medium", 10, f"Developer holds {dhr_f:.0%}", {"dev_holder_rate": dhr_f}))
            if extra:
                r["findings"] = sorted(r["findings"] + [e.to_dict() for e in extra], key=lambda d: -d["points"])
                r["score"] = round(min(100.0, r["score"] + sum(e.points for e in extra)), 1)
                r["level"] = risk_level(r["score"])
            r["token"]["source"] = t.get("tsrc")
            r["token"]["security_status"] = t.get("rl")
            tokens.append(r)
        tokens.sort(key=lambda r: -r["score"])
        return self._envelope("new_launches", bucket, {"tokens": tokens})

    # ------------------------------------------------------------------ status
    def status(self) -> dict:
        return {"settings": self.settings.public_view(), "usage": self.client.usage_summary(),
                "threat_feed_entries": len(self.feed.index())}

