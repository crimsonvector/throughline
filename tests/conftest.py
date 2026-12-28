from pathlib import Path

import pytest

from throughline.names import load_brands
from throughline.store import Store

ROOT = Path(__file__).parents[1]
NS = "eva.ns.cloudflare.com rohin.ns.cloudflare.com"


@pytest.fixture(scope="session")
def brands():
    return load_brands(ROOT / "config" / "brands.toml")


@pytest.fixture
def store():
    s = Store()
    yield s
    s.close()


@pytest.fixture
def filled(store):
    """Twelve old confirmed scams, then a new day with one name of each kind."""
    old = [(f"{200000 + i}-ledger.com", "ledger", "{num6+} {brand}") for i in range(12)]
    new = [("300001-kraken.com", "kraken", "{num6+} {brand}"),      # style and link
           ("300002-trezor.com", "trezor", "{num6+} {brand}"),      # style only
           ("help-tangem.com", "tangem", "help {brand}"),           # link only
           ("kraken-fans.com", "kraken", "{brand} {word}"),         # neither
           ("300003-ledger.com", "ledger", "{num6+} {brand}")]      # listed
    store.add_day("2026-01-01", 1000, "x", old)
    store.add_day("2026-01-10", 2000, "y", new)
    store.add_unwatched("2026-01-10", [("300004-coinsafe.com", "coinsafe", "{num6+} {brand}"),
                                       ("300005-bakery.com", "bakery", "{num6+} {brand}")])
    for d, *_ in old + new[-1:]:
        store.add_facts(d, "MetaMask", {"listed": "yes"})
    for i, d in enumerate(("300003-ledger.com", "300001-kraken.com", "help-tangem.com",
                           "300004-coinsafe.com")):
        store.add_facts(d, "registry", {"registrar": "<Reg>", "nameservers": NS,
                                        "registered_at": f"2026-01-09T10:00:{i * 10:02}Z"})
    return store


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr("requests.sessions.Session.request", refuse)
