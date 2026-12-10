"""FastAPI application: JSON API + the analytics dashboard (static, no build step)."""

from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import __version__, reports
from ..cmc.client import CMCError, PlanRequired
from ..config import Settings
from ..service import Intel

STATIC = Path(__file__).parent / "static"
SESSION_COOKIE = "arta_intel_session"
SESSION_TTL_SECONDS = 30 * 60


class ApiBudget:
    """Process-local sliding-window request and work-unit budgets.

    Multi-worker/public deployments must put a shared limiter (e.g. Redis or
    an API gateway) in front of this app; this limiter is a defence-in-depth
    guard, not a distributed quota service.
    """

    def __init__(self, client_requests: int, client_units: int, global_units: int):
        self.client_requests = max(1, client_requests)
        self.client_units = max(1, client_units)
        self.global_units = max(1, global_units)
        self._clients: dict[str, deque[tuple[float, int]]] = defaultdict(deque)
        self._global: deque[tuple[float, int]] = deque()
        self._lock = threading.Lock()

    @staticmethod
    def _trim(queue: deque, now: float) -> None:
        while queue and now - queue[0][0] >= 60:
            queue.popleft()

    def charge(self, client: str, units: int = 1) -> None:
        now = time.monotonic()
        units = max(1, units)
        with self._lock:
            own = self._clients[client]
            self._trim(own, now)
            self._trim(self._global, now)
            if len(own) >= self.client_requests:
                raise HTTPException(429, {"code": "CLIENT_RATE_LIMIT", "message": "Client request limit reached. Retry after the rate window."})
            if sum(cost for _, cost in own) + units > self.client_units:
                raise HTTPException(429, {"code": "CLIENT_WORK_BUDGET", "message": "Client analysis budget reached. Retry after the rate window."})
            if sum(cost for _, cost in self._global) + units > self.global_units:
                raise HTTPException(503, {"code": "GLOBAL_WORK_BUDGET", "message": "Service analysis budget is temporarily exhausted."})
            own.append((now, units))
            self._global.append((now, units))


def _work_units(path: str, query: dict[str, str]) -> int:
    """Conservative weights for expensive analysis routes."""
    if path == "/api/market/scan":
        try:
            return max(1, min(5, (int(query.get("limit", "200")) + 99) // 100))
        except ValueError:
            return 5
    if path == "/api/token/scan":
        return 5 if query.get("deep", "true").lower() not in ("false", "0") else 3
    if path in ("/api/impersonation", "/api/brand-protection"):
        return 4
    if path == "/api/new-launches":
        return 5
    if path == "/api/overview":
        return 2
    if path == "/api/search":
        return 2
    return 1


def create_app(intel: Intel | None = None) -> FastAPI:
    settings = (intel.settings if intel else None) or Settings()
    intel = intel or Intel(settings=settings)
    app = FastAPI(title="Arta Blockchain Intelligence", version=__version__,
                  description="Market-integrity and token-risk analytics on the CoinMarketCap API.")
    app.state.intel = intel
    app.state.api_budget = ApiBudget(
        settings.api_client_requests_per_min,
        settings.api_client_work_units_per_min,
        settings.api_global_work_units_per_min,
    )
    # Per-session report storage prevents one browser's report being returned to another.
    app.state.last_reports: dict[str, tuple[float, dict[str, dict]]] = {}

    @app.middleware("http")
    async def api_guardrails(request: Request, call_next):
        session = request.cookies.get(SESSION_COOKIE, "")
        if not (32 <= len(session) <= 64 and all(ch.isalnum() or ch in "-_" for ch in session)):
            session = secrets.token_urlsafe(32)
        request.state.session_id = session

        if request.url.path.startswith("/api/") and request.url.path != "/api/status":
            # Use the transport peer address. Do not trust arbitrary X-Forwarded-For headers.
            peer = request.client.host if request.client else "unknown"
            try:
                app.state.api_budget.charge(peer, _work_units(request.url.path, dict(request.query_params)))
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
                response = JSONResponse({"error": detail}, status_code=exc.status_code)
                response.set_cookie(
                    SESSION_COOKIE, session, max_age=SESSION_TTL_SECONDS, httponly=True,
                    secure=request.url.scheme == "https", samesite="lax", path="/",
                )
                return response

        response = await call_next(request)
        response.set_cookie(
            SESSION_COOKIE, session, max_age=SESSION_TTL_SECONDS, httponly=True,
            secure=request.url.scheme == "https", samesite="lax", path="/",
        )
        # Opportunistic expiry of stale session report state.
        now = time.monotonic()
        for key, (seen, _) in list(app.state.last_reports.items()):
            if now - seen > SESSION_TTL_SECONDS:
                app.state.last_reports.pop(key, None)
        return response

    def run(request: Request, kind: str, fn):
        try:
            res = fn()
        except PlanRequired as exc:
            raise HTTPException(402, {"code": exc.code, "message": str(exc)})
        except CMCError as exc:
            status = 404 if exc.code in ("NOT_FOUND", "NO_SNAPSHOT") else 429 if exc.code in ("1008", "1022") else 502
            raise HTTPException(status, {"code": exc.code, "message": str(exc)})
        session = request.state.session_id
        seen, reports_for_session = app.state.last_reports.get(session, (time.monotonic(), {}))
        reports_for_session[kind] = res
        app.state.last_reports[session] = (time.monotonic(), reports_for_session)
        return res

    @app.get("/api/status")
    def status():
        return {"version": __version__, **intel.status()}

    @app.get("/api/overview")
    def overview(request: Request):
        return run(request, "overview", intel.overview)

    @app.get("/api/market/scan")
    def market_scan(request: Request, limit: int = Query(200, ge=10, le=settings.max_market_scan_limit)):
        return run(request, "market_scan", lambda: intel.market_scan(limit))

    @app.get("/api/token/scan")
    def token_scan(
        request: Request,
        platform: str = Query(..., min_length=1, max_length=32),
        address: str = Query(..., min_length=1, max_length=128),
        deep: bool = True,
    ):
        return run(request, "token_scan", lambda: intel.token_scan(platform, address, deep))

    @app.get("/api/search")
    def search(request: Request, q: str = Query(..., min_length=1, max_length=64)):
        return run(request, "search", lambda: intel.search(q))

    @app.get("/api/impersonation")
    def impersonation(request: Request, symbol: str = Query(..., min_length=1, max_length=20)):
        return run(request, "impersonation", lambda: intel.impersonation(symbol))

    @app.get("/api/brand-protection")
    def brand(request: Request, symbols: str = Query("", max_length=209)):
        syms = [s.strip().upper() for s in symbols.split(",") if s.strip()]
        if len(syms) > 10 or any(len(s) > 20 for s in syms):
            raise HTTPException(422, {"code": "INVALID_WATCHLIST", "message": "A maximum of 10 symbols (20 characters each) is allowed."})
        return run(request, "brand_protection", lambda: intel.brand_protection(syms or None))

    @app.get("/api/new-launches")
    def new_launches(
        request: Request,
        platform_ids: str = Query("1,14,16,199", pattern=r"^\d+(,\d+){0,3}$", max_length=31),
        limit: int = Query(50, ge=5, le=50),
    ):
        return run(request, "new_launches", lambda: intel.new_launches(platform_ids, limit))

    @app.get("/api/calls")
    def calls(request: Request):
        # Fail closed: the API evidence/call log includes operational usage and query metadata.
        expected = settings.api_admin_key
        supplied = request.headers.get("X-ARTA-ADMIN-KEY", "")
        if not expected or not secrets.compare_digest(supplied, expected):
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Not found."})
        return {"usage": intel.client.usage_summary(), "calls": intel.client.call_log()}

    @app.get("/api/report/{kind}")
    def report(request: Request, kind: str, fmt: str = Query("html", pattern="^(html|md|json)$")):
        session = request.state.session_id
        state = app.state.last_reports.get(session)
        res = state[1].get(kind) if state else None
        if not res:
            raise HTTPException(404, {"code": "NO_RESULT", "message": f"Run a {kind} analysis first."})
        name = f"arta-{kind}-{res['generated_at'][:19].replace(':', '')}"
        if fmt == "md":
            return PlainTextResponse(reports.to_markdown(res), headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
        if fmt == "json":
            return Response(reports.to_json(res), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
        return HTMLResponse(reports.to_html(res))

    @app.exception_handler(HTTPException)
    async def http_exc(_, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        return JSONResponse({"error": detail}, status_code=exc.status_code)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    return app
