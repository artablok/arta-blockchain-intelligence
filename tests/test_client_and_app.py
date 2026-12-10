import json

import httpx
import pytest
from fastapi.testclient import TestClient

from arta_intel import reports
from arta_intel.cmc.client import CMCClient, CMCError, PlanRequired, snapshot_name
from arta_intel.config import Settings
from arta_intel.threatfeed import parse_feed
from arta_intel.web.app import create_app


def ok(data, credits=1):
    return httpx.Response(200, json={"data": data, "status": {"error_code": 0, "credit_count": credits, "timestamp": "2026-12-02T00:00:00Z"}})


def test_live_call_sends_key_header_and_never_logs_it(settings):
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["key"] = req.headers.get("X-CMC_PRO_API_KEY")
        return ok([{"id": 1}])

    c = CMCClient(settings, transport=httpx.MockTransport(handler))
    c.get("/v3/cryptocurrency/listings/latest", {"limit": 1})
    assert seen["key"] == "test-key-0000"
    assert seen["url"].startswith("https://pro-api.coinmarketcap.com/v3/")
    assert "test-key-0000" not in json.dumps(c.call_log())
    assert c.call_log()[0]["source"] == "live" and c.call_log()[0]["credit_count"] == 1


def test_keyless_mode_uses_public_prefix_without_key(settings):
    settings.mode, settings.api_key = "keyless", None
    seen = {}

    def handler(req):
        seen["url"], seen["key"] = str(req.url), req.headers.get("X-CMC_PRO_API_KEY")
        return ok({})

    CMCClient(settings, transport=httpx.MockTransport(handler)).get("/v3/fear-and-greed/latest")
    assert "/public-api/v3/fear-and-greed/latest" in seen["url"] and seen["key"] is None


def test_cache_prevents_second_network_call(settings):
    n = {"calls": 0}

    def handler(req):
        n["calls"] += 1
        return ok({"value": 50})

    c = CMCClient(settings, transport=httpx.MockTransport(handler))
    c.get("/v3/fear-and-greed/latest")
    c.get("/v3/fear-and-greed/latest")
    assert n["calls"] == 1
    assert [x["source"] for x in c.call_log()] == ["cache", "live"]
    assert c.call_log()[0]["credit_count"] == 0


def test_retries_on_429_then_succeeds(settings, monkeypatch):
    monkeypatch.setattr("arta_intel.cmc.client.time.sleep", lambda s: None)
    seq = [httpx.Response(429, json={"status": {"error_code": 1008, "error_message": "minute limit"}}), ok({"v": 1})]
    c = CMCClient(settings, transport=httpx.MockTransport(lambda r: seq.pop(0)))
    assert c.get("/v3/fear-and-greed/latest")["data"] == {"v": 1}


def test_rate_limiter_allows_bursts_but_caps_per_minute(monkeypatch):
    from arta_intel.cmc import client as mod
    clock = {"t": 1000.0}
    slept = []
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock["t"])

    def fake_sleep(s):
        slept.append(s)
        clock["t"] += s

    monkeypatch.setattr(mod.time, "sleep", fake_sleep)
    lim = mod._RateLimiter(3)
    for _ in range(3):
        lim.wait()
    assert slept == []          # burst of 3 is immediate
    lim.wait()                  # 4th call waits for the window to roll
    assert len(slept) == 1 and 59 < slept[0] <= 60.1


def test_plan_error_maps_to_plan_required(settings):
    c = CMCClient(settings, transport=httpx.MockTransport(
        lambda r: httpx.Response(403, json={"status": {"error_code": 1006, "error_message": "plan"}})))
    with pytest.raises(PlanRequired):
        c.post("/v1/dex/new/list", {"pageSize": 5})


def test_startup_endpoint_blocked_without_key(settings):
    settings.mode, settings.api_key = "keyless", None
    c = CMCClient(settings, transport=httpx.MockTransport(lambda r: ok({})))
    with pytest.raises(PlanRequired):
        c.post("/v1/dex/new/list", {})


def test_record_then_replay_offline(settings):
    settings.record_snapshots = True
    CMCClient(settings, transport=httpx.MockTransport(lambda r: ok({"value": 42}))).get("/v3/fear-and-greed/latest")
    assert (settings.snapshot_dir / snapshot_name("GET", "/v3/fear-and-greed/latest", {}, None)).exists()
    offline = Settings(mode="replay", cache_dir=settings.cache_dir / "x", snapshot_dir=settings.snapshot_dir, threat_feed_url="off")

    def boom(req):
        raise AssertionError("network must not be used in replay mode")

    c = CMCClient(offline, transport=httpx.MockTransport(boom))
    assert c.get("/v3/fear-and-greed/latest")["data"]["value"] == 42
    with pytest.raises(CMCError):
        c.get("/v3/index/cmc100-latest")


def test_threat_feed_parses_both_published_formats():
    a = parse_feed({"source": "Arta", "tokens": [{"network": "ethereum", "address": "0xAbC", "symbol": "USD.T", "risk": "high"}]})
    b = parse_feed([{"network": "Solana", "scam_tokens": [{"address": "So1", "symbol": "USDT", "type": "Dust Attack"}]}])
    assert a["0xabc"]["symbol"] == "USD.T" and b["so1"]["type"] == "Dust Attack"


# ------------------------------------------------------------------ service + web
def test_token_scan_end_to_end_with_evidence(intel):
    r = intel.token_scan("Ethereum", "0x" + "1" * 40)
    endpoints = {c["endpoint"] for c in r["api_calls"]}
    assert {"/v1/dex/token", "/v1/dex/security/detail", "/v1/dex/token/pools", "/v1/dex/holders/count", "/v1/dex/holders/list"} <= endpoints
    assert r["token"]["symbol"] == "SMPL" and r["level"] == "low"


def test_token_scan_flags_ticker_impersonation(intel, monkeypatch):
    from arta_intel.cmc import endpoints as ep
    fake = {"n": "Sample Dollar", "sym": "USDX", "addr": "FakeUsdxMint", "plt": "Solana", "p": "1", "mcap": "9000000000",
            "liqUsd": "40", "lg": "https://s2.coinmarketcap.com/static/img/coins/64x64/9001.png", "sts": []}
    monkeypatch.setattr(ep, "dex_token", lambda c, p, a: fake)
    r = intel.token_scan("solana", "FakeUsdxMint")
    codes = {f["code"] for f in r["findings"]}
    assert {"IMPERSONATION", "LOGO_REUSE"} <= codes
    assert r["identity"]["verdict"] == "likely_impersonator" and r["level"] == "critical"


def test_new_launches_ready_for_startup_tier(settings):
    """Shape follows the documented V1_DEX_New_List response; values are invented."""
    from arta_intel.service import Intel
    from arta_intel.threatfeed import ThreatFeed
    now_ms = 1_800_000_000_000
    row = {"n": "Fresh", "sym": "FRSH", "addr": "FreshMint1", "plt": "Solana", "mcap": "80000", "liqUsd": "4000",
           "pubAt": str(now_ms), "hcnt": 35, "thr": "45.0", "dhr": "12.5", "tsrc": "pump.fun", "rl": "1",
           "sts": [{"tp": "24h", "vu": "120000", "nb": "300", "ns": "0", "but": "150", "sut": "0", "pc": 250.0}]}
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return ok({"leaderboardList": [row], "hasNextPage": False})

    c = CMCClient(settings, transport=httpx.MockTransport(handler))
    r = Intel(settings, c, ThreatFeed(settings)).new_launches()
    assert seen["body"]["platformIds"] == "1,14,16,199"
    t = r["tokens"][0]
    codes = {f["code"] for f in t["findings"]}
    assert {"NO_SELLS", "TOP_HOLDER", "DEV_HOLDING", "LOW_LIQUIDITY", "FEW_HOLDERS", "PRICE_SWING"} <= codes
    assert t["token"]["pct_24h"] == 2.5  # percent converted to fraction
    assert t["level"] == "critical"


def test_impersonation_end_to_end(intel):
    r = intel.impersonation("USDX")
    assert r["target"]["id"] == 9001
    assert r["counts"].get("official", 0) >= 1


def test_web_api_and_reports(intel):
    app = TestClient(create_app(intel))
    assert app.get("/").status_code == 200
    assert app.get("/api/status").json()["settings"]["api_key_configured"] is True
    assert "test-key" not in app.get("/api/status").text
    r = app.get("/api/token/scan", params={"platform": "ethereum", "address": "0x" + "1" * 40})
    assert r.status_code == 200
    html = app.get("/api/report/token_scan?fmt=html").text
    assert "API evidence" in html and "/v1/dex/security/detail" in html
    md = app.get("/api/report/token_scan?fmt=md").text
    assert md.startswith("# Token Risk Report")
    assert app.get("/api/new-launches").json()["plan_required"] is True
    assert app.get("/api/report/market_scan").status_code == 404


def test_report_html_escapes_hostile_token_names():
    res = {"kind": "impersonation", "generated_at": "2026-12-02T00:00:00", "data_source": "live", "api_calls": [],
           "target": {"id": 1, "name": "X", "symbol": "X", "rank": 1, "official_contracts": 0}, "counts": {},
           "candidates": [{"verdict": "likely_impersonator", "name": "<script>alert(1)</script>", "symbol": "<img src=x>",
                           "platform": "BSC", "address": "0x1", "liquidity_usd": 1, "score": 50, "findings": []}]}
    out = reports.to_html(res)
    assert "<script>alert" not in out and "&lt;script&gt;" in out


def test_scores_are_shown_exactly_not_rounded():
    """Dashboard gauge and reports must show the same exact score (e.g. 2.5, not 2 or 3)."""
    from arta_intel.reports import _score
    assert _score(2.5) == "2.5" and _score(100.0) == "100" and _score(48) == "48" and _score(None) == "—"
    res = {"kind": "token_scan", "generated_at": "2026-12-02T00:00:00", "data_source": "live", "api_calls": [], "score": 2.5,
           "level": "low", "findings": [], "pools": [], "security": None, "identity": None,
           "token": {"name": "S", "symbol": "S", "address": "0x1", "platform": "Ethereum", "price": 1, "market_cap": 1,
                     "liquidity_usd": 1, "volume_24h": 1, "holders": 1, "age_days": 1, "creator": None, "owner": None,
                     "flow_24h": {"buys": 0, "sells": 0, "unique_buyers": 0, "unique_sellers": 0}}}
    assert "2.5/100" in reports.to_html(res) and "2.5/100" in reports.to_markdown(res)


def test_api_calls_endpoint_fails_closed_and_requires_admin_key(intel):
    app = TestClient(create_app(intel))
    assert app.get("/api/calls").status_code == 404
    intel.settings.api_admin_key = "admin-test-secret"
    assert app.get("/api/calls").status_code == 404
    response = app.get("/api/calls", headers={"X-ARTA-ADMIN-KEY": "admin-test-secret"})
    assert response.status_code == 200
    assert "test-key-0000" not in response.text


def test_api_client_rate_limit_is_enforced(intel):
    intel.settings.api_client_requests_per_min = 1
    app = TestClient(create_app(intel))
    assert app.get("/api/status").status_code == 200  # status is low-cost and exempt
    assert app.get("/api/overview").status_code == 200
    limited = app.get("/api/overview")
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "CLIENT_RATE_LIMIT"


def test_report_results_are_isolated_between_browser_sessions(intel):
    first = TestClient(create_app(intel))
    second = TestClient(first.app)
    scan = first.get("/api/token/scan", params={"platform": "ethereum", "address": "0x" + "1" * 40})
    assert scan.status_code == 200
    assert first.get("/api/report/token_scan?fmt=json").status_code == 200
    assert second.get("/api/report/token_scan?fmt=json").status_code == 404


def test_market_scan_limit_is_bounded_by_server_setting(intel):
    intel.settings.max_market_scan_limit = 100
    app = TestClient(create_app(intel))
    response = app.get("/api/market/scan", params={"limit": 5000})
    assert response.status_code == 422


def test_brand_watchlist_is_bounded(intel):
    app = TestClient(create_app(intel))
    symbols = ",".join(["A"] * 11)
    response = app.get("/api/brand-protection", params={"symbols": symbols})
    assert response.status_code == 422
