import json
import sqlite3
from dataclasses import replace

import pytest

from warrant.auditor import audit
from warrant.domain import Account, Order
from warrant.engine import run
from warrant.kernel import Kernel
from warrant.ledger import Ledger, chain
from warrant.market import generate, validate


def test_existing_database_is_preserved_on_reopen(tmp_path):
    path = str(tmp_path / "ledger.db")
    first = run(generate(31, 20, 5), db=path)
    first_head = first.ledger.head
    first_count = first.ledger.db.execute(
        "SELECT count(*) FROM log").fetchone()[0]
    first.ledger.close()

    reopened = Ledger(path)
    reopened_count = reopened.db.execute(
        "SELECT count(*) FROM log").fetchone()[0]
    assert reopened.head == first_head
    assert reopened_count == first_count
    assert audit(reopened.db, reopened.head)["intact"]
    reopened.close()


def test_failed_trade_append_rolls_back_account_volume_and_warrant(kernel, ledger, acct):
    w = kernel.authorize(acct, Order("C1", "AAA", "BUY", 100, "test", "test")).warrant
    ledger.db.execute(
        "CREATE TRIGGER fail_trade BEFORE INSERT ON log "
        "WHEN NEW.kind='TRADE' BEGIN "
        "SELECT RAISE(ABORT, 'forced append failure'); END")
    before_cash = acct.cash

    with pytest.raises(sqlite3.DatabaseError):
        ledger.execute(kernel, acct, w)

    assert acct.cash == before_cash
    assert not acct.holdings
    assert acct.version == 0
    assert kernel.volume == {}
    assert kernel.verify(acct, w)


def test_tampered_warrant_nonce_is_detected_by_independent_audit():
    res = run(generate(32, 30, 5))
    seq, kind, day, text = res.ledger.db.execute(
        "SELECT seq, kind, day, payload FROM log "
        "WHERE kind='TRADE' LIMIT 1").fetchone()
    payload = json.loads(text)
    payload["warrant_nonce"] = "tampered"
    res.ledger.db.execute(
        "UPDATE log SET payload=? WHERE seq=?",
        (json.dumps(payload, sort_keys=True, separators=(",", ":")), seq))

    previous = "0" * 64
    for row_seq, row_kind, row_day, row_text in res.ledger.db.execute(
            "SELECT seq, kind, day, payload FROM log ORDER BY seq").fetchall():
        previous = chain(previous, row_kind, row_day, row_text)
        res.ledger.db.execute(
            "UPDATE log SET hash=? WHERE seq=?", (previous, row_seq))

    report = audit(res.ledger.db)
    assert report["intact"]
    assert "UNAUTHORIZED_WARRANT" in report["active_by_rule"]


@pytest.mark.parametrize("mutation", [
    lambda ds: replace(ds, instruments={
        **ds.instruments,
        "BROKEN": replace(next(iter(ds.instruments.values())),
                          id="BROKEN", lot=0),
    }),
    lambda ds: replace(ds, prices=[
        {iid: (0 if n == 0 else price) for n, (iid, price) in enumerate(ds.prices[0].items())}
        for _ in ds.prices
    ]),
    lambda ds: replace(ds, events=[{"day": 0, "type": "halt",
                                    "instrument": "GHOST", "until": 2}]),
    lambda ds: replace(ds, mandates={
        cid: replace(m, max_risk=0) for cid, m in ds.mandates.items()
    }),
])
def test_malformed_domains_are_rejected(mutation):
    ds = generate(33, 20, 3)
    with pytest.raises(ValueError):
        validate(mutation(ds))


def test_unexpected_agent_order_shapes_are_rejected(kernel, acct):
    assert "MALFORMED" in {
        violation.rule
        for violation in kernel.violations(
            acct, Order("C1", "AAA", "BUY", True, "agent", "unexpected"))
    }
    assert "UNKNOWN_ACCOUNT" in {
        violation.rule
        for violation in kernel.violations(
            Account("UNKNOWN", 10_000_000),
            Order("UNKNOWN", "AAA", "BUY", 100, "agent", "unexpected"))
    }
