"""Builds the self-contained dashboard."""
from __future__ import annotations

import json
from pathlib import Path

from .engine import Result
from .metrics import performance


def build_payload(res: Result, stats: dict, report: dict, baseline: dict) -> dict:
    world = res.world
    clients = []
    for cid, acct in res.accounts.items():
        m, nav = world.mandates[cid], acct.nav(world.prices)
        clients.append({
            "id": cid, "profile": m.profile, "nav": res.nav[cid], "capital": m.capital,
            "max_risk": m.max_risk, "excluded": list(m.excluded_sectors),
            "perf": performance(res.nav[cid], m.capital),
            "holdings": sorted(([i, q, q * world.prices[i] / nav] for i, q in
                                acct.holdings.items()), key=lambda h: -h[2]),
            "cash": acct.cash / nav})
    return {"stats": stats, "audit": report, "baseline": baseline, "clients": clients,
            "samples": res.samples, "stressed": res.stressed_days, "head": res.ledger.head,
            "instruments": list(world.instruments)}


def render(payload: dict) -> str:
    template = (Path(__file__).parent / "dashboard.html").read_text(encoding="utf-8")
    data = json.dumps(payload, default=str).replace("<", "\\u003c")
    return template.replace("/*DATA*/null", data)


def write_report(payload: dict, path: Path) -> None:
    path.write_text(render(payload), encoding="utf-8")
