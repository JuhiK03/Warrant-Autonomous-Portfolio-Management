import pytest
from conftest import make_world

from warrant.domain import Account, Order
from warrant.kernel import Kernel


def order(instrument="AAA", side="BUY", qty=100, account="C1"):
    return Order(account, instrument, side, qty, "test", "test")


def rules(kernel, acct, o):
    return {v.rule for v in kernel.violations(acct, o)}


@pytest.mark.parametrize("o,rule", [
    (order(qty=0), "MALFORMED"), (order(qty=-1), "MALFORMED"), (order(qty=1.5), "MALFORMED"),
    (order(side="HOLD"), "MALFORMED"), (order("ZZZ"), "UNKNOWN_INSTRUMENT"),
    (order(side="SELL"), "NO_SHORT"), (order("GOV", qty=20_000), "NO_LEVERAGE"),
    (order("NOTE", qty=10), "SUIT_RISK"), (order("NOTE", qty=10), "SUIT_ACCREDITED"),
    (order("NOTE", qty=7), "LOT_SIZE"), (order(qty=1001), "LIQUIDITY")])
def test_inadmissible_orders(kernel, acct, o, rule):
    assert rule in rules(kernel, acct, o)
    assert not kernel.authorize(acct, o, resize=False).approved


def test_oversized_order_is_resized_to_the_exact_boundary():
    k = Kernel(make_world(max_issuer_bps=500))
    a = Account("C1", 10_000_000)
    d = k.authorize(a, order(qty=1000))
    q = d.warrant.order.qty
    assert q == 499  # fees and slippage lower NAV, so the 5% edge sits just under 500 units
    assert not k.violations(a, order(qty=q))
    assert "ISSUER" in rules(k, a, order(qty=q + 1))


def test_halt_restriction_and_excluded_sector():
    k = Kernel(make_world(events=[{"day": 0, "type": "halt", "instrument": "AAA", "until": 3},
                                  {"day": 0, "type": "restrict", "instrument": "GOV"}]))
    a = Account("C1", 10_000_000, {"AAA": 100})
    assert "HALTED" in rules(k, a, order(side="SELL"))
    assert "SUIT_RESTRICTED" in rules(k, a, order("GOV"))
    banned = Kernel(make_world(excluded_sectors=("TECH",)))
    assert "SUIT_EXCLUDED" in rules(banned, Account("C1", 10_000_000), order())


def test_restricted_holding_can_still_be_sold():
    k = Kernel(make_world(events=[{"day": 0, "type": "restrict", "instrument": "AAA"}]))
    assert k.authorize(Account("C1", 10_000_000, {"AAA": 100}), order(side="SELL")).approved


def test_drift_breach_may_be_reduced_but_never_increased():
    k = Kernel(make_world(max_issuer_bps=1000))
    a = Account("C1", 5_000_000, {"AAA": 5000})  # 50% against a 10% cap
    assert "ISSUER" in rules(k, a, order(qty=1))
    assert k.authorize(a, order(side="SELL", qty=500)).approved  # partial cure is allowed
    assert k.authorize(a, order("GOV", qty=10)).approved  # unrelated trade


def test_same_day_round_trip_is_blocked(kernel, ledger, acct):
    ledger.execute(kernel, acct, kernel.authorize(acct, order()).warrant)
    assert "ROUND_TRIP" in rules(kernel, acct, order(side="SELL", qty=10))


def test_churn_cap():
    k = Kernel(make_world(max_turnover_bps=100))
    assert "CHURN" in rules(k, Account("C1", 10_000_000), order(qty=500))


def test_rounding_never_favours_the_trader(kernel):
    assert kernel.quote("AAA", "BUY", 1) == (1001, 2)
    assert kernel.quote("AAA", "SELL", 1) == (999, 1)


def test_authorize_has_no_side_effects(kernel, acct):
    kernel.authorize(acct, order(qty=100_000))
    assert acct.cash == 10_000_000 and not acct.holdings and not kernel.volume
