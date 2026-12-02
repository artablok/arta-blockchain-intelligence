import json
from pathlib import Path

import httpx
import pytest

from arta_intel.cmc.client import CMCClient
from arta_intel.config import Settings
from arta_intel.service import Intel
from arta_intel.threatfeed import ThreatFeed

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def listing_row(i, symbol, price, mcap, vol, pct24=1.0, vchg=5.0, tags=None, pairs=100, fdv=None, name=None):
    return {
        "id": i, "name": name or symbol.title(), "symbol": symbol, "slug": symbol.lower(), "cmc_rank": i,
        "num_market_pairs": pairs, "tags": tags or [],
        "quote": [{"symbol": "USD", "id": 2781, "price": price, "market_cap": mcap, "volume_24h": vol,
                   "volume_change_24h": vchg, "percent_change_1h": 0.1, "percent_change_24h": pct24,
                   "percent_change_7d": 2.0, "fully_diluted_market_cap": fdv or mcap,
                   "dex_volume_24h": vol * 0.05, "cex_volume_24h": vol * 0.95}],
    }


@pytest.fixture
def settings(tmp_path):
    return Settings(api_key="test-key-0000", mode="live", cache_dir=tmp_path / "cache",
                    snapshot_dir=tmp_path / "snaps", rate_per_min=100000, threat_feed_url="off")


def route_fixtures(request: httpx.Request) -> httpx.Response:
    """Serve synthetic fixtures (CMC response shapes, invented data) by endpoint path."""
    p = request.url.path.replace("/public-api", "")
    table = {
        "/v1/dex/token": "token_sample.json",
        "/v1/dex/security/detail": "security_sample.json",
        "/v1/dex/search": "search_sample.json",
        "/v3/cryptocurrency/quotes/latest": "quotes_sample.json",
        "/v2/cryptocurrency/info": "info_sample.json",
    }
    if p in table:
        return httpx.Response(200, json=load(table[p]))
    if p == "/v1/dex/token/pools":
        return httpx.Response(200, json={"data": load("token_sample.json")["data"]["pls"], "status": {"error_code": 0, "credit_count": 1}})
    if p == "/v1/dex/holders/count":
        return httpx.Response(200, json={"data": {"count": "578417"}, "status": {"error_code": "0", "credit_count": 1}})
    if p == "/v1/dex/holders/list":
        return httpx.Response(200, json={"data": {"holders": []}, "status": {"error_code": "0", "credit_count": 1}})
    if p == "/v1/dex/new/list":
        return httpx.Response(403, json={"status": {"error_code": 1006, "error_message": "Your API Key subscription plan doesn't support this endpoint."}})
    return httpx.Response(404, json={"status": {"error_code": 404, "error_message": "not mocked"}})


@pytest.fixture
def intel(settings):
    client = CMCClient(settings, transport=httpx.MockTransport(route_fixtures))
    return Intel(settings, client, ThreatFeed(settings))
