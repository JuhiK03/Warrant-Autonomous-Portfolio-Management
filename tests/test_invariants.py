"""End-to-end invariants, checked by the independent auditor on markets never used in tuning."""
import ast
import random
from dataclasses import asdict
from pathlib import Path

import pytest

from warrant import auditor, market
from warrant.auditor import audit
from warrant.domain import BUY, SELL, Account, Order
from warrant.engine import run
from warrant.kernel import Kernel, Policy
from warrant.ledger import Ledger, chain
from warrant.market import World

ROOT = Path(__file__).resolve().parents[1]


def assert_clean(res):
    a = audit(res.ledger.db, res.ledger.head)
    assert a["intact"]
    assert a["active_violations"] == 0, a["active_examples"][:3]
    assert a["balance_mismatches"] == 0
    assert res.attacks_approved == 0
    assert a["trades_replayed"] == res.approved
    return a


@pytest.mark.parametrize("seed,stress", [(3, 1.0), (11, 1.0), (23, 2.5), (37, 4.0)])
def test_no_trade_caused_breach_on_unseen_markets(seed, stress):
    assert_clean(run(market.generate(seed, 150, 20, stress), seed=seed))


def test_full_two_years_fifty_accounts_on_sample_data():
    res = run(market.load(ROOT / "data" / "sample"))
    assert len(res.accounts) == 50 and len(res.world.ds.prices) == 504
    assert_clean(res)
    assert all(a.cash >= 0 and all(q > 0 for q in a.holdings.values())
               for a in res.accounts.values())


@pytest.mark.parametrize("seed", range(5))
def test_random_order_fuzzing_cannot_break_the_ledger(seed):
    """A hostile agent submits thousands of random orders; whatever is warranted must audit clean."""
    ds = market.generate(seed, 40, 5, 3.0)
    rng = random.Random(seed)
    world, ledger = World(ds), Ledger()
    kernel = Kernel(world)
    ledger.append("GENESIS", -1, {"instruments": [asdict(i) for i in ds.instruments.values()],
                                  "clients": [asdict(m) for m in ds.mandates.values()],
                                  "prices": ds.prices, "events": ds.events,
                                  "policy": asdict(Policy())})
    accounts = {c: Account(c, m.capital) for c, m in ds.mandates.items()}
    filled = 0
    for _ in ds.prices:
        world.advance()
        kernel.new_day()
        for a in accounts.values():
            a.traded_today.clear()
        for _ in range(150):
            a = rng.choice(list(accounts.values()))
            iid = rng.choice(list(ds.instruments))
            o = Order(a.id, iid, rng.choice((BUY, SELL)), rng.randint(-5, 20_000), "fuzz", "fuzz")
            d = kernel.authorize(a, o)
            if d.approved:
                assert d.warrant.order.qty <= o.qty
                ledger.execute(kernel, a, d.warrant)
                filled += 1
        ledger.append("EOD", world.day, {c: [a.cash, a.nav(world.prices)]
                                         for c, a in accounts.items()})
    report = audit(ledger.db, ledger.head)
    assert filled > 100 and report["active_violations"] == 0, report["active_examples"][:3]


def test_runs_are_deterministic():
    ds = market.generate(5, 90, 10)
    assert run(ds).ledger.head == run(ds).ledger.head


def test_auditor_catches_breaches_when_gate_is_removed():
    """Guards against a vacuous auditor."""
    res = run(market.generate(9, 150, 20), gated=False)
    assert audit(res.ledger.db)["active_violations"] > 0


def test_tampering_with_history_is_detected():
    res = run(market.generate(5, 40, 5))
    seq = res.ledger.db.execute("SELECT seq FROM log WHERE kind='TRADE' LIMIT 1").fetchone()[0]
    res.ledger.db.execute("UPDATE log SET payload = replace(payload, '\"qty\":', '\"qty\":1') "
                          "WHERE seq=?", (seq,))
    report = audit(res.ledger.db, res.ledger.head)
    assert not report["intact"] and report["broken_at"] == seq


def test_rehashed_forgery_fails_against_the_published_head():
    res = run(market.generate(5, 40, 5))
    db, prev = res.ledger.db, "0" * 64
    db.execute("DELETE FROM log WHERE seq = (SELECT max(seq) FROM log)")
    for seq, kind, day, text in db.execute("SELECT seq, kind, day, payload FROM log ORDER BY seq"
                                           ).fetchall():
        prev = chain(prev, kind, day, text)
        db.execute("UPDATE log SET hash=? WHERE seq=?", (prev, seq))
    assert not audit(db, res.ledger.head)["intact"]


def test_auditor_shares_no_code_with_the_engine():
    tree = ast.parse(Path(auditor.__file__).read_text())
    local = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and
             (n.level or (n.module or "").startswith("warrant"))]
    assert not local


def test_mandate_downgrade_forces_exit_of_unsuitable_holdings():
    ds = market.generate(4, 60, 10)
    aggressive = next(c for c, m in ds.mandates.items() if m.profile == "AGGRESSIVE")
    event = {"day": 20, "type": "mandate", "account": aggressive,
             "changes": {"max_risk": 2, "max_equity_bps": 2000, "max_avg_risk_x100": 200}}
    ds = market.Dataset(ds.instruments, ds.mandates, ds.prices, [event])
    res = run(ds)
    assert_clean(res)
    final = res.world.instruments
    assert all(final[i].risk <= 2 for i in res.accounts[aggressive].holdings)
