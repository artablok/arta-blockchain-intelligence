"""Low-level CoinMarketCap API client.

Features
--------
* Three data sources behind one interface:
  - **live**    — ``https://pro-api.coinmarketcap.com`` with ``X-CMC_PRO_API_KEY``
  - **keyless** — ``https://pro-api.coinmarketcap.com/public-api`` (no key, IP rate pool)
  - **replay**  — recorded real responses from ``demo/snapshots`` (offline demo, tests, CI)
* Disk cache with TTL, so dashboards don't burn credits on refresh.
* Client-side rate limiter + exponential backoff on HTTP 429 / error 1008 / 1022.
* Optional snapshot recording (``ARTA_RECORD=1``) of real responses.
* An in-memory **call log** — every request with endpoint, source, HTTP status,
  CMC ``error_code``, ``credit_count`` and latency. This is surfaced in the UI and
  in reports as evidence of real API usage. The API key is never logged.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from ..config import Settings

# Endpoints that require a paid tier (Startup or above). Keyless/Basic cannot call them.
STARTUP_ONLY = {
    "/v1/cryptocurrency/listings/new",
    "/v1/cryptocurrency/trending/latest",
    "/v1/cryptocurrency/trending/gainers-losers",
    "/v1/cryptocurrency/trending/most-visited",
    "/v1/dex/new/list",
    "/v1/dex/meme/list",
    "/v1/dex/tokens/trending/list",
    "/v1/dex/gainer-loser/list",
    "/v1/dex/holders/trend/list",
    "/v1/dex/holders/tag_count",
}

# Endpoints available on the keyless public root (from openapi-keyless.json, x-keyless: true).
KEYLESS = {
    "/v1/cryptocurrency/map", "/v3/cryptocurrency/listings/latest", "/v3/cryptocurrency/quotes/latest",
    "/v2/cryptocurrency/info", "/v2/simple/price", "/v1/cryptocurrency/categories", "/v1/cryptocurrency/category",
    "/v1/exchange/map", "/v2/tools/price-conversion", "/v3/fear-and-greed/historical", "/v3/fear-and-greed/latest",
    "/v1/global-metrics/quotes/latest", "/v3/index/cmc100-historical", "/v3/index/cmc100-latest",
    "/v3/index/cmc20-historical", "/v3/index/cmc20-latest", "/v4/dex/spot-pairs/latest", "/v4/dex/pairs/quotes/latest",
    "/v1/k-line/points", "/v1/k-line/candles", "/v1/dex/token", "/v1/dex/token/price", "/v1/dex/token/pools",
    "/v1/dex/token-liquidity/query", "/v1/dex/tokens/transactions", "/v1/dex/security/detail", "/v1/dex/search",
    "/v1/dex/platform/list", "/v1/dex/platform/detail", "/v1/dex/liquidity-change/list", "/v1/dex/holders/list",
    "/v1/dex/holders/detail", "/v1/dex/holders/count", "/v1/altcoin-season-index/latest",
    "/v1/altcoin-season-index/historical",
}

RATE_LIMIT_CODES = {"1008", "1009", "1010", "1011", "1022"}


class CMCError(Exception):
    """API returned an error or no source could answer the request."""

    def __init__(self, message: str, *, code: str | None = None, http_status: int | None = None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


class PlanRequired(CMCError):
    """Endpoint requires a CMC API key on Startup tier or higher."""


@dataclass
class CallRecord:
    ts: str
    method: str
    endpoint: str
    params: dict
    source: str  # live | keyless | cache | replay
    http_status: int | None
    error_code: str | None
    credit_count: int | None
    elapsed_ms: int
    cmc_timestamp: str | None
    note: str = ""


class _RateLimiter:
    """Sliding 60-second window: bursts go out immediately, but never more than ``per_min`` calls per minute."""

    def __init__(self, per_min: int):
        self.per_min = max(per_min, 1)
        self._sent: deque[float] = deque()
        self._lock = threading.Lock()

    def wait(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                while self._sent and now - self._sent[0] >= 60.0:
                    self._sent.popleft()
                if len(self._sent) < self.per_min:
                    self._sent.append(now)
                    return
                delay = 60.0 - (now - self._sent[0]) + 0.01
            time.sleep(delay)


def request_key(method: str, path: str, params: dict | None, body: dict | None) -> str:
    canon = json.dumps(
        {"m": method.upper(), "p": path, "q": {k: str(v) for k, v in sorted((params or {}).items())}, "b": body or {}},
        sort_keys=True,
    )
    return hashlib.sha1(canon.encode()).hexdigest()


def snapshot_name(method: str, path: str, params: dict | None, body: dict | None) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")
    return f"{slug}__{request_key(method, path, params, body)[:12]}.json"


class CMCClient:
    def __init__(self, settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.settings = settings or Settings()
        self._http = httpx.Client(
            timeout=self.settings.timeout,
            transport=transport,
            headers={"Accept": "application/json", "User-Agent": "arta-blockchain-intelligence/1.0"},
        )
        self._limiter = _RateLimiter(self.settings.rate_per_min)
        self._mem: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()
        self.calls: deque[CallRecord] = deque(maxlen=500)
        self._tls = threading.local()
        self.settings.cache_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ public
    def get(self, path: str, params: dict | None = None, *, ttl: int | None = None) -> dict:
        return self.request("GET", path, params=params, ttl=ttl)

    def post(self, path: str, body: dict | None = None, *, ttl: int | None = None) -> dict:
        return self.request("POST", path, body=body, ttl=ttl)

    def request(
        self, method: str, path: str, *, params: dict | None = None, body: dict | None = None, ttl: int | None = None
    ) -> dict:
        params = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
        ttl = self.settings.cache_ttl if ttl is None else ttl
        key = request_key(method, path, params, body)
        source = self.settings.effective_source()

        cached = self._cache_get(key, ttl)
        if cached is not None:
            self._log(method, path, params, "cache", cached, None, 0)
            return cached

        if source == "replay":
            snap = self._snapshot_get(method, path, params, body)
            if snap is None:
                self._log(method, path, params, "replay", None, None, 0, note="no snapshot")
                raise CMCError(f"No recorded snapshot for {method} {path} {params or body or ''}", code="NO_SNAPSHOT")
            self._log(method, path, params, "replay", snap, 200, 0)
            return snap

        if path in STARTUP_ONLY and source != "live":
            self._log(method, path, params, source, None, None, 0, note="requires API key (Startup tier)")
            snap = self._snapshot_get(method, path, params, body)
            if snap is not None:
                self._log(method, path, params, "replay", snap, 200, 0, note="fallback")
                return snap
            raise PlanRequired(
                f"{path} requires a CoinMarketCap API key on the Startup tier (free for hackathon participants).",
                code="PLAN_REQUIRED",
            )
        if source == "keyless" and path not in KEYLESS:
            raise PlanRequired(f"{path} is not available on the keyless public API; set CMC_API_KEY.", code="KEY_REQUIRED")

        try:
            data = self._fetch(method, path, params, body, source)
        except CMCError as exc:
            # Graceful degradation: stale cache, then recorded snapshot.
            if self.settings.mode == "auto":
                stale = self._cache_get(key, None)
                if stale is not None:
                    self._log(method, path, params, "cache", stale, None, 0, note=f"stale fallback ({exc.code})")
                    return stale
                snap = self._snapshot_get(method, path, params, body)
                if snap is not None:
                    self._log(method, path, params, "replay", snap, None, 0, note=f"snapshot fallback ({exc.code})")
                    return snap
            raise

        self._cache_put(key, data)
        if self.settings.record_snapshots:
            self._snapshot_put(method, path, params, body, data)
        return data

    @contextmanager
    def collect(self):
        """Collect the CallRecords made by the current thread (used to attach API evidence to results)."""
        bucket: list[CallRecord] = []
        stack = getattr(self._tls, "stack", None)
        if stack is None:
            stack = self._tls.stack = []
        stack.append(bucket)
        try:
            yield bucket
        finally:
            # remove by identity: nested buckets may compare equal by value
            for i in range(len(stack) - 1, -1, -1):
                if stack[i] is bucket:
                    del stack[i]
                    break

    def call_log(self) -> list[dict]:
        return [asdict(c) for c in reversed(self.calls)]

    def usage_summary(self) -> dict:
        calls = list(self.calls)
        by_source: dict[str, int] = {}
        endpoints: dict[str, int] = {}
        credits = 0
        for c in calls:
            by_source[c.source] = by_source.get(c.source, 0) + 1
            endpoints[c.endpoint] = endpoints.get(c.endpoint, 0) + 1
            if c.source in ("live", "keyless") and c.credit_count:
                credits += c.credit_count
        return {"total_calls": len(calls), "by_source": by_source, "endpoints": endpoints, "credits_used": credits}

    # ---------------------------------------------------------------- internals
    def _fetch(self, method: str, path: str, params: dict, body: dict | None, source: str) -> dict:
        url = self.settings.base_url + (self.settings.keyless_prefix if source == "keyless" else "") + path
        headers = {}
        if source == "live":
            if not self.settings.api_key:
                raise CMCError("ARTA_MODE=live but CMC_API_KEY is not set", code="NO_KEY")
            headers["X-CMC_PRO_API_KEY"] = self.settings.api_key

        last_exc: CMCError | None = None
        for attempt in range(3):
            self._limiter.wait()
            t0 = time.perf_counter()
            try:
                resp = self._http.request(method, url, params=params or None, json=body, headers=headers)
            except httpx.HTTPError as exc:
                elapsed = int((time.perf_counter() - t0) * 1000)
                self._log(method, path, params, source, None, None, elapsed, note=f"network error: {type(exc).__name__}")
                last_exc = CMCError(f"Network error calling {path}: {exc}", code="NETWORK")
                time.sleep(0.5 * (2**attempt))
                continue
            elapsed = int((time.perf_counter() - t0) * 1000)
            try:
                data = resp.json()
            except ValueError:
                data = {"status": {"error_code": str(resp.status_code), "error_message": resp.text[:200]}}
            status = data.get("status") or {}
            code = str(status.get("error_code", "0") or "0")
            self._log(method, path, params, source, data, resp.status_code, elapsed)

            if resp.status_code == 429 or code in RATE_LIMIT_CODES:
                last_exc = CMCError(status.get("error_message") or "Rate limited", code=code, http_status=resp.status_code)
                if code == "1022":  # anonymous quota exhausted - retrying now won't help
                    break
                time.sleep(1.0 * (2**attempt))
                continue
            if code == "1006" or resp.status_code == 403:  # plan does not include this endpoint
                raise PlanRequired(
                    f"{path} is not included in your CoinMarketCap plan (Startup tier or higher required).",
                    code="PLAN_REQUIRED", http_status=resp.status_code,
                )
            if resp.status_code >= 400 or code not in ("0", ""):
                raise CMCError(
                    status.get("error_message") or f"HTTP {resp.status_code}", code=code, http_status=resp.status_code
                )
            return data
        assert last_exc is not None
        raise last_exc

    def _log(self, method, path, params, source, data, http_status, elapsed, note: str = "") -> None:
        status = (data or {}).get("status") or {}
        reused = source in ("cache", "replay")  # served locally: no credits, no network latency
        rec = CallRecord(
                ts=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                method=method,
                endpoint=path,
                params=dict(params or {}),
                source=source,
                http_status=http_status,
                error_code=str(status.get("error_code")) if status.get("error_code") is not None else None,
                credit_count=0 if reused else status.get("credit_count"),
                elapsed_ms=elapsed if reused else (elapsed or int(status.get("elapsed") or 0)),
                cmc_timestamp=status.get("timestamp"),
                note=note,
            )
        self.calls.append(rec)
        for bucket in getattr(self._tls, "stack", None) or []:
            bucket.append(rec)

    # cache -------------------------------------------------------------------
    def _cache_path(self, key: str) -> Path:
        return self.settings.cache_dir / f"{key}.json"

    def _cache_get(self, key: str, ttl: int | None) -> dict | None:
        now = time.time()
        with self._lock:
            hit = self._mem.get(key)
        if hit and (ttl is None or now - hit[0] <= ttl):
            return hit[1]
        p = self._cache_path(key)
        if p.exists():
            try:
                stored = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            if ttl is None or now - stored["t"] <= ttl:
                with self._lock:
                    self._mem[key] = (stored["t"], stored["d"])
                return stored["d"]
        return None

    def _cache_put(self, key: str, data: dict) -> None:
        t = time.time()
        with self._lock:
            self._mem[key] = (t, data)
        try:
            self._cache_path(key).write_text(json.dumps({"t": t, "d": data}), encoding="utf-8")
        except OSError:
            pass

    # snapshots ---------------------------------------------------------------
    def _snapshot_get(self, method, path, params, body) -> dict | None:
        p = self.settings.snapshot_dir / snapshot_name(method, path, params, body)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))["response"]
        except (OSError, ValueError, KeyError):
            return None

    def _snapshot_put(self, method, path, params, body, data) -> None:
        self.settings.snapshot_dir.mkdir(parents=True, exist_ok=True)
        p = self.settings.snapshot_dir / snapshot_name(method, path, params, body)
        doc = {
            "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "request": {"method": method, "endpoint": path, "params": params, "body": body},
            "response": data,
        }
        p.write_text(json.dumps(doc, indent=1), encoding="utf-8")
