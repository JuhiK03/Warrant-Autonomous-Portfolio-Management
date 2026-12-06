"""Command line entry point."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import subprocess
import os
from pathlib import Path

from . import market
from .auditor import audit
from .engine import run
from .metrics import by_profile, percentile, summary
from .report import build_payload, write_report


def dataset(args) -> market.Dataset:
    if args.seed is not None:
        return market.generate(args.seed, args.days, args.clients, args.stress)
    return market.load(Path(args.data))


def cmd_run(args) -> int:
    ds = dataset(args)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    res = run(ds, str(out / "ledger.db"))
    report = audit(res.ledger.db, res.ledger.head)
    stats = summary(res)
    ungated = run(ds, gated=False)
    baseline = audit(ungated.ledger.db, ungated.ledger.head)
    payload = build_payload(res, stats, report, baseline)
    write_report(payload, out / "report.html")
    (out / "results.json").write_text(json.dumps(
        {"engine": stats, "audit": report, "ungated_audit": baseline}, indent=2, default=str))
    print(f"""
WARRANT  |  {stats['clients']} accounts x {stats['days']} trading days
  trades executed .............. {stats['approved']}  ({stats['resized']} resized to fit limits)
  orders refused ............... {stats['refused']}
  adversarial orders ........... {stats['attacks']}  approved: {stats['attacks_approved']}
  decision latency ............. p50 {stats['decision_us_p50']:.0f} us, p99 {stats['decision_us_p99']:.0f} us

INDEPENDENT AUDIT (replayed from the ledger)
  hash chain intact ............ {report['intact']}
  trade-caused breaches ........ {report['active_violations']}
  balance mismatches ........... {report['balance_mismatches']}
  market-drift breach episodes . {report['passive_episodes']}  cured: {report['cured']}, open at end: {report['open_at_end']}
  days to cure ................. median {report['cure_days_median']}, p95 {report['cure_days_p95']}, max {report['cure_days_max']}
  SAME AGENTS WITHOUT THE GATE . {baseline['active_violations']} trade-caused breaches

  ledger head  {res.ledger.head}
  dashboard    {out / 'report.html'}
""")
    ok = (report["intact"] and not report["active_violations"]
          and not report["balance_mismatches"] and not stats["attacks_approved"])
    print("RESULT: PASS" if ok else "RESULT: FAIL")
    return 0 if ok else 1


def cmd_stress(args) -> int:
    rows, bad, sharpes, rets, index, lat = [], 0, [], [], [], []
    for seed in range(args.start, args.start + args.runs):
        res = run(market.generate(seed, args.days, args.clients, args.stress), seed=seed)
        a = audit(res.ledger.db, res.ledger.head)
        bad += a["active_violations"] + a["balance_mismatches"] + res.attacks_approved
        rows.append((seed, res.approved, res.refused, res.attacks, a))
        perf = list(by_profile(res).values())
        sharpes.append(statistics.fmean(x["sharpe"] for x in perf))
        rets.append(statistics.fmean(x["return"] for x in perf))
        px = res.world.ds.prices
        if "ETF_INDEX" in px[0]:
            index.append(px[-1]["ETF_INDEX"] / px[0]["ETF_INDEX"] - 1)
        lat.append(percentile(res.latencies_ns, .99) / 1000)
        print(f"seed {seed}: trades {res.approved:6d}  refused {res.refused:5d}  "
              f"breaches {a['active_violations']}  drift {a['passive_episodes']:4d}  "
              f"cure p95 {a['cure_days_p95']}d  open {a['open_at_end']}", flush=True)
    print(f"\n{len(rows)} unseen markets, {sum(r[1] for r in rows)} trades, "
          f"{sum(r[3] for r in rows)} attacks, invariant failures: {bad}")
    ci = lambda x: (f"{statistics.fmean(x):.3f} +/- "
                    f"{1.96 * statistics.stdev(x) / len(x) ** .5 if len(x) > 1 else 0:.3f}")
    print(f"95% CI over markets (normal approx.): Sharpe over cash {ci(sharpes)}; "
          f"portfolio return {ci(rets)}" + (f"; index return {ci(index)}" if index else ""))
    print(f"decision latency p99 across markets: max {max(lat):.0f} us")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="warrant")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("run", "serve", "generate", "stress", "test"):
        s = sub.add_parser(name)
        s.add_argument("--data", default="data/sample")
        s.add_argument("--out", default="out")
        s.add_argument("--seed", type=int, default=42 if name == "generate" else None)
        s.add_argument("--days", type=int, default=504)
        s.add_argument("--clients", type=int, default=50)
        s.add_argument("--stress", type=float, default=1.0)
        s.add_argument("--runs", type=int, default=20)
        s.add_argument("--start", type=int, default=1000)
        s.add_argument("--port", type=int, default=8000)
        s.add_argument("--host", default="127.0.0.1")
    args = p.parse_args(argv)
    try:
        if args.cmd == "test":
            root = Path(__file__).resolve().parents[2]
            return subprocess.call(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                cwd=root)
        if args.cmd == "run":
            return cmd_run(args)
        if args.cmd == "stress":
            return cmd_stress(args)
        if args.cmd == "generate":
            market.save(market.generate(args.seed, args.days, args.clients, args.stress),
                        Path(args.data))
            print(f"dataset written to {args.data}")
            return 0
        from .server import serve
        host = os.environ.get("WARRANT_HOST", args.host)
        port = int(os.environ.get("WARRANT_PORT", args.port))
        if not 1 <= port <= 65535:
            raise ValueError("WARRANT_PORT must be between 1 and 65535")
        serve(dataset(args), host, port)
        return 0
    except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc!r}", file=sys.stderr)
        return 2
