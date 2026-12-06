"""Orchestrator: runs the agents over the horizon, routing every order through the kernel."""
from __future__ import annotations

import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from . import market

from .agents import REBALANCE_EVERY, Allocator, Guardian, RedTeam, Rebalancer, Sentinel
from .domain import Account, Order
from .kernel import Kernel, Policy, Warrant
from .ledger import Ledger
from .market import Dataset, World


SAMPLES_PER_RULE = 40


@dataclass
class Result:
    ledger: Ledger
    kernel: Kernel
    world: World
    accounts: dict[str, Account]
    nav: dict[str, list[int]]
    approved: int = 0
    resized: int = 0
    refused: int = 0
    refusals: Counter = field(default_factory=Counter)
    samples: list[dict] = field(default_factory=list)
    attacks: int = 0
    attacks_approved: int = 0
    latencies_ns: list[int] = field(default_factory=list)
    stressed_days: list[int] = field(default_factory=list)
    seconds: float = 0.0


def run(ds: Dataset, db: str = ":memory:", seed: int = 7, gated: bool = True,
        policy: Policy = Policy()) -> Result:
    market.validate(ds)
    started = time.perf_counter()
    world, ledger = World(ds), Ledger(db)
    kernel = Kernel(world, policy)
    sentinel = Sentinel(world)
    rebalancer = Rebalancer(world, Allocator(world, sentinel))
    guardian, red = Guardian(world), RedTeam(world, seed)
    accounts = {i: Account(i, m.capital) for i, m in ds.mandates.items()}
    res = Result(ledger, kernel, world, accounts, {i: [] for i in accounts})
    ledger.append("GENESIS", -1, {
        "instruments": [asdict(i) for i in ds.instruments.values()],
        "clients": [asdict(m) for m in ds.mandates.values()],
        "prices": ds.prices, "events": ds.events, "policy": asdict(policy)})
    peak = {i: m.capital for i, m in ds.mandates.items()}
    defensive = {i: False for i in accounts}
    order_of = list(accounts)

    def submit(acct: Account, order: Order) -> None:
        if not gated:  # ablation: the same agents with the gate removed
            if order.qty > 0 and order.instrument in world.instruments:
                price, fee = kernel.quote(order.instrument, order.side, order.qty)
                ledger.apply(kernel, acct, Warrant(order, world.day, price, fee, acct.version, ""))
            return
        t0 = time.perf_counter_ns()
        decision = kernel.authorize(acct, order)
        res.latencies_ns.append(time.perf_counter_ns() - t0)
        if decision.violations:
            rare = any(res.refusals[v.rule] < SAMPLES_PER_RULE for v in decision.violations)
            res.refusals.update(v.rule for v in decision.violations)
            if rare:  # keep examples of every rule, not just the commonest early ones
                res.samples.append({
                    "day": world.day, **asdict(order),
                    "filled": decision.warrant.order.qty if decision.warrant else 0,
                    "why": [f"{v.rule}: {v.detail}" for v in decision.violations]})
        if decision.warrant is None:
            res.refused += 1
            return
        ledger.execute(kernel, acct, decision.warrant)
        res.approved += 1
        res.resized += decision.warrant.order.qty < decision.requested

    for _ in range(len(ds.prices)):
        events = world.advance()
        day = world.day
        kernel.new_day()
        sentinel.observe()
        if sentinel.stressed:
            res.stressed_days.append(day)
        touched = any(e["type"] != "halt" for e in events)
        shift = day % len(order_of)  # rotate so no client always gets liquidity first
        for n, cid in enumerate(order_of[shift:] + order_of[:shift]):
            acct = accounts[cid]
            acct.traded_today.clear()
            nav = acct.nav(world.prices)
            peak[cid] = max(peak[cid], nav)
            drawdown = 1 - nav / peak[cid]
            limit = 0.04 + world.mandates[cid].max_risk * 0.02
            changed = False
            if not defensive[cid] and drawdown > limit:
                defensive[cid] = changed = True
            elif defensive[cid] and drawdown < limit / 2 and not sentinel.stressed:
                defensive[cid], changed = False, True
            for o in guardian.propose(acct):
                submit(acct, o)
            due = (day + int(cid[1:] if cid[1:].isdigit() else n)) % REBALANCE_EVERY == 0
            if day == 0 or due or changed or touched:
                scale = (0.6 if sentinel.stressed else 1.0) * (0.5 if defensive[cid] else 1.0)
                for o in rebalancer.propose(acct, scale, "defensive" if scale < 1 else "scheduled"):
                    submit(acct, o)
            if gated and (day + n) % 5 == 0:
                attack = red.attack(acct)
                if attack:
                    res.attacks += 1
                    # check only: an adversarial order is never allowed to be resized into a fill
                    res.attacks_approved += kernel.authorize(acct, attack, resize=False).approved
        for cid, acct in accounts.items():
            res.nav[cid].append(acct.nav(world.prices))
        ledger.append("EOD", day, {c: [a.cash, res.nav[c][-1]] for c, a in accounts.items()})
    ledger.db.commit()
    res.seconds = time.perf_counter() - started
    return res
