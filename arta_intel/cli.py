"""Command-line interface.

    arta serve [--port 8000]
    arta overview
    arta market [--limit 200]
    arta token <platform> <address>
    arta search <query>
    arta impersonation <SYMBOL>
    arta brand [SYMBOL ...]
    arta new
    arta status

Add ``--report out.html|out.md|out.json`` to any analysis command to write a report.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import reports
from .cmc.client import CMCError, PlanRequired
from .service import Intel


def _write_report(result: dict, path: str) -> None:
    p = Path(path)
    fmt = p.suffix.lower()
    text = reports.to_html(result) if fmt == ".html" else reports.to_markdown(result) if fmt == ".md" else reports.to_json(result)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    print(f"report written: {p}", file=sys.stderr)


def _print_summary(result: dict) -> None:
    print(reports.title_for(result))
    for line in reports.executive_summary(result):
        print(" -", line.replace("**", ""))
    calls = result.get("api_calls", [])
    print(f" - {len(calls)} CMC API call(s): " + ", ".join(sorted({c['endpoint'] for c in calls})))
    for e in result.get("errors", []):
        print(f" ! {e['section']}: {e['message']}")


def check_key() -> int:
    """Verify the API key from .env without ever printing it."""
    from .cmc import endpoints as ep
    from .cmc.client import CMCClient
    from .config import Settings

    s = Settings()
    if not s.api_key:
        print("CMC_API_KEY is empty. Open .env in the project folder and paste your key after 'CMC_API_KEY='.")
        return 1
    k = s.api_key.strip()
    if k != s.api_key or " " in k or k.startswith(("'", '"')):
        print("The key in .env contains spaces or quotes — paste it without them.")
        return 1
    print(f"Key found in .env ({len(k)} characters, ends with …{k[-4:]}).")
    s.mode = "live"
    c = CMCClient(s)
    try:
        info = ep.key_info(c)
        plan, usage = info.get("plan") or {}, info.get("usage") or {}
        month = usage.get("current_month") or {}
        print("Key is valid.")
        print(f"  plan credit limit / month : {plan.get('credit_limit_monthly')}")
        print(f"  rate limit / minute       : {plan.get('rate_limit_minute')}")
        print(f"  credits used this month   : {month.get('credits_used')}  (left: {month.get('credits_left')})")
        print(f"  monthly reset             : {plan.get('credit_limit_monthly_reset')}")
        rows = c.get("/v3/cryptocurrency/listings/latest", {"start": 1, "limit": 1, "convert": "USD"}, ttl=0).get("data") or []
        btc = rows[0] if rows else {}
        q = btc.get("quote") or []
        q = q[0] if isinstance(q, list) and q else (q.get("USD") if isinstance(q, dict) else {})
        print(f"Live data call OK: GET /v3/cryptocurrency/listings/latest -> {btc.get('name')} ${q.get('price', 0):,.2f}")
        last = c.calls[-1]
        print(f"  HTTP {last.http_status}, credits charged {last.credit_count}, CMC timestamp {last.cmc_timestamp}")
        try:
            rows = ep.dex_new_tokens(c, "1,14,16,199", 5)
            print(f"Startup tier: ACTIVE — POST /v1/dex/new/list returned {len(rows)} new tokens. 'New Launches' is enabled.")
        except PlanRequired:
            print("Startup tier: not active yet (POST /v1/dex/new/list -> error 1006). All other features work on Basic.")
            print("  Upgrade comes from the hackathon registration: the DoraHacks form email must equal the CMC account email.")
        except CMCError as exc:
            print(f"Startup probe inconclusive [{exc.code}]: {exc}")
        return 0
    except CMCError as exc:
        print(f"API check failed [{exc.code}] (HTTP {exc.http_status}): {exc}")
        if exc.http_status == 401 or exc.code in ("1001", "1002"):
            print("The key was rejected: re-copy it from pro.coinmarketcap.com -> Overview -> API Key.")
        return 2


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print full JSON result")
    common.add_argument("--report", help="write a report (.html, .md or .json)")
    ap = argparse.ArgumentParser(prog="arta", description="Arta Blockchain Intelligence — CoinMarketCap analytics")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve"); s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=8000)
    sub.add_parser("overview", parents=[common])
    s = sub.add_parser("market", parents=[common]); s.add_argument("--limit", type=int, default=200)
    s = sub.add_parser("token", parents=[common]); s.add_argument("platform"); s.add_argument("address"); s.add_argument("--quick", action="store_true")
    s = sub.add_parser("search", parents=[common]); s.add_argument("query")
    s = sub.add_parser("impersonation", parents=[common]); s.add_argument("symbol")
    s = sub.add_parser("brand", parents=[common]); s.add_argument("symbols", nargs="*")
    sub.add_parser("new", parents=[common])
    sub.add_parser("status")
    sub.add_parser("check", help="verify the CMC API key in .env")
    args = ap.parse_args(argv)

    if args.cmd == "check":
        return check_key()

    if args.cmd == "serve":
        import uvicorn

        from .web.app import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port)
        return 0

    intel = Intel()
    try:
        if args.cmd == "overview":
            res = intel.overview()
        elif args.cmd == "market":
            res = intel.market_scan(args.limit)
        elif args.cmd == "token":
            res = intel.token_scan(args.platform, args.address, deep=not args.quick)
        elif args.cmd == "search":
            res = intel.search(args.query)
        elif args.cmd == "impersonation":
            res = intel.impersonation(args.symbol)
        elif args.cmd == "brand":
            res = intel.brand_protection(args.symbols or None)
        elif args.cmd == "new":
            res = intel.new_launches()
        else:
            print(json.dumps(intel.status(), indent=2))
            return 0
    except CMCError as exc:
        print(f"error [{exc.code}]: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(reports.to_json(res))
    elif res["kind"] == "search":
        for r in res["results"]:
            print(f"{r['platform']:<12} {r['symbol']:<10} {r['name'][:28]:<28} {r['address']}  liq={reports._usd(r['liquidity_usd'])} cmc_id={r['cmc_id']}")
    elif res["kind"] == "overview":
        print(json.dumps({k: res[k] for k in ("global", "fear_greed", "altcoin_season")}, indent=2, default=str))
    else:
        _print_summary(res)
    if args.report:
        _write_report(res, args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
