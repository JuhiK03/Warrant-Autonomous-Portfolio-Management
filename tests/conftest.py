from dataclasses import replace

import pytest

from warrant.domain import Account, Instrument, Mandate
from warrant.kernel import Kernel
from warrant.ledger import Ledger
from warrant.market import Dataset, World

STOCK = Instrument("AAA", "EQUITY", "TECH", 3, 0, True, 3, False, 1, 10_000)
GOV = Instrument("GOV", "GOVT", "SOVEREIGN", 1, 1, False, 0, False, 1, 1_000_000)
RISKY = Instrument("NOTE", "STRUCTURED", "AUTO", 5, 4, False, 5, True, 10, 10_000)
MANDATE = Mandate("C1", "BALANCED", 10_000_000, 3, 5, False, ("TOBACCO",), 4,
                  2000, 3000, 6000, 500, 300, 100_000)


def make_world(events=(), prices=None, **mandate_changes):
    insts = {i.id: i for i in (STOCK, GOV, RISKY)}
    day = prices or {"AAA": 1000, "GOV": 1000, "NOTE": 1000}
    clients = {c: replace(MANDATE, id=c, **mandate_changes) for c in ("C1", "C2")}
    world = World(Dataset(insts, clients, [dict(day) for _ in range(10)], list(events)))
    world.advance()
    return world


@pytest.fixture
def world():
    return make_world()


@pytest.fixture
def kernel(world):
    return Kernel(world)


@pytest.fixture
def ledger():
    return Ledger()


@pytest.fixture
def acct():
    return Account("C1", 10_000_000)
