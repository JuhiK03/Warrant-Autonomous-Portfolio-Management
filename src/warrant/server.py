"""Small stdlib HTTP server: the dashboard plus a live pre-trade gate API."""
from __future__ import annotations

import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import signal
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .auditor import audit
from .domain import Order
from .engine import run
from .market import Dataset
from .metrics import summary
from .report import build_payload, render

MAX_BODY = 4096


def check(res, body: dict) -> dict:
    """Dry run of one order against an account's closing state. Never mutates anything."""
    account, qty = body.get("account"), body.get("qty")
    if account not in res.accounts:
        raise ValueError("unknown account")
    if type(qty) is not int or abs(qty) > 10**12:
        raise ValueError("qty must be a whole number")
    order = Order(account, str(body.get("instrument")), str(body.get("side")), qty, "human", "check")
    d = res.kernel.authorize(res.accounts[account], order)
    return {"verdict": "REFUSED" if not d.approved else
                       "RESIZED" if d.warrant.order.qty < qty else "WARRANTED",
            "allowed_qty": d.warrant.order.qty if d.approved else 0,
            "violations": [asdict(v) for v in d.violations],
            "signature": d.warrant.signature[:16] if d.approved else None}


def _bounded_int(params: dict, name: str, default: int, low: int, high: int) -> int:
    raw = params.get(name, [str(default)])
    try:
        value = int(raw[0])
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


def build_api(res, baseline) -> dict:
    stats = summary(res)
    audit_report = audit(res.ledger.db, res.ledger.head)
    world = res.world
    aums = {cid: acct.nav(world.prices) for cid, acct in res.accounts.items()}
    return {
        "summary": {
            "accounts": len(res.accounts),
            "days": len(world.ds.prices),
            "portfolio_value": sum(aums.values()),
            "cash": sum(acct.cash for acct in res.accounts.values()),
            "executed_trades": res.approved,
            "rejected_orders": res.refused,
            "adversarial_orders": res.attacks,
            "adversarial_approved": res.attacks_approved,
            "compliant": audit_report["intact"]
                         and not audit_report["active_violations"]
                         and not audit_report["balance_mismatches"],
            "progress": {"completed": len(world.ds.prices), "total": len(world.ds.prices)},
            "status": "complete",
            "run_seconds": stats["run_seconds"],
            "instruments": list(world.instruments),
        },
        "accounts": [
            {
                "id": cid,
                "profile": mandate.profile,
                "nav": aums[cid],
                "cash": acct.cash,
                "holdings": len(acct.holdings),
                "max_risk": mandate.max_risk,
                "excluded_sectors": list(mandate.excluded_sectors),
                "horizon": mandate.horizon,
            }
            for cid, mandate in world.mandates.items()
            for acct in [res.accounts[cid]]
        ],
        "holdings": [
            {
                "account": cid,
                "instrument": iid,
                "quantity": qty,
                "value": qty * world.prices[iid],
            }
            for cid, acct in res.accounts.items()
            for iid, qty in sorted(acct.holdings.items())
        ],
        "rejections": [
            {**item, "account": item.get("account", "")}
            for item in res.samples
        ],
        "rejection_counts": stats["refusals_by_rule"],
        "audit": audit_report,
        "baseline": baseline,
        "metrics": stats,
        "simulation": {
            "status": "complete",
            "day": world.day,
            "total_days": len(world.ds.prices),
            "stress_days": list(res.stressed_days),
            "ledger_head": res.ledger.head,
        },
        "agents": {
            "sentinel": {"stressed_days": len(res.stressed_days)},
            "allocator": {"scheduled_orders": res.approved + res.refused},
            "rebalancer": {"resized_orders": res.resized},
            "guardian": {
                "remediation_examples": sum(
                    1 for sample in res.samples
                    if sample.get("agent") == "guardian")
            },
            "red_team": {
                "hostile_proposals": res.attacks,
                "approved": res.attacks_approved,
            },
        },
    }


def _account_detail(res, cid: str) -> dict:
    if cid not in res.accounts:
        raise KeyError(cid)
    acct = res.accounts[cid]
    mandate = res.world.mandates[cid]
    nav = acct.nav(res.world.prices)
    return {
        "id": cid,
        "profile": mandate.profile,
        "nav": nav,
        "cash": acct.cash,
        "nav_history": res.nav[cid],
        "holdings": [
            {
                "instrument": iid,
                "quantity": qty,
                "price": res.world.prices[iid],
                "value": qty * res.world.prices[iid],
                "weight": (qty * res.world.prices[iid] / nav if nav else 0),
            }
            for iid, qty in sorted(acct.holdings.items())
        ],
        "limits": {
            "max_risk": mandate.max_risk,
            "horizon": mandate.horizon,
            "accredited": mandate.accredited,
            "excluded_sectors": list(mandate.excluded_sectors),
            "worst_rating": mandate.worst_rating,
            "max_issuer_bps": mandate.max_issuer_bps,
            "max_sector_bps": mandate.max_sector_bps,
            "max_equity_bps": mandate.max_equity_bps,
            "min_cash_bps": mandate.min_cash_bps,
            "max_avg_risk_x100": mandate.max_avg_risk_x100,
            "max_turnover_bps": mandate.max_turnover_bps,
        },
    }


def _trades(res, limit: int, account: str | None) -> list[dict]:
    rows = res.ledger.db.execute(
        "SELECT seq, day, payload, hash FROM log "
        "WHERE kind='TRADE' ORDER BY seq DESC").fetchall()
    trades = []
    for seq, day, text, digest in rows:
        payload = json.loads(text)
        if account and payload.get("account") != account:
            continue
        trades.append({
            "sequence": seq,
            "day": day,
            **payload,
            "ledger_hash": digest,
        })
        if len(trades) >= limit:
            break
    return trades


def make_server(ds: Dataset, host: str, port: int, db: str = ":memory:",
                gated_only: bool = True) -> ThreadingHTTPServer:
    res = run(ds, db=db)
    for acct in res.accounts.values():
        acct.traded_today.clear()
    res.kernel.new_day()
    baseline = run(ds, gated=False)
    api_state = build_api(res, audit(baseline.ledger.db, baseline.ledger.head))
    page = render(build_payload(res, summary(res), audit(res.ledger.db, res.ledger.head),
                                audit(baseline.ledger.db, baseline.ledger.head))).encode()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def json(self, code: int, obj: dict) -> None:
            self.reply(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            params = parse_qs(parsed.query)
            if path == "/":
                self.reply(200, page, "text/html; charset=utf-8")
            elif path == "/health":
                self.json(200, {
                    "ok": True,
                    "ledger": "ready" if res.ledger.db else "unavailable",
                    "accounts": len(res.accounts),
                })
            elif path == "/api/summary":
                self.json(200, api_state["summary"])
            elif path == "/api/accounts":
                self.json(200, {"accounts": api_state["accounts"]})
            elif path.startswith("/api/accounts/"):
                cid = path.removeprefix("/api/accounts/")
                try:
                    self.json(200, _account_detail(res, cid))
                except KeyError:
                    self.json(404, {"error": "unknown account"})
            elif path == "/api/holdings":
                account = params.get("account", [None])[0]
                holdings = api_state["holdings"]
                if account:
                    if account not in res.accounts:
                        return self.json(404, {"error": "unknown account"})
                    holdings = [item for item in holdings if item["account"] == account]
                self.json(200, {"holdings": holdings})
            elif path == "/api/trades":
                try:
                    limit = _bounded_int(params, "limit", 100, 1, 1000)
                except ValueError as exc:
                    return self.json(400, {"error": str(exc)})
                account = params.get("account", [None])[0]
                if account and account not in res.accounts:
                    return self.json(404, {"error": "unknown account"})
                self.json(200, {"trades": _trades(res, limit, account)})
            elif path == "/api/rejections":
                try:
                    limit = _bounded_int(params, "limit", 100, 1, 1000)
                except ValueError as exc:
                    return self.json(400, {"error": str(exc)})
                self.json(200, {
                    "rejections": api_state["rejections"][:limit],
                    "counts": api_state["rejection_counts"],
                })
            elif path == "/api/agents":
                self.json(200, api_state["agents"])
            elif path == "/api/metrics":
                self.json(200, api_state["metrics"])
            elif path == "/api/audit":
                self.json(200, {
                    "ledger_head": res.ledger.head,
                    "integrity": api_state["audit"],
                    "baseline": api_state["baseline"],
                })
            elif path == "/api/simulation":
                self.json(200, api_state["simulation"])
            else:
                self.json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/api/check":
                return self.json(404, {"error": "not found"})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= MAX_BODY:
                    raise ValueError("body must be 1..4096 bytes")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("body must be a JSON object")
                self.json(200, check(res, body))
            except (ValueError, TypeError) as exc:
                self.json(400, {"error": str(exc)})

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def serve(ds: Dataset, host: str, port: int) -> None:
    db = os.environ.get("WARRANT_DB", str(Path("out") / "ledger.db"))
    Path(db).parent.mkdir(parents=True, exist_ok=True)
    server = make_server(ds, host, port, db=db)
    print(f"Warrant dashboard on http://{host}:{port}  (Ctrl+C to stop)", flush=True)
    def terminate(_signum, _frame):
        raise KeyboardInterrupt
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, terminate)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
