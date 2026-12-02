from arta_intel.analysis.impersonation import (assess_candidates, damerau_levenshtein, has_mixed_script,
                                               match_name, match_symbol, skeleton)
from arta_intel.analysis.market import scan_market
from arta_intel.analysis.stats import robust_z
from arta_intel.analysis.token_risk import score_token

from .conftest import listing_row, load


# ------------------------------------------------------------------ stats
def test_robust_z_flags_outlier_without_masking():
    vals = [1.0, 1.1, 0.9, 1.05, 0.95, 1.0, 50.0, 49.0]
    z = robust_z(vals)
    assert z[6] > 3.5 and z[7] > 3.5  # two outliers do not hide each other
    assert abs(z[0]) < 1


def test_robust_z_small_sample_returns_none():
    assert robust_z([1, 2, 3]) == [None, None, None]


# ------------------------------------------------------------------ market scanner
def _universe():
    rows = [listing_row(i, f"C{i}", 10.0, 1e9 * (1 + i % 7), 5e7 * (1 + i % 5)) for i in range(1, 60)]
    rows.append(listing_row(60, "WASH", 1.0, 5e7, 4e8, name="Washy"))                     # volume 8x mcap
    rows.append(listing_row(61, "USDX", 0.91, 2e9, 1e8, tags=["stablecoin"]))            # 9% de-peg
    rows.append(listing_row(62, "PUMP", 2.0, 3e8, 1e7, pct24=95.0, vchg=900.0))          # shock + spike
    rows.append(listing_row(63, "C1", 1.0, 1e7, 1e5, name="Copycat"))                     # ticker collision
    rows.append(listing_row(64, "DIL", 1.0, 1e8, 1e6, fdv=5e9))                           # FDV 50x
    return rows


def test_market_scan_detects_each_pattern():
    res = scan_market(_universe())
    by = {a["symbol"] + str(a["id"]): a for a in res["assets"]}
    codes = lambda k: {f["code"] for f in by[k]["findings"]}
    assert "UNUSUAL_TURNOVER" in codes("WASH60")
    assert "STABLE_DEPEG" in codes("USDX61")
    assert {"PRICE_SHOCK", "VOLUME_SPIKE"} <= codes("PUMP62")
    assert "TICKER_COLLISION" in codes("C163")
    assert "DILUTION" in codes("DIL64")
    assert res["universe"] == 64
    assert res["assets"][0]["score"] >= res["assets"][-1]["score"]  # sorted by score


def test_stablecoin_not_flagged_for_turnover_and_quote_dict_shape():
    row = listing_row(1, "USDT", 1.0, 1e11, 9e11, tags=["stablecoin"])
    row["quote"] = {"USD": row["quote"][0]}  # v1/v2 dict shape
    res = scan_market([row] + [listing_row(i, f"X{i}", 1, 1e9, 1e7) for i in range(2, 12)])
    usdt = next(a for a in res["assets"] if a["symbol"] == "USDT")
    assert usdt["is_stablecoin"] and not usdt["findings"]


# ------------------------------------------------------------------ impersonation
def test_skeleton_folds_homoglyphs_and_punctuation():
    assert skeleton("USDТ") == "usdt"        # Cyrillic Т
    assert skeleton("U.S.D-T") == "usdt"
    assert has_mixed_script("USDТ")
    assert not has_mixed_script("USDT")


def test_match_symbol_types():
    assert match_symbol("USDT", "usdt")[0] == "exact"
    assert match_symbol("USD.T", "USDT")[0] == "homoglyph"
    assert match_symbol("USDТ", "USDT")[0] == "homoglyph"  # Cyrillic Т
    assert match_symbol("PEPF", "PEPE")[0] == "lookalike"
    assert match_symbol("USDTX", "USDT")[0] == "affix"
    assert match_symbol("BTC", "ETH")[0] is None
    assert match_name("Tether USDt", "Tether USDt")[0] == "name_exact"
    assert match_name("Tether USD", "Tether USDt")[0] == "name_lookalike"
    assert damerau_levenshtein("abcd", "abdc") == 1


def _target():
    info = load("info_sample.json")["data"]["9001"]
    contracts = [(c["platform"]["name"], c["contract_address"]) for c in info["contract_address"]]
    return {"id": 9001, "name": "Sample Dollar", "symbol": "USDX", "contracts": contracts, "websites": info["urls"]["website"]}


def test_assess_search_results_verdicts():
    res = assess_candidates(_target(), load("search_sample.json")["data"]["tks"])
    v = {c["address"]: c["verdict"] for c in res["candidates"]}
    assert v["0x" + "a" * 40] == "official"
    assert v["TSampleTronAddr0001"] == "official"
    assert v["0x" + "d" * 40] == "other_listed_asset"           # different CMC asset sharing the ticker
    assert v["bridge-usdx.sample.near"] == "unverified_deployment"  # unmapped, but deep liquidity
    assert v["FakeSampleMint0001"] == "likely_impersonator"       # exact ticker + mcap 125,000x liquidity
    assert "0x" + "e" * 40 not in v                                # unrelated token ignored
    for c in res["candidates"]:
        if c["verdict"].startswith("official"):
            assert c["score"] == 0 and c["level"] == "none"


def test_shared_ticker_alone_is_not_an_accusation():
    """An unlisted token whose only signal is the same ticker must not be labelled an impersonator."""
    plain = {"n": "Sample Dollar", "s": "USDX", "addr": "NewChainDeploy1", "plt": "Sui", "liq": 20_000, "mc": 50_000}
    r = assess_candidates(_target(), [plain])["candidates"][0]
    assert r["verdict"] == "unverified_lookalike"
    assert r["level"] in ("low", "medium") and r["score"] < 50
    # bridged-style token: full-supply market cap over a real but thin pool is not evidence of fraud
    bridged = {"n": "Sample Dollar", "s": "USDX", "addr": "BridgedOnTron", "plt": "TRON", "liq": 147_000, "mc": 4e8}
    assert assess_candidates(_target(), [bridged])["candidates"][0]["verdict"] == "unverified_lookalike"


def test_social_links_do_not_count_as_official_website():
    target = {"id": 35336, "name": "OFFICIAL TRUMP", "symbol": "TRUMP", "contracts": [],
              "websites": ["https://gettrumpmemes.com/", "https://x.com/realDonaldTrump/status/1880446012168249386"]}
    tweet = {"n": "Official Trump", "s": "TRUMP", "addr": "A1", "plt": "Solana", "liq": 1, "w": "https://x.com/WatcherGuru/status/1"}
    site = {"n": "Official Trump", "s": "TRUMP", "addr": "A2", "plt": "Solana", "liq": 1, "w": "https://www.gettrumpmemes.com"}
    rows = {c["address"]: c for c in assess_candidates(target, [tweet, site])["candidates"]}
    assert "SITE_REUSE" not in {f["code"] for f in rows["A1"]["findings"]}
    assert "SITE_REUSE" in {f["code"] for f in rows["A2"]["findings"]}
    assert rows["A1"]["verdict"] == "unverified_lookalike" and rows["A2"]["verdict"] == "likely_impersonator"


def test_assess_flags_impersonator_with_logo_reuse_and_threat_feed():
    fake = {"n": "Sample Dollar", "s": "USDХ", "addr": "FakeAddr111", "plt": "Solana", "liq": 50, "mc": 9e9,
            "l": "https://s2.coinmarketcap.com/static/img/coins/64x64/9001.png", "w": "https://sampledollar.example"}
    res = assess_candidates(_target(), [fake], {"fakeaddr111": {"network": "solana", "risk": "high"}})
    f = res["candidates"][0]
    codes = {x["code"] for x in f["findings"]}
    assert f["verdict"] == "likely_impersonator"
    assert {"MIXED_SCRIPT", "LOGO_REUSE", "SITE_REUSE", "INFLATED_MCAP", "THREAT_FEED"} <= codes
    assert f["score"] == 100 and f["level"] == "critical"


# ------------------------------------------------------------------ token risk
def test_established_token_scores_low():
    tok = load("token_sample.json")["data"]
    sec = load("security_sample.json")["data"][0]
    r = score_token(tok, sec, tok["pls"], 578_417, None)
    assert r["level"] == "low" and r["established"]
    assert r["token"]["age_days"] > 1000          # contract age, not CMC listing date
    assert r["security"]["checks_flagged"] == 1   # blacklist function
    assert r["top_pool_share"] is not None


def test_honeypot_pattern_scores_critical():
    now = 1_800_000_000_000
    tok = {"n": "Scam", "sym": "SCAM", "addr": "0xabc", "plt": "BSC", "p": "0.1", "mcap": "5000000", "liqUsd": "3000",
           "pubAt": str(now - 3_600_000), "sts": [{"tp": "24h", "vu": "90000", "nb": "120", "ns": "0", "but": "80", "sut": "0", "pc": 3.5}]}
    sec = {"securityLevel": "danger", "extra": {"buyTax": "0", "sellTax": "0.99"}, "evmDisplay": {"honeypotStatus": "Yes"},
           "securityItems": [{"code": "Mintable", "riskCode": "mintable", "riskyLevel": "r", "isHit": True, "des": "x"}]}
    r = score_token(tok, sec, [], 12, None, now_ms=now)
    codes = {f["code"] for f in r["findings"]}
    assert {"HONEYPOT", "NO_SELLS", "SELL_TAX", "LOW_LIQUIDITY", "FEW_HOLDERS", "NEW_TOKEN", "WASH_VOLUME"} <= codes
    assert r["score"] == 100 and r["level"] == "critical"


def test_holder_concentration_excludes_pools_and_normalises_percent():
    from arta_intel.analysis.token_risk import holder_concentration
    holders = [{"walletAddress": "0xpool", "percent": "40"}, {"walletAddress": "0xa", "percent": "30"},
               {"walletAddress": "0xb", "percent": "25"}, {"walletAddress": "0x000000000000000000000000000000000000dead", "percent": "5"}]
    c = holder_concentration(holders, {"0xpool"})
    assert c["top10_share"] == 0.55 and c["top1_share"] == 0.3
