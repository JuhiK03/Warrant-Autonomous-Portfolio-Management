"""Datasets: seeded synthetic generator, loader, validator, and the day-by-day market view."""
from __future__ import annotations

import csv
import json
import math
import random
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .domain import Instrument, Mandate

SECTORS = ("BANKS", "TECH", "ENERGY", "PHARMA", "AUTO", "FMCG", "TOBACCO", "METALS")
PROFILES = {
    # max_risk, horizon, issuer, sector, equity, cash, avg_risk, turnover, worst_rating
    "CONSERVATIVE": (2, 2, 1500, 2500, 2000, 500, 200, 30000, 2),
    "MODERATE": (3, 4, 1200, 2500, 4500, 300, 260, 35000, 3),
    "BALANCED": (3, 5, 1200, 3000, 6000, 300, 290, 40000, 4),
    "GROWTH": (4, 7, 1200, 3000, 7500, 200, 340, 45000, 4),
    "AGGRESSIVE": (5, 10, 1200, 3500, 9000, 100, 400, 50000, 5),
}


@dataclass(frozen=True)
class Dataset:
    instruments: dict[str, Instrument]
    mandates: dict[str, Mandate]
    prices: list[dict[str, int]]  # one dict per trading day, paise
    events: list[dict]


def generate(seed: int, days: int = 504, clients: int = 50, stress: float = 1.0) -> Dataset:
    """Regime-switching factor market with crashes, halts, downgrades and mandate changes."""
    rng = random.Random(seed)
    specs: list[tuple[Instrument, float, float, float]] = []  # instrument, beta, vol, drift

    def add(iid, cls, sector, risk, rating, eq, hor, acc, lot, adv, beta, vol, drift):
        specs.append((Instrument(iid, cls, sector, risk, rating, eq, hor, acc, lot, adv),
                      beta, vol, drift))

    for s in SECTORS:
        for k in range(3):
            risk = 3 + (k == 2) + (k == 1 and rng.random() < .5)
            add(f"EQ_{s}_{k}", "EQUITY", s, risk, 0, True, 3, False, 1,
                rng.randint(40_000, 400_000), rng.uniform(.7, 1.5),
                rng.uniform(.10, .25) * (risk / 3), rng.uniform(.02, .16))
    add("ETF_INDEX", "ETF", "DIVERSIFIED", 3, 0, True, 3, False, 1, 2_000_000, 1.0, .03, .10)
    add("ETF_LOWVOL", "ETF", "DIVERSIFIED", 2, 0, True, 2, False, 1, 900_000, .55, .03, .09)
    for k, hor in enumerate((1, 2, 5)):
        add(f"GOV_{hor}Y", "GOVT", "SOVEREIGN", 1 + (k == 2), 1, False, hor, False, 1,
            900_000, -.03 * k, .015 + .025 * k, .065 + .005 * k)
    for k, s in enumerate(("BANKS", "ENERGY", "METALS", "AUTO", "PHARMA", "TECH")):
        rating = 1 + k % 5
        add(f"BOND_{s}", "CORP", s, 2 + (rating > 3), rating, False, 2, False, 1,
            150_000, .05 * rating, .02 + .012 * rating, .07 + .008 * rating)
    add("LIQUID_FUND", "CASHLIKE", "CASH", 1, 1, False, 0, False, 1, 5_000_000, 0, .002, .055)
    for k in range(3):
        add(f"NOTE_{k}", "STRUCTURED", SECTORS[k], 5, 4, False, 5, True, 10, 30_000,
            .8, .25, .13)

    price = {i.id: rng.randint(10_000, 300_000) for i, *_ in specs}
    prices, stressed = [], False
    crash_candidates = range(60, max(60, days - 5))
    crash_days = set(rng.sample(crash_candidates, min(3, len(crash_candidates))))
    for d in range(days):
        stressed = rng.random() < (.93 if stressed else .015 * stress)
        market = rng.gauss(-.0012 if stressed else .0006, (.019 if stressed else .0075) * stress)
        if d in crash_days:
            market -= rng.uniform(.04, .08) * stress
        for inst, beta, vol, drift in specs:
            r = drift / 252 + beta * market + rng.gauss(0, vol / math.sqrt(252))
            price[inst.id] = max(100, round(price[inst.id] * math.exp(max(-.35, min(.3, r)))))
        prices.append(dict(price))

    instruments = {i.id: i for i, *_ in specs}
    mandates = {}
    names = list(PROFILES)
    for n in range(clients):
        prof = names[n % len(names)]
        risk, hor, iss, sec, eq, cash, avg, turn, worst = PROFILES[prof]
        excl = tuple(sorted(rng.sample(("TOBACCO", "METALS", "ENERGY"), rng.choice((0, 0, 1, 2)))))
        mid = f"C{n + 1:03d}"
        mandates[mid] = Mandate(
            mid, prof, rng.randint(25, 500) * 100_000 * 100, risk, hor + rng.randint(0, 2),
            prof in ("GROWTH", "AGGRESSIVE") and rng.random() < .5, excl, worst, iss, sec, eq,
            cash, avg, turn)

    events: list[dict] = []
    ids = list(instruments)
    span = range(20, max(20, days - 20))
    for _ in range(max(1, days // 25)) if span else []:
        d, iid = rng.choice(span), rng.choice(ids)
        events.append({"day": d, "type": "halt", "instrument": iid, "until": d + rng.randint(1, 8)})
    for _ in range(max(1, days // 70)) if span else []:
        iid = rng.choice([i for i in ids if i.startswith(("BOND", "EQ"))])
        base = instruments[iid]
        events.append({"day": rng.choice(span), "type": "reclassify", "instrument": iid,
                       "risk": min(5, base.risk + rng.randint(1, 2)),
                       "rating": min(6, base.rating + 2) if base.rating else 0})
    for _ in range(max(1, days // 100)) if span else []:
        d, iid = rng.choice(span), rng.choice(ids)
        events.append({"day": d, "type": "restrict", "instrument": iid})
        events.append({"day": d + rng.randint(20, 80), "type": "unrestrict", "instrument": iid})
    for _ in range(max(1, clients // 8)) if span else []:
        cid = rng.choice(list(mandates))
        risk, hor, iss, sec, eq, cash, avg, turn, worst = PROFILES["CONSERVATIVE"]
        events.append({"day": rng.choice(span), "type": "mandate", "account": cid,
                       "changes": {"profile": "CONSERVATIVE", "max_risk": risk, "horizon": hor,
                                   "max_equity_bps": eq, "min_cash_bps": cash,
                                   "max_avg_risk_x100": avg, "worst_rating": worst}})
    events.sort(key=lambda e: e["day"])
    return Dataset(instruments, mandates, prices, events)


def save(ds: Dataset, path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for name, obj in (("instruments", [asdict(i) for i in ds.instruments.values()]),
                      ("clients", [asdict(m) for m in ds.mandates.values()]),
                      ("events", ds.events)):
        (path / f"{name}.json").write_text(json.dumps(obj, indent=1) + "\n")
    with (path / "prices.csv").open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["day", *ds.instruments])
        w.writerows([d, *(p[i] for i in ds.instruments)] for d, p in enumerate(ds.prices))


def load(path: Path) -> Dataset:
    """Load an external dataset (same four files as data/sample) and validate it."""
    required_files = ("instruments.json", "clients.json", "prices.csv", "events.json")
    missing = [name for name in required_files if not (path / name).is_file()]
    if missing:
        raise ValueError(f"missing dataset files: {', '.join(missing)}")
    read = lambda n: json.loads((path / n).read_text(encoding="utf-8"))
    instruments = {r["id"]: Instrument(**r) for r in read("instruments.json")}
    mandates = {r["id"]: Mandate(**{**r, "excluded_sectors": tuple(r["excluded_sectors"])})
                for r in read("clients.json")}
    with (path / "prices.csv").open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError("prices.csv has no header")
        if "day" not in reader.fieldnames:
            raise ValueError("prices.csv is missing the day column")
        if set(reader.fieldnames) != {"day", *instruments}:
            raise ValueError("prices.csv columns do not match instrument identifiers")
        prices = []
        for day, row in enumerate(reader):
            try:
                if int(row["day"]) != day:
                    raise ValueError(f"prices.csv day column is not sequential at row {day}")
                prices.append({i: int(row[i]) for i in instruments})
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"malformed prices.csv row {day}: {exc}") from exc
    ds = Dataset(instruments, mandates, prices, sorted(read("events.json"), key=lambda e: e["day"]))
    validate(ds)
    return ds


def validate(ds: Dataset) -> None:
    if not ds.instruments or not ds.mandates or not ds.prices:
        raise ValueError("dataset needs at least one instrument, client and price day")
    if not isinstance(ds.instruments, dict) or not isinstance(ds.mandates, dict):
        raise ValueError("dataset instruments and mandates must be dictionaries")
    instrument_ids = set(ds.instruments)
    mandate_ids = set(ds.mandates)
    if any(type(iid) is not str or not iid for iid in instrument_ids):
        raise ValueError("instrument identifiers must be non-empty strings")
    if any(type(cid) is not str or not cid for cid in mandate_ids):
        raise ValueError("client identifiers must be non-empty strings")

    for i in ds.instruments.values():
        if not isinstance(i, Instrument):
            raise ValueError("instrument entries must be Instrument values")
        if type(i.id) is not str or not i.id or i.id not in instrument_ids:
            raise ValueError(f"bad instrument identifier {i.id!r}")
        if i.asset_class not in {"EQUITY", "ETF", "GOVT", "CORP", "CASHLIKE", "STRUCTURED"}:
            raise ValueError(f"instrument {i.id}: unknown asset class")
        if type(i.sector) is not str or not i.sector:
            raise ValueError(f"instrument {i.id}: sector must be a non-empty string")
        if type(i.risk) is not int or isinstance(i.risk, bool) or not 1 <= i.risk <= 5:
            raise ValueError(f"instrument {i.id}: risk must be an integer from 1 to 5")
        if type(i.rating) is not int or isinstance(i.rating, bool) or not 0 <= i.rating <= 6:
            raise ValueError(f"instrument {i.id}: rating must be an integer from 0 to 6")
        if type(i.is_equity) is not bool or type(i.accredited_only) is not bool:
            raise ValueError(f"instrument {i.id}: booleans are malformed")
        if type(i.min_horizon) is not int or i.min_horizon < 0:
            raise ValueError(f"instrument {i.id}: minimum horizon must be non-negative")
        if type(i.lot) is not int or isinstance(i.lot, bool) or i.lot <= 0:
            raise ValueError(f"instrument {i.id}: lot must be a positive integer")
        if type(i.adv) is not int or isinstance(i.adv, bool) or i.adv < 0:
            raise ValueError(f"instrument {i.id}: ADV must be a non-negative integer")

    for m in ds.mandates.values():
        if not isinstance(m, Mandate):
            raise ValueError("mandate entries must be Mandate values")
        if type(m.id) is not str or not m.id or m.id not in mandate_ids:
            raise ValueError(f"bad client identifier {m.id!r}")
        if type(m.profile) is not str or not m.profile:
            raise ValueError(f"client {m.id}: profile must be a non-empty string")
        if type(m.capital) is not int or isinstance(m.capital, bool) or m.capital <= 0:
            raise ValueError(f"client {m.id}: capital must be a positive integer")
        if type(m.max_risk) is not int or not 1 <= m.max_risk <= 5:
            raise ValueError(f"client {m.id}: max_risk must be an integer from 1 to 5")
        if type(m.horizon) is not int or m.horizon < 0:
            raise ValueError(f"client {m.id}: horizon must be non-negative")
        if type(m.accredited) is not bool:
            raise ValueError(f"client {m.id}: accredited must be boolean")
        if not isinstance(m.excluded_sectors, tuple) or any(
                type(s) is not str or not s for s in m.excluded_sectors):
            raise ValueError(f"client {m.id}: excluded sectors must be a tuple of strings")
        if type(m.worst_rating) is not int or not 0 <= m.worst_rating <= 6:
            raise ValueError(f"client {m.id}: worst_rating must be an integer from 0 to 6")
        for name, value in (
                ("max_issuer_bps", m.max_issuer_bps),
                ("max_sector_bps", m.max_sector_bps),
                ("max_equity_bps", m.max_equity_bps),
                ("min_cash_bps", m.min_cash_bps)):
            if type(value) is not int or isinstance(value, bool) or not 0 <= value <= 10000:
                raise ValueError(f"client {m.id}: {name} must be an integer from 0 to 10000")
        if (type(m.max_turnover_bps) is not int
                or isinstance(m.max_turnover_bps, bool)
                or not 0 <= m.max_turnover_bps <= 100000):
            raise ValueError(f"client {m.id}: max_turnover_bps must be an integer from 0 to 100000")
        if (type(m.max_avg_risk_x100) is not int
                or isinstance(m.max_avg_risk_x100, bool)
                or not 0 <= m.max_avg_risk_x100 <= 500):
            raise ValueError(f"client {m.id}: max_avg_risk_x100 must be an integer from 0 to 500")

    if len(ds.prices) == 0:
        raise ValueError("dataset needs at least one trading day")
    for d, p in enumerate(ds.prices):
        if not isinstance(p, dict) or set(p) != instrument_ids:
            raise ValueError(f"day {d}: missing or unknown instrument prices")
        if any(v <= 0 for v in p.values()):
            raise ValueError(f"day {d}: prices must be positive integers (paise)")
        if any(type(v) is not int or isinstance(v, bool) for v in p.values()):
            raise ValueError(f"day {d}: prices must be integer paise")

    if not isinstance(ds.events, list):
        raise ValueError("events must be a list")
    for e in ds.events:
        if not isinstance(e, dict) or type(e.get("day")) is not int:
            raise ValueError("malformed market event")
        if type(e["day"]) is not int or e["day"] < 0:
            raise ValueError("event day must be a non-negative integer")
        if e["type"] != "unrestrict" and e["day"] >= len(ds.prices):
            raise ValueError(f"event day {e['day']} is outside the simulation")
        if e["type"] not in {"halt", "reclassify", "restrict", "unrestrict", "mandate"}:
            raise ValueError(f"unknown event type {e['type']}")
        if e["type"] == "mandate":
            if e["account"] not in ds.mandates:
                raise ValueError(f"event for unknown client {e['account']}")
            if not isinstance(e.get("changes"), dict) or not e["changes"]:
                raise ValueError("mandate event must contain changes")
            unknown = set(e["changes"]) - set(asdict(ds.mandates[e["account"]]))
            if unknown:
                raise ValueError(f"mandate event contains unknown fields: {sorted(unknown)}")
            changes = e["changes"]
            integer_ranges = {
                "max_risk": (1, 5),
                "horizon": (0, 100),
                "max_issuer_bps": (0, 10000),
                "max_sector_bps": (0, 10000),
                "max_equity_bps": (0, 10000),
                "min_cash_bps": (0, 10000),
                "max_turnover_bps": (0, 100000),
                "max_avg_risk_x100": (0, 500),
                "worst_rating": (0, 6),
            }
            for field, value in changes.items():
                if field in integer_ranges:
                    low, high = integer_ranges[field]
                    if type(value) is not int or isinstance(value, bool) or not low <= value <= high:
                        raise ValueError(f"mandate event has invalid {field}")
                elif field == "accredited" and type(value) is not bool:
                    raise ValueError("mandate event accredited must be boolean")
                elif field == "profile" and (type(value) is not str or not value):
                    raise ValueError("mandate event profile must be a non-empty string")
                elif field == "excluded_sectors" and (
                        not isinstance(value, (list, tuple))
                        or any(type(item) is not str or not item for item in value)):
                    raise ValueError("mandate event excluded_sectors must contain strings")
        else:
            if e.get("instrument") not in ds.instruments:
                raise ValueError(f"event for unknown instrument {e.get('instrument')}")
        if e["type"] == "halt":
            if type(e.get("until")) is not int or e["until"] < e["day"]:
                raise ValueError("halt event has an invalid until day")
        if e["type"] == "reclassify":
            if (type(e.get("risk")) is not int or not 1 <= e["risk"] <= 5
                    or type(e.get("rating")) is not int or not 0 <= e["rating"] <= 6):
                raise ValueError("reclassification has invalid risk or rating")


class World:
    """The market as it stands on one day, with all events up to that day applied."""

    def __init__(self, ds: Dataset):
        self.ds = ds
        self.day = -1
        self.instruments = dict(ds.instruments)
        self.mandates = dict(ds.mandates)
        self.restricted: set[str] = set()
        self.halted_until: dict[str, int] = {}
        self.prices: dict[str, int] = {}
        self._by_day: dict[int, list[dict]] = {}
        for e in ds.events:
            self._by_day.setdefault(e["day"], []).append(e)

    def advance(self) -> list[dict]:
        self.day += 1
        self.prices = self.ds.prices[self.day]
        todays = self._by_day.get(self.day, [])
        for e in todays:
            kind = e["type"]
            if kind == "halt":
                iid = e["instrument"]
                self.halted_until[iid] = max(e["until"], self.halted_until.get(iid, 0))
            elif kind == "reclassify":
                iid = e["instrument"]
                self.instruments[iid] = replace(self.instruments[iid], risk=e["risk"],
                                                rating=e["rating"])
            elif kind == "restrict":
                self.restricted.add(e["instrument"])
            elif kind == "unrestrict":
                self.restricted.discard(e["instrument"])
            else:
                changes = dict(e["changes"])
                self.mandates[e["account"]] = replace(self.mandates[e["account"]], **changes)
        return todays

    def halted(self, iid: str) -> bool:
        return self.day < self.halted_until.get(iid, 0)
