from pathlib import Path

import pytest

from throughline.names import load_brands
from throughline.store import Store

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="session")
def brands():
    return load_brands(ROOT / "config" / "brands.toml")


@pytest.fixture
def store():
    s = Store()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr("requests.sessions.Session.request", refuse)
