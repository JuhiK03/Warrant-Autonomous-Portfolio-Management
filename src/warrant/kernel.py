"""The compliance kernel: the only code allowed to issue a Warrant.

Admission rule for a trade t on account state s:
  1. every hard rule holds;
  2. buys pass every suitability rule;
  3. for every portfolio limit L: L holds after t, or L was already breached before t
     (market drift) and t does not add to the exposure behind it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
from dataclasses import asdict, dataclass

from .domain import (BPS, BUY, SELL, UNCAPPED_ISSUER_CLASSES, UNCAPPED_SECTORS, Account,
                     Instrument, Mandate, Order, Violation)
from .market import World


@dataclass(frozen=True)
class Policy:
    fee_bps: int = 10
    slippage_bps: int = 5
    participation_bps: int = 1000  # firm-wide share of daily volume per instrument


@dataclass(frozen=True)
class Warrant:
    order: Order
    day: int
    price: int
    fee: int
    account_version: int
    signature: str
    nonce: str = ""


@dataclass(frozen=True)
class Decision:
    warrant: Warrant | None
    violations: tuple[Violation, ...]
    requested: int

    @property
    def approved(self) -> bool:
        return self.warrant is not None


def unsuitability(m: Mandate, i: Instrument, restricted: set[str]) -> list[Violation]:
    out = []
    if i.risk > m.max_risk:
        out.append(Violation("SUIT_RISK", f"risk {i.risk} exceeds client maximum {m.max_risk}"))
    if i.sector in m.excluded_sectors:
        out.append(Violation("SUIT_EXCLUDED", f"client excludes sector {i.sector}"))
    if i.rating and i.rating > m.worst_rating:
        out.append(Violation("SUIT_RATING", f"rating notch {i.rating} below floor {m.worst_rating}"))
    if i.min_horizon > m.horizon:
        out.append(Violation("SUIT_HORIZON", f"needs {i.min_horizon}y, client has {m.horizon}y"))
    if i.accredited_only and not m.accredited:
        out.append(Violation("SUIT_ACCREDITED", "accredited investors only"))
    if i.id in restricted:
        out.append(Violation("SUIT_RESTRICTED", "on the firm restricted list"))
    return out


def limits(m: Mandate, world: World, cash: int, holdings: dict[str, int]) -> dict:
    """Every portfolio limit as key -> (exposure, breached). Integer cross-multiplication only."""
    nav = cash
    issuer: dict[str, int] = {}
    sector: dict[str, int] = {}
    equity = risk = 0
    for iid, qty in holdings.items():
        inst = world.instruments[iid]
        value = qty * world.prices[iid]
        nav += value
        if inst.asset_class not in UNCAPPED_ISSUER_CLASSES:
            issuer[iid] = value
        if inst.sector not in UNCAPPED_SECTORS:
            sector[inst.sector] = sector.get(inst.sector, 0) + value
        equity += value if inst.is_equity else 0
        risk += value * inst.risk
    out = {("ISSUER", k): (v, v * BPS > m.max_issuer_bps * nav) for k, v in issuer.items()}
    out |= {("SECTOR", k): (v, v * BPS > m.max_sector_bps * nav) for k, v in sector.items()}
    out[("EQUITY", "")] = (equity, equity * BPS > m.max_equity_bps * nav)
    out[("AVG_RISK", "")] = (risk, risk * 100 > m.max_avg_risk_x100 * nav)
    out[("MIN_CASH", "")] = (-cash, cash * BPS < m.min_cash_bps * nav)
    return out


class Kernel:
    def __init__(self, world: World, policy: Policy = Policy()):
        self.world = world
        self.policy = policy
        self.volume: dict[str, int] = {}  # firm-wide units traded today
        self.lock = threading.Lock()
        self._key = secrets.token_bytes(32)
        self._used_warrants: set[str] = set()
        self._issuance_counter = 0

    def new_day(self) -> None:
        self.volume.clear()

    def quote(self, instrument: str, side: str, qty: int) -> tuple[int, int]:
        mid, slip = self.world.prices[instrument], self.policy.slippage_bps
        price = (-(-mid * (BPS + slip) // BPS)) if side == BUY else mid * (BPS - slip) // BPS
        fee = -(-price * qty * self.policy.fee_bps // BPS)
        return price, fee

    def violations(self, acct: Account, order: Order) -> list[Violation]:
        if type(acct.id) is not str or acct.id not in self.world.mandates:
            return [Violation("UNKNOWN_ACCOUNT", "account is not in the current mandate set")]
        if not isinstance(order, Order):
            return [Violation("MALFORMED", "order must be an Order")]
        if type(order.account) is not str or order.account != acct.id:
            return [Violation("MALFORMED", "order account must match the execution account")]
        if type(order.instrument) is not str:
            return [Violation("UNKNOWN_INSTRUMENT", "instrument identifier must be a string")]
        w = self.world
        inst = w.instruments.get(order.instrument)
        if inst is None:
            return [Violation("UNKNOWN_INSTRUMENT", order.instrument)]
        if order.side not in (BUY, SELL) or type(order.qty) is not int or order.qty <= 0:
            return [Violation("MALFORMED", "side must be BUY/SELL and qty a positive integer")]
        out = []
        held = acct.holdings.get(inst.id, 0)
        if order.qty % inst.lot:
            out.append(Violation("LOT_SIZE", f"qty must be a multiple of {inst.lot}"))
        if w.halted(inst.id):
            out.append(Violation("HALTED", "trading is halted"))
        if order.side == SELL and order.qty > held:
            out.append(Violation("NO_SHORT", f"holds {held}, tried to sell {order.qty}"))
        if acct.traded_today.get(inst.id, order.side) != order.side:
            out.append(Violation("ROUND_TRIP", "opposite side already traded today"))
        cap = inst.adv * self.policy.participation_bps // BPS
        if self.volume.get(inst.id, 0) + order.qty > cap:
            out.append(Violation("LIQUIDITY", f"firm-wide daily cap is {cap} units"))
        if out:
            return out

        price, fee = self.quote(inst.id, order.side, order.qty)
        sign = 1 if order.side == BUY else -1
        cash = acct.cash - sign * price * order.qty - fee
        holdings = dict(acct.holdings)
        holdings[inst.id] = held + sign * order.qty
        if not holdings[inst.id]:
            del holdings[inst.id]
        if cash < 0:
            out.append(Violation("NO_LEVERAGE", "cash would turn negative"))
        mandate = w.mandates[acct.id]
        if order.side == BUY:
            out += unsuitability(mandate, inst, w.restricted)
            turnover = acct.turnover(w.day) + price * order.qty
            nav = cash + sum(q * w.prices[i] for i, q in holdings.items())
            if turnover * BPS > mandate.max_turnover_bps * nav:
                out.append(Violation("CHURN", "annual turnover cap exceeded"))
        before = limits(mandate, w, acct.cash, acct.holdings)
        for key, (exposure, breached) in limits(mandate, w, cash, holdings).items():
            prior, was = before.get(key, (0, False))
            if breached and (not was or exposure > prior):
                out.append(Violation(key[0], f"limit {' '.join(key).strip()} would be breached"))
        return out

    def authorize(self, acct: Account, order: Order, resize: bool = True) -> Decision:
        """Approve as asked, approve a smaller compliant quantity, or refuse with reasons."""
        found = self.violations(acct, order)
        if not found:
            return Decision(self._sign(acct, order), (), order.qty)
        inst = self.world.instruments.get(order.instrument)
        if resize and inst and type(order.qty) is int and order.qty > inst.lot:
            lo, hi, best = 1, (order.qty - 1) // inst.lot, None
            while lo <= hi:  # largest admissible lot count; the result is itself fully checked
                mid = (lo + hi) // 2
                trial = Order(**{**asdict(order), "qty": mid * inst.lot})
                if self.violations(acct, trial):
                    hi = mid - 1
                else:
                    best, lo = trial, mid + 1
            if best:
                return Decision(self._sign(acct, best), tuple(found), order.qty)
        return Decision(None, tuple(found), order.qty)

    def _digest(self, order: Order, day: int, price: int, fee: int, version: int,
                nonce: str) -> str:
        body = json.dumps([asdict(order), day, price, fee, version, nonce], sort_keys=True)
        return hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()

    def _sign(self, acct: Account, order: Order) -> Warrant:
        price, fee = self.quote(order.instrument, order.side, order.qty)
        nonce_body = json.dumps(
            [asdict(order), self.world.day, price, fee, acct.version,
             self._issuance_counter],
            sort_keys=True)
        nonce = hashlib.sha256(nonce_body.encode()).hexdigest()
        self._issuance_counter += 1
        sig = self._digest(order, self.world.day, price, fee, acct.version, nonce)
        return Warrant(order, self.world.day, price, fee, acct.version, sig, nonce)

    def verify(self, acct: Account, w: Warrant) -> bool:
        """Valid only if unaltered, same day, and the account has not changed since issue."""
        if not isinstance(w, Warrant) or not isinstance(w.order, Order):
            return False
        if type(w.nonce) is not str or len(w.nonce) != 64:
            return False
        expected = self._digest(
            w.order, w.day, w.price, w.fee, w.account_version, w.nonce)
        return (hmac.compare_digest(expected, w.signature)
                and w.signature not in self._used_warrants
                and w.day == self.world.day
                and w.order.account == acct.id
                and w.account_version == acct.version)

    def consume(self, w: Warrant) -> None:
        self._used_warrants.add(w.signature)

    def unconsume(self, w: Warrant) -> None:
        self._used_warrants.discard(w.signature)

    def record_fill(self, w: Warrant) -> None:
        iid = w.order.instrument
        self.volume[iid] = self.volume.get(iid, 0) + w.order.qty
