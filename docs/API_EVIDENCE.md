# Evidence of real CoinMarketCap API calls

Every response below was captured from `pro-api.coinmarketcap.com` with our own key on **2 Dec 2026** (`ARTA_RECORD=1`).
Only short excerpts are shown: the CMC `status` block plus a few fields. Full responses stay on the recording machine
and are not republished, in line with the CoinMarketCap API Terms of Use. Data provided by CoinMarketCap.com.
Regenerate locally with `python scripts/build_evidence.py`.

## The code that makes the call

[`arta_intel/cmc/client.py`](../arta_intel/cmc/client.py), `CMCClient._fetch`:

```python
url = self.settings.base_url + (self.settings.keyless_prefix if source == "keyless" else "") + path
if source == "live":
    headers["X-CMC_PRO_API_KEY"] = self.settings.api_key      # from .env, never logged
resp = self._http.request(method, url, params=params or None, json=body, headers=headers)
```

Endpoint wrappers: [`arta_intel/cmc/endpoints.py`](../arta_intel/cmc/endpoints.py). Each function names its endpoint literally.

## Key verification (`arta check`)

```text
Key is valid.
  plan credit limit / month : 15000
  rate limit / minute       : 50
Live data call OK: GET /v3/cryptocurrency/listings/latest -> Bitcoin $59,959.17
  HTTP 200, credits charged 1, CMC timestamp 2026-12-02T12:45:05.504Z
```

## Token detail of an unofficial “Official Trump” look-alike on Solana

Request: `GET /v1/dex/token` with `{"platform": "solana", "address": "FGNyEcb4HDr4f2xwy8LGauyJacYSddzAZ8SMfm5Zpump"}`  
Recorded: 2026-12-02T12:55:23+00:00

```json
{
 "data (excerpt)": {
  "n": "Official Trump",
  "sym": "TRUMP",
  "addr": "FGNyEcb4HDr4f2xwy8LGauyJacYSddzAZ8SMfm5Zpump",
  "plt": "Solana",
  "pdex": "Solana",
  "pcid": 5426,
  "pid": 16,
  "dec": 6
 },
 "status": {
  "timestamp": "2026-12-02T12:55:25.576Z",
  "error_code": "0",
  "error_message": "",
  "elapsed": 190,
  "credit_count": 1
 }
}
```

## Contract security checks for the real PEPE

Request: `GET /v1/dex/security/detail` with `{"platformName": "ethereum", "address": "0x6982508145454ce325ddbe47a25d4ec3d2311933"}`  
Recorded: 2026-12-02T12:53:21+00:00

```json
{
 "data (excerpt)": {
  "platformName": "Ethereum",
  "platformId": 1,
  "tokenContractAddress": "0x6982508145454ce325ddbe47a25d4ec3d2311933",
  "securityLevel": "safe",
  "categoryLevel": "safe"
 },
 "status": {
  "timestamp": "2026-12-02T12:53:23.507Z",
  "error_code": "0",
  "error_message": "",
  "elapsed": 175,
  "credit_count": 1
 }
}
```

## DEX search used by the Impersonation Radar

Request: `GET /v1/dex/search` with `{"q": "TRUMP", "limit": 50}`  
Recorded: 2026-12-02T12:54:09+00:00

```json
{
 "data (excerpt)": {
  "pltId": 16,
  "plt": "Solana",
  "plti": 5426,
  "n": "OFFICIAL TRUMP",
  "s": "TRUMP",
  "addr": "6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN",
  "pt": "1737122459000",
  "lt": "1795896228000"
 },
 "status": {
  "timestamp": "2026-12-02T12:54:11.514Z",
  "error_code": "0",
  "error_message": "",
  "elapsed": 177,
  "credit_count": 1
 }
}
```

## Listings used by the Market Anomaly scanner

Request: `GET /v3/cryptocurrency/listings/latest` with `{"start": 1, "limit": 200, "convert": "USD", "sort": "market_cap"}`  
Recorded: 2026-12-02T12:53:07+00:00

```json
{
 "data (excerpt)": {
  "id": 1,
  "name": "Bitcoin",
  "symbol": "BTC",
  "slug": "bitcoin",
  "infinite_supply": false,
  "circulating_supply": 20119925,
  "total_supply": 20119925,
  "max_supply": 21000000
 },
 "status": {
  "timestamp": "2026-12-02T12:53:08.969Z",
  "error_code": "0",
  "error_message": "",
  "elapsed": 39,
  "credit_count": 1
 }
}
```

## Fear & Greed

Request: `GET /v3/fear-and-greed/latest` with `null`  
Recorded: 2026-12-02T12:52:57+00:00

```json
{
 "data (excerpt)": {
  "value": 11,
  "update_time": "2026-12-02T12:38:10.019Z",
  "value_classification": "Extreme fear"
 },
 "status": {
  "timestamp": "2026-12-02T12:52:59.316Z",
  "error_code": "0",
  "error_message": "",
  "elapsed": 3,
  "credit_count": 1
 }
}
```

## Request log from a dashboard session

The dashboard's **API Evidence** page and every report appendix list each request like this:

| Request | Source | HTTP | Credits | CMC timestamp |
|---|---|---|---:|---|
| `GET /v3/cryptocurrency/listings/latest` `{limit: 200}` | live | 200 | 1 | 2026-12-02T12:45:20Z |
| `GET /v1/dex/search` `{q: TRUMP, limit: 50}` | live | 200 | 1 | 2026-12-02T12:50:25Z |
| `GET /v1/dex/security/detail` `{platformName: solana, …}` | live | 200 | 1 | 2026-12-02T12:55:27Z |
| `POST /v1/dex/new/list` | live | 403 | 0 | `error_code 1006`: plan does not include endpoint |
| `GET /v1/dex/search` `{q: PEPE}` | cache | n/a | 0 | served from the 5-minute cache |
