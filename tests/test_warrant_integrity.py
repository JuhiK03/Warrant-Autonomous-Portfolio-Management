from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from warrant.domain import Account, Order


def buy(account="C1", instrument="AAA", qty=100):
    return Order(account, instrument, "BUY", qty, "test", "test")


def test_two_outstanding_warrants_cannot_double_allocate_liquidity(kernel, ledger):
    """Firm cap is 1000 units. Two accounts are each warranted 800 before either fills."""
    a, b = Account("C1", 10_000_000), Account("C2", 10_000_000)
    first = kernel.authorize(a, buy("C1", qty=800), resize=False).warrant
    second = kernel.authorize(b, buy("C2", qty=800), resize=False).warrant
    ledger.execute(kernel, a, first)
    with pytest.raises(PermissionError):
        ledger.execute(kernel, b, second)
    assert kernel.volume["AAA"] <= 1000


def test_warrant_cannot_be_replayed(kernel, ledger, acct):
    w = kernel.authorize(acct, buy()).warrant
    ledger.execute(kernel, acct, w)
    with pytest.raises(PermissionError):
        ledger.execute(kernel, acct, w)
    assert acct.holdings["AAA"] == 100


@pytest.mark.parametrize("forge", [
    lambda w: replace(w, price=1),
    lambda w: replace(w, order=replace(w.order, qty=999)),
    lambda w: replace(w, signature="0" * 64)])
def test_altered_warrant_is_rejected(kernel, ledger, acct, forge):
    w = kernel.authorize(acct, buy()).warrant
    with pytest.raises(PermissionError):
        ledger.execute(kernel, acct, forge(w))
    assert acct.cash == 10_000_000 and not acct.holdings


def test_warrant_expires_overnight(kernel, ledger, acct):
    w = kernel.authorize(acct, buy()).warrant
    kernel.world.advance()
    with pytest.raises(PermissionError):
        ledger.execute(kernel, acct, w)


def test_liquidity_cap_holds_under_concurrent_execution(kernel, ledger):
    accounts = [Account("C1", 10_000_000) for _ in range(32)]
    warrants = [kernel.authorize(a, buy(qty=100), resize=False).warrant for a in accounts]

    def fill(pair):
        try:
            ledger.execute(kernel, *pair)
            return 1
        except PermissionError:
            return 0

    with ThreadPoolExecutor(8) as pool:
        filled = sum(pool.map(fill, zip(accounts, warrants)))
    assert filled == 10 and kernel.volume["AAA"] == 1000
