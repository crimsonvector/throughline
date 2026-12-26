import sqlite3

import pytest


def test_facts_cannot_be_changed_or_deleted(store):
    store.add_facts("a.com", "registry", {"registrar": "X"})
    for sql in ("UPDATE facts SET value = 'Y'", "DELETE FROM facts"):
        with pytest.raises(sqlite3.IntegrityError):
            store.db.execute(sql)


def test_only_changes_are_added_and_history_stays(store):
    assert store.add_facts("a.com", "registry", {"status": "active"}) == 1
    assert store.add_facts("a.com", "registry", {"status": "active"}) == 0
    assert store.add_facts("a.com", "registry", {"status": "client hold"}) == 1
    assert store.latest()["a.com"]["status"] == "client hold"
    assert store.db.execute("SELECT count(*) FROM facts").fetchone()[0] == 2


def test_listing_keeps_its_first_date(store):
    store.add_facts("a.com", "MetaMask", {"listed": "yes"}, "2026-01-01T00:00:00Z")
    store.add_facts("a.com", "MetaMask", {"listed": "yes"}, "2026-02-01T00:00:00Z")
    assert store.listings()["a.com"] == {"MetaMask": "2026-01-01T00:00:00Z"}


def test_pause_ends(store):
    store.pause("rdap.example", "2026-01-02T00:00:00Z", "HTTP 429")
    assert "rdap.example" in store.paused("2026-01-01T00:00:00Z")
    assert not store.paused("2026-01-03T00:00:00Z")
