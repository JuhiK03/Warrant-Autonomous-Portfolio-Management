"""Independent auditor.

Reads only the ledger database and re-derives every rule from the written policy. It deliberately
imports nothing from kernel, agents, engine or market, so a bug there cannot hide itself here.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from fractions import Fraction


def audit(db: sqlite3.Connection, expected_head: str | None = None) -> dict:
    rows = db.execute("SELECT kind, day, payload, hash FROM log ORDER BY seq").fetchall()
    if not rows:
        return {"intact": False, "broken_at": 0, "error": "ledger is empty"}
    prev = "0" * 64
    for n, (kind, day, text, digest) in enumerate(rows):
        prev = hashlib.sha256(f"{prev}|{kind}|{day}|{text}".encode()).hexdigest()
        if prev != digest:
            return {"intact": False, "broken_at": n + 1}
    if expected_head is not None and prev != expected_head:
        return {"intact": False, "broken_at": len(rows)}
    genesis_indices = [n for n, row in enumerate(rows) if row[0] == "GENESIS"]
    if not genesis_indices:
        return {"intact": False, "broken_at": 0, "error": "ledger has no genesis record"}
    genesis_index = genesis_indices[-1]
    g = json.loads(rows[genesis_index][2])
    replay_rows = rows[genesis_index + 1:]
    inst = {i["id"]: dict(i) for i in g["instruments"]}
    client = {c["id"]: dict(c) for c in g["clients"]}
    policy, prices = g["policy"], g["prices"]
    cash = {c: v["capital"] for c, v in client.items()}
    held: dict[str, Counter] = {c: Counter() for c in client}
    bought: dict[str, list] = {c: [] for c in client}
    versions: dict[str, int] = {c: 0 for c in client}
    restricted: set = set()
    halted: dict = {}
    volume: Counter = Counter()
    sides: dict = {}
    active: list = []
    open_since: dict = {}
    cured: list = []
    passive = Counter()
    mismatches = trades = 0
    today = -1

    def unsuitable(c: str, i: str) -> list:
        m, x = client[c], inst[i]
        checks = {
            "SUIT_RISK": x["risk"] > m["max_risk"],
            "SUIT_EXCLUDED": x["sector"] in m["excluded_sectors"],
            "SUIT_RATING": x["rating"] > 0 and x["rating"] > m["worst_rating"],
            "SUIT_HORIZON": x["min_horizon"] > m["horizon"],
            "SUIT_ACCREDITED": x["accredited_only"] and not m["accredited"],
            "SUIT_RESTRICTED": i in restricted}
        return [k for k, bad in checks.items() if bad]

    def measure(c: str) -> dict:
        m = client[c]
        values = {i: q * prices[today][i] for i, q in held[c].items() if q}
        nav = cash[c] + sum(values.values())
        groups: Counter = Counter()
        for i, v in values.items():
            x = inst[i]
            if x["asset_class"] not in ("GOVT", "ETF", "CASHLIKE"):
                groups["ISSUER", i] += v
            if x["sector"] not in ("SOVEREIGN", "DIVERSIFIED", "CASH"):
                groups["SECTOR", x["sector"]] += v
            if x["is_equity"]:
                groups["EQUITY", ""] += v
            groups["AVG_RISK", ""] += v * x["risk"]
        caps = {"ISSUER": Fraction(m["max_issuer_bps"], 10000),
                "SECTOR": Fraction(m["max_sector_bps"], 10000),
                "EQUITY": Fraction(m["max_equity_bps"], 10000),
                "AVG_RISK": Fraction(m["max_avg_risk_x100"], 100)}
        out = {k: (v, v > caps[k[0]] * nav) for k, v in groups.items()}
        out["MIN_CASH", ""] = (-cash[c], cash[c] < Fraction(m["min_cash_bps"], 10000) * nav)
        return out

    for kind, day, text, _ in replay_rows:
        while today < day:
            today += 1
            volume.clear()
            sides.clear()
            for e in g["events"]:
                if e["day"] != today:
                    continue
                if e["type"] == "halt":
                    halted[e["instrument"]] = max(e["until"], halted.get(e["instrument"], 0))
                elif e["type"] == "reclassify":
                    inst[e["instrument"]].update(risk=e["risk"], rating=e["rating"])
                elif e["type"] == "restrict":
                    restricted.add(e["instrument"])
                elif e["type"] == "unrestrict":
                    restricted.discard(e["instrument"])
                else:
                    client[e["account"]].update(e["changes"])
        p = json.loads(text)
        if kind == "TRADE":
            trades += 1
            try:
                c, i, side, q = p["account"], p["instrument"], p["side"], p["qty"]
            except (KeyError, TypeError):
                active.append({"day": today, "rules": ["MALFORMED_TRADE"]})
                continue
            broke = []
            if c not in cash or i not in inst:
                broke.append("UNKNOWN_ACCOUNT_INSTRUMENT")
                active.append({"day": today, **p, "rules": broke})
                continue
            if type(q) is not int or isinstance(q, bool) or q <= 0:
                broke.append("LOT_SIZE")
            if p.get("warrant_day") != today:
                broke.append("UNAUTHORIZED_WARRANT")
            nonce = p.get("warrant_nonce")
            if (type(nonce) is not str or len(nonce) != 64
                    or any(ch not in "0123456789abcdef" for ch in nonce)):
                broke.append("UNAUTHORIZED_WARRANT")
            if type(p.get("account_version")) is not int or p.get("account_version") != versions.get(c):
                broke.append("UNAUTHORIZED_WARRANT")
            before = measure(c)
            mid, slip = prices[today][i], policy["slippage_bps"]
            ratio = Fraction(10000 + slip if side == "BUY" else 10000 - slip, 10000)
            exact = mid * ratio
            price = -(-exact.numerator // exact.denominator) if side == "BUY" else int(exact)
            fee_exact = Fraction(price * q * policy["fee_bps"], 10000)
            if p["price"] != price or p["fee"] != -(-fee_exact.numerator // fee_exact.denominator):
                broke.append("PRICE_OR_FEE")
            if q <= 0 or q % inst[i]["lot"]:
                broke.append("LOT_SIZE")
            if today < halted.get(i, 0):
                broke.append("HALTED")
            if sides.setdefault((c, i), side) != side:
                broke.append("ROUND_TRIP")
            volume[i] += q
            if volume[i] * 10000 > inst[i]["adv"] * policy["participation_bps"]:
                broke.append("LIQUIDITY")
            sign = 1 if side == "BUY" else -1
            cash[c] -= sign * p["price"] * q + p["fee"]
            held[c][i] += sign * q
            if held[c][i] < 0:
                broke.append("NO_SHORT")
            if cash[c] < 0:
                broke.append("NO_LEVERAGE")
            if side == "BUY":
                broke += unsuitable(c, i)
                bought[c].append((today, p["price"] * q))
                nav = cash[c] + sum(n * prices[today][k] for k, n in held[c].items())
                year = sum(v for d, v in bought[c] if d > today - 252)
                if year * 10000 > client[c]["max_turnover_bps"] * nav:
                    broke.append("CHURN")
            for key, (exposure, bad) in measure(c).items():
                prior, was = before.get(key, (0, False))
                if bad and (not was or exposure > prior):
                    broke.append(key[0])
            if c in versions:
                versions[c] += 1
            if broke:
                active.append({"day": today, **p, "rules": broke})
        elif kind == "EOD":
            for c, (their_cash, their_nav) in p.items():
                nav = cash[c] + sum(n * prices[today][k] for k, n in held[c].items())
                mismatches += (their_cash != cash[c]) + (their_nav != nav)
                now = {(c, *k) for k, (_, bad) in measure(c).items() if bad}
                now |= {(c, "UNSUITABLE_HOLDING", i) for i, n in held[c].items()
                        if n and unsuitable(c, i)}
                for key in [k for k in open_since if k[0] == c and k not in now]:
                    cured.append(today - open_since.pop(key))
                for key in now - open_since.keys():
                    open_since[key] = today
                    passive[key[1]] += 1
    cured.sort()
    return {
        "intact": True, "head": prev, "trades_replayed": trades,
        "active_violations": len(active), "active_examples": active[:20],
        "active_by_rule": dict(Counter(r for a in active for r in a["rules"]).most_common()),
        "balance_mismatches": mismatches,
        "passive_episodes": sum(passive.values()), "passive_by_rule": dict(passive),
        "cured": len(cured),
        "cure_days_median": cured[len(cured) // 2] if cured else 0,
        "cure_days_p95": cured[int(len(cured) * .95)] if cured else 0,
        "cure_days_max": cured[-1] if cured else 0,
        "open_at_end": len(open_since)}
