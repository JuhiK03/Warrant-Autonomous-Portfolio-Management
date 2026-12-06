"""Performance and latency statistics."""
from __future__ import annotations

import math
import statistics

from .engine import Result


CASH_RATE = 0.055  # annual drift of the synthetic liquid fund, used as the risk-free rate


def percentile(xs: list[int], q: float) -> int:
    s = sorted(xs)
    return s[min(len(s) - 1, int(q * len(s)))] if s else 0


def performance(series: list[int], start: int) -> dict:
    path = [start, *series]
    r = [b / a - 1 for a, b in zip(path, path[1:])]
    sd = statistics.pstdev(r)
    peak, mdd = start, 0.0
    for v in path:
        peak = max(peak, v)
        mdd = max(mdd, 1 - v / peak)
    return {"return": series[-1] / start - 1,
            "vol": sd * math.sqrt(252),
            "sharpe": (statistics.fmean(r) - CASH_RATE / 252) / sd * math.sqrt(252) if sd else 0.0,
            "max_drawdown": mdd}


def by_profile(res: Result) -> dict:
    groups: dict[str, list[dict]] = {}
    for cid, m in res.world.ds.mandates.items():
        groups.setdefault(m.profile, []).append(performance(res.nav[cid], m.capital))
    return {p: {"clients": len(v), **{k: statistics.fmean(x[k] for x in v) for k in v[0]}}
            for p, v in groups.items()}


def summary(res: Result) -> dict:
    lat = res.latencies_ns
    return {
        "clients": len(res.accounts), "days": len(res.world.ds.prices),
        "approved": res.approved, "resized": res.resized, "refused": res.refused,
        "refusals_by_rule": dict(res.refusals.most_common()),
        "attacks": res.attacks, "attacks_approved": res.attacks_approved,
        "decision_us_p50": percentile(lat, .50) / 1000,
        "decision_us_p99": percentile(lat, .99) / 1000,
        "run_seconds": round(res.seconds, 2),
        "profiles": by_profile(res)}
