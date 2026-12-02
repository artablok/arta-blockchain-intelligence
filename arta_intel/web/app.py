"""FastAPI application: JSON API + the analytics dashboard (static, no build step)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import __version__, reports
from ..cmc.client import CMCError, PlanRequired
from ..service import Intel

STATIC = Path(__file__).parent / "static"


def create_app(intel: Intel | None = None) -> FastAPI:
    intel = intel or Intel()
    app = FastAPI(title="Arta Blockchain Intelligence", version=__version__,
                  description="Market-integrity and token-risk analytics on the CoinMarketCap API.")
    app.state.intel = intel
    last: dict[str, dict] = {}

    def run(kind: str, fn):
        try:
            res = fn()
        except PlanRequired as exc:
            raise HTTPException(402, {"code": exc.code, "message": str(exc)})
        except CMCError as exc:
            status = 404 if exc.code in ("NOT_FOUND", "NO_SNAPSHOT") else 429 if exc.code in ("1008", "1022") else 502
            raise HTTPException(status, {"code": exc.code, "message": str(exc)})
        last[kind] = res
        return res

    @app.get("/api/status")
    def status():
        return {"version": __version__, **intel.status()}

    @app.get("/api/overview")
    def overview():
        return run("overview", intel.overview)

    @app.get("/api/market/scan")
    def market_scan(limit: int = Query(200, ge=10, le=5000)):
        return run("market_scan", lambda: intel.market_scan(limit))

    @app.get("/api/token/scan")
    def token_scan(platform: str, address: str, deep: bool = True):
        return run("token_scan", lambda: intel.token_scan(platform, address, deep))

    @app.get("/api/search")
    def search(q: str = Query(..., min_length=1, max_length=64)):
        return run("search", lambda: intel.search(q))

    @app.get("/api/impersonation")
    def impersonation(symbol: str = Query(..., min_length=1, max_length=20)):
        return run("impersonation", lambda: intel.impersonation(symbol))

    @app.get("/api/brand-protection")
    def brand(symbols: str = ""):
        syms = [s for s in symbols.split(",") if s.strip()] or None
        return run("brand_protection", lambda: intel.brand_protection(syms))

    @app.get("/api/new-launches")
    def new_launches(platform_ids: str = Query("1,14,16,199", pattern=r"^\d+(,\d+)*$"), limit: int = Query(50, ge=5, le=100)):
        return run("new_launches", lambda: intel.new_launches(platform_ids, limit))

    @app.get("/api/calls")
    def calls():
        return {"usage": intel.client.usage_summary(), "calls": intel.client.call_log()}

    @app.get("/api/report/{kind}")
    def report(kind: str, fmt: str = Query("html", pattern="^(html|md|json)$")):
        res = last.get(kind)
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
