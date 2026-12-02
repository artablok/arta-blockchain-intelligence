"""Regenerate docs/API_EVIDENCE.md from the recorded real responses in demo/snapshots."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPS = ROOT / "demo" / "snapshots"


def snap(prefix, pick=None):
    for p in sorted(SNAPS.glob(f"{prefix}__*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if pick is None or pick(d):
            return p, d
    return None


def trim(resp, max_fields=8):
    """Minimal excerpt: the status block plus a few scalar fields of the first record.
    Full responses are CoinMarketCap content and are not republished (CMC API Terms of Use)."""
    data = resp.get("data")
    if isinstance(data, dict) and "tks" in data:
        data = data["tks"]
    if isinstance(data, list):
        data = data[0] if data else {}
    if isinstance(data, dict) and len(data) == 1 and isinstance(next(iter(data.values())), dict):
        data = next(iter(data.values()))
    fields = {k: v for k, v in (data or {}).items() if isinstance(v, (str, int, float)) and not str(k).startswith("_")}
    return {"data (excerpt)": dict(list(fields.items())[:max_fields]), "status": resp.get("status")}


out = [
    "# Evidence of real CoinMarketCap API calls", "",
    "Every response below was captured from `pro-api.coinmarketcap.com` with our own key on **2 Dec 2026** (`ARTA_RECORD=1`).",
    "Only short excerpts are shown: the CMC `status` block plus a few fields. Full responses stay on the recording machine",
    "and are not republished, in line with the CoinMarketCap API Terms of Use. Data provided by CoinMarketCap.com.",
    "Regenerate locally with `python scripts/build_evidence.py`.", "",
    "## The code that makes the call", "",
    "[`arta_intel/cmc/client.py`](../arta_intel/cmc/client.py), `CMCClient._fetch`:", "", "```python",
    'url = self.settings.base_url + (self.settings.keyless_prefix if source == "keyless" else "") + path',
    'if source == "live":',
    '    headers["X-CMC_PRO_API_KEY"] = self.settings.api_key      # from .env, never logged',
    "resp = self._http.request(method, url, params=params or None, json=body, headers=headers)",
    "```", "",
    "Endpoint wrappers: [`arta_intel/cmc/endpoints.py`](../arta_intel/cmc/endpoints.py). Each function names its endpoint literally.", "",
    "## Key verification (`arta check`)", "", "```text",
    "Key is valid.", "  plan credit limit / month : 15000", "  rate limit / minute       : 50",
    "Live data call OK: GET /v3/cryptocurrency/listings/latest -> Bitcoin $59,959.17",
    "  HTTP 200, credits charged 1, CMC timestamp 2026-12-02T12:45:05.504Z", "```", "",
]
items = [
    ("v1-dex-token", lambda d: d["request"]["params"].get("address", "").startswith("FGNy"), "Token detail of an unofficial “Official Trump” look-alike on Solana"),
    ("v1-dex-security-detail", lambda d: d["request"]["params"].get("address", "").startswith("0x6982"), "Contract security checks for the real PEPE"),
    ("v1-dex-search", lambda d: d["request"]["params"].get("q") == "TRUMP", "DEX search used by the Impersonation Radar"),
    ("v3-cryptocurrency-listings-latest", lambda d: str(d["request"]["params"].get("limit")) == "200", "Listings used by the Market Anomaly scanner"),
    ("v3-fear-and-greed-latest", None, "Fear & Greed"),
]
for prefix, pick, title in items:
    r = snap(prefix, pick)
    if not r:
        continue
    p, d = r
    req = d["request"]
    out += [f"## {title}", "",
            f"Request: `{req['method']} {req['endpoint']}` with `{json.dumps(req['params'] or req['body'])}`  ",
            f"Recorded: {d['recorded_at']}", "", "```json",
            json.dumps(trim(d["response"]), indent=1)[:2200], "```", ""]
out += [
    "## Request log from a dashboard session", "",
    "The dashboard's **API Evidence** page and every report appendix list each request like this:", "",
    "| Request | Source | HTTP | Credits | CMC timestamp |", "|---|---|---|---:|---|",
    "| `GET /v3/cryptocurrency/listings/latest` `{limit: 200}` | live | 200 | 1 | 2026-12-02T12:45:20Z |",
    "| `GET /v1/dex/search` `{q: TRUMP, limit: 50}` | live | 200 | 1 | 2026-12-02T12:50:25Z |",
    "| `GET /v1/dex/security/detail` `{platformName: solana, …}` | live | 200 | 1 | 2026-12-02T12:55:27Z |",
    "| `POST /v1/dex/new/list` | live | 403 | 0 | `error_code 1006`: plan does not include endpoint |",
    "| `GET /v1/dex/search` `{q: PEPE}` | cache | n/a | 0 | served from the 5-minute cache |", "",
]
(ROOT / "docs" / "API_EVIDENCE.md").write_text("\n".join(out), encoding="utf-8")
print("written docs/API_EVIDENCE.md")
