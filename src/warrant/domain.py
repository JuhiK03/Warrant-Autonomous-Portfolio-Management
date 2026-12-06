"""Core value types. Money is integer paise and limits are basis points: no floats in compliance."""
from __future__ import annotations

from dataclasses import dataclass, field

BPS = 10_000
YEAR = 252
BUY, SELL = "BUY", "SELL"
UNCAPPED_SECTORS = frozenset({"SOVEREIGN", "DIVERSIFIED", "CASH"})
UNCAPPED_ISSUER_CLASSES = frozenset({"GOVT", "ETF", "CASHLIKE"})


@dataclass(frozen=True)
class Instrument:
    id: str
    asset_class: str       # EQUITY | ETF | GOVT | CORP | CASHLIKE | STRUCTURED
    sector: str
    risk: int              # 1 (safest) .. 5
    rating: int            # 0 = unrated asset, 1 = AAA, larger is worse
    is_equity: bool
    min_horizon: int       # years
    accredited_only: bool
    lot: int
    adv: int               # average daily volume, units


@dataclass(frozen=True)
class Mandate:
    id: str
    profile: str
    capital: int           # paise
    max_risk: int
    horizon: int
    accredited: bool
    excluded_sectors: tuple[str, ...]
    worst_rating: int
    max_issuer_bps: int
    max_sector_bps: int
    max_equity_bps: int
    min_cash_bps: int
    max_avg_risk_x100: int
    max_turnover_bps: int  # buys over a trailing year, relative to NAV


@dataclass(frozen=True)
class Order:
    account: str
    instrument: str
    side: str
    qty: int
    agent: str
    reason: str


@dataclass(frozen=True)
class Violation:
    rule: str
    detail: str


@dataclass
class Account:
    id: str
    cash: int
    holdings: dict[str, int] = field(default_factory=dict)
    buys: list[tuple[int, int]] = field(default_factory=list)  # (day, notional)
    traded_today: dict[str, str] = field(default_factory=dict)  # instrument -> side
    version: int = 0

    def nav(self, prices: dict[str, int]) -> int:
        return self.cash + sum(q * prices[i] for i, q in self.holdings.items())

    def turnover(self, day: int) -> int:
        return sum(n for d, n in self.buys if d > day - YEAR)
