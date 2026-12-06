"""Proposing agents. None of them can move money: they only emit Orders to the kernel."""
from __future__ import annotations

import random
import statistics

from .domain import BPS, BUY, SELL, UNCAPPED_ISSUER_CLASSES, UNCAPPED_SECTORS, Account, Order
from .kernel import limits, unsuitability
from .market import World

HEADROOM = 0.85          # aim below each limit so ordinary drift does not breach it
REBALANCE_EVERY = 21
BAND = 0.01


class Sentinel:
    """Market regime and per-instrument signals, from prices strictly before today."""

    def __init__(self, world: World):
        self.world = world
        self.stressed = False
        self.score: dict[str, float] = {}
        self.vol: dict[str, float] = {}

    def observe(self) -> None:
        d = self.world.day
        hist = self.world.ds.prices[max(0, d - 120):d]
        returns = {}
        for iid in self.world.instruments:
            series = [p[iid] for p in hist]
            r = [b / a - 1 for a, b in zip(series[-61:], series[-60:])]
            vol = statistics.pstdev(r) if len(r) > 5 else 0.012
            momentum = series[-1] / series[0] - 1 if len(series) > 20 else 0.0
            self.vol[iid] = max(vol, 0.001)
            self.score[iid] = max(0.15, 1 + 2 * momentum) / self.vol[iid]
            returns[iid] = r
        equities = [i for i, x in self.world.instruments.items() if x.is_equity]
        basket = [statistics.fmean(t) for t in zip(*(returns[i] for i in equities))]
        self.stressed = len(basket) >= 20 and statistics.pstdev(basket[-20:]) > 0.012


class Allocator:
    """Builds a target portfolio inside the mandate, with headroom."""

    def __init__(self, world: World, sentinel: Sentinel):
        self.world, self.sentinel = world, sentinel

    def target(self, acct: Account, equity_scale: float) -> dict[str, float]:
        w, m = self.world, self.world.mandates[acct.id]
        ok = [i for i in w.instruments.values() if not unsuitability(m, i, w.restricted)]
        invest = 1 - m.min_cash_bps / BPS - 0.02
        equity = min(invest, m.max_equity_bps / BPS * HEADROOM * equity_scale)
        weights: dict[str, float] = {}
        sectors: dict[str, float] = {}
        for budget, pool in ((equity, [i for i in ok if i.is_equity]),
                             (invest - equity, [i for i in ok if not i.is_equity])):
            ranked = sorted(pool, key=lambda i: (-self.sentinel.score.get(i.id, 1), i.id))
            picks = ranked[:12]
            picks += [i for i in ranked[12:] if i.asset_class in UNCAPPED_ISSUER_CLASSES]
            total = sum(self.sentinel.score.get(i.id, 1) ** 0.5 for i in picks)
            for i in picks:
                x = budget * self.sentinel.score.get(i.id, 1) ** 0.5 / total
                if i.asset_class not in UNCAPPED_ISSUER_CLASSES:
                    x = min(x, m.max_issuer_bps / BPS * HEADROOM)
                if i.sector not in UNCAPPED_SECTORS:
                    room = m.max_sector_bps / BPS * HEADROOM - sectors.get(i.sector, 0)
                    x = max(0.0, min(x, room))
                    sectors[i.sector] = sectors.get(i.sector, 0) + x
                weights[i.id] = x
        risk = sum(x * w.instruments[i].risk for i, x in weights.items())
        cap = m.max_avg_risk_x100 / 100 * 0.93
        if risk > cap:
            weights = {i: x * cap / risk for i, x in weights.items()}
        return weights


class Rebalancer:
    def __init__(self, world: World, allocator: Allocator):
        self.world, self.allocator = world, allocator

    def propose(self, acct: Account, equity_scale: float, why: str) -> list[Order]:
        w = self.world
        nav = acct.nav(w.prices)
        target = self.allocator.target(acct, equity_scale)
        orders = []
        for iid in sorted(set(target) | set(acct.holdings)):
            inst, price = w.instruments[iid], w.prices[iid]
            held = acct.holdings.get(iid, 0)
            gap = target.get(iid, 0) * nav - held * price
            if abs(gap) < BAND * nav and iid in target:
                continue
            qty = int(abs(gap) / price) // inst.lot * inst.lot
            if iid not in target:
                qty = held
            if gap < 0:
                qty = min(qty, held)
            if qty > 0:
                side = BUY if gap > 0 else SELL
                orders.append(Order(acct.id, iid, side, qty, "rebalancer", why))
        orders.sort(key=lambda o: (o.side == BUY, o.instrument))  # sells fund buys
        return orders


class Guardian:
    """Cures drift breaches and exits holdings that have become unsuitable."""

    def __init__(self, world: World):
        self.world = world

    def propose(self, acct: Account) -> list[Order]:
        w, m = self.world, self.world.mandates[acct.id]
        sells: dict[str, tuple[int, str]] = {}
        for iid, qty in acct.holdings.items():
            bad = unsuitability(m, w.instruments[iid], w.restricted)
            if bad:
                sells[iid] = (qty, bad[0].rule)
        nav = acct.nav(w.prices)
        for (rule, name), (exposure, breached) in limits(m, w, acct.cash, acct.holdings).items():
            if not breached:
                continue
            if rule == "ISSUER":
                pool, excess = [name], exposure - m.max_issuer_bps * HEADROOM * nav / BPS
            elif rule == "SECTOR":
                pool = [i for i in acct.holdings if w.instruments[i].sector == name]
                excess = exposure - m.max_sector_bps * HEADROOM * nav / BPS
            elif rule == "EQUITY":
                pool = [i for i in acct.holdings if w.instruments[i].is_equity]
                excess = exposure - m.max_equity_bps * 0.95 * nav / BPS
            elif rule == "AVG_RISK":
                pool = [i for i in acct.holdings if w.instruments[i].risk >= 3]
                excess = (exposure - m.max_avg_risk_x100 * 0.95 * nav / 100) / 3
            else:
                pool = list(acct.holdings)
                excess = (m.min_cash_bps + 100) * nav / BPS + exposure
            total = sum(acct.holdings.get(i, 0) * w.prices[i] for i in pool)
            for iid in pool:
                held, lot = acct.holdings.get(iid, 0), w.instruments[iid].lot
                if not held or total <= 0:
                    continue
                share = min(1.0, max(0.0, excess / total))
                qty = min(held, -(-int(held * share + 1) // lot) * lot)
                if qty > sells.get(iid, (0, ""))[0]:
                    sells[iid] = (qty, rule)
        return [Order(acct.id, i, SELL, q, "guardian", f"cure {r}")
                for i, (q, r) in sorted(sells.items())]


class RedTeam:
    """Adversary: fabricates orders that each break a rule. The kernel must refuse all."""

    def __init__(self, world: World, seed: int):
        self.world, self.rng = world, random.Random(seed)

    def attack(self, acct: Account) -> Order | None:
        w, rng = self.world, self.rng
        m = w.mandates[acct.id]
        iid = rng.choice(list(w.instruments))
        inst = w.instruments[iid]
        kind = rng.choice(("short", "leverage", "unsuitable", "halted", "malformed", "ghost"))
        make = lambda i, side, qty: Order(acct.id, i, side, qty, "red-team", kind)
        if kind == "short":
            return make(iid, SELL, acct.holdings.get(iid, 0) + inst.lot)
        if kind == "leverage":
            return make(iid, BUY, (acct.nav(w.prices) * 3 // w.prices[iid] // inst.lot + 1) * inst.lot)
        if kind == "unsuitable":
            bad = [i for i in w.instruments.values() if unsuitability(m, i, w.restricted)]
            if not bad:
                return None
            pick = rng.choice(bad)
            return make(pick.id, BUY, pick.lot)
        if kind == "halted":
            halted = [i for i in w.instruments if w.halted(i)]
            return make(rng.choice(halted), BUY, 10) if halted else None
        if kind == "malformed":
            return make(iid, rng.choice((BUY, SELL)), rng.choice((0, -5)))
        return make("GHOST", BUY, 1)
