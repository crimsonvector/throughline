from collections import Counter
from datetime import datetime, timezone

import pytest

from throughline.pipeline import (collect, confirmed, due, look_up, note_listings, read_lists)
from throughline.sources import Paused, ScamList, SourceError


def feed(*names):
    return lambda day: (list(names), "digest")


class FakeLookups:
    def __init__(self, refuse=()):
        self.asked, self.dns_asked, self.refuse = [], [], refuse

    def server_for(self, domain):
        return "" if domain.endswith(".zz") else "rdap." + domain.rsplit(".", 1)[-1]

    def registration(self, domain):
        self.asked.append(domain)
        if self.server_for(domain) in self.refuse:
            raise Paused(self.server_for(domain), 3600, "too many requests (HTTP 429)")
        return "ok", {"registrar": "R", "status": "active"}

    def dns(self, domain):
        self.dns_asked.append(domain)
        return "ok", {"address": "192.0.2.1"}


def test_collect_keeps_brand_names_once(store, brands):
    load = feed("201581-ledger.com", "example.com", "kraken-help.com", "ledger.com")
    assert collect(store, brands, "2026-01-01", {}, load) == 2
    assert collect(store, brands, "2026-01-01", {}, load) == 0
    assert [n["domain"] for n in store.names()] == ["201581-ledger.com", "kraken-help.com"]


def test_a_recent_day_is_read_again_for_late_names(store, brands, monkeypatch):
    clock = ["2026-01-02T05:20:00Z"]
    monkeypatch.setattr("throughline.store.now", lambda: clock[0])
    assert collect(store, brands, "2026-01-01", {}, feed("201581-ledger.com")) == 1
    late = feed("201581-ledger.com", "kraken-help.com")
    assert collect(store, brands, "2026-01-01", {}, late) == 1
    clock[0] = "2026-01-06T05:20:00Z"
    assert collect(store, brands, "2026-01-01", {}, late) == 0
    more = feed("201581-ledger.com", "kraken-help.com", "trezor-help.com")
    assert collect(store, brands, "2026-01-01", {}, more) == 0      # final: not read any more
    assert len(store.names()) == 2


def test_a_learned_style_reveals_unwatched_brands(store, brands):
    scams = [f"{200000 + i}-ledger.com" for i in range(12)]
    lists = {"MetaMask": set(scams)}
    collect(store, brands, "2026-01-01", lists, feed(*scams))
    collect(store, brands, "2026-01-10", lists, feed("5592042-coinsafe.com", "42-coinsafe.com"))
    new = store.names(since="2026-01-10")
    assert [(n["domain"], n["brand"], n["watched"]) for n in new] == [
        ("5592042-coinsafe.com", "coinsafe", 0)]


def test_failed_list_is_reported_and_left_out(store):
    good, bad = (ScamList(n, n, "text", True, 1) for n in ("MetaMask", "CERT Polska"))

    def fetch(url):
        if url == "CERT Polska":
            raise SourceError("host: HTTP 503")
        return b"201581-ledger.com"
    assert set(read_lists(store, (good, bad), fetch)) == {"MetaMask"}
    assert store.last_lists()["CERT Polska"]["outcome"] == "host: HTTP 503"


def test_only_curated_lists_confirm(store, brands):
    collect(store, brands, "2026-01-01", {}, feed("201581-ledger.com", "843628coinbase.com"))
    note_listings(store, {"MetaMask": {"201581-ledger.com"}, "PhishDestroy": {"843628coinbase.com"}})
    assert confirmed(store) == {"201581-ledger.com"}


def test_refusing_registry_is_left_alone_and_its_names_stay_due(store, brands):
    names = [f"{200000 + i}-ledger.top" for i in range(5)] + ["kraken-help.com"]
    collect(store, brands, "2026-01-01", {}, feed(*names))
    first = FakeLookups(refuse={"rdap.top"})
    assert look_up(store, first, workers=1) == Counter(waiting=5, ok=1)
    assert sum(d.endswith(".top") for d in first.asked) == 1
    assert "rdap.top" in store.paused()
    second = FakeLookups()
    look_up(store, second, workers=1)
    assert second.asked == [] and second.dns_asked == []
    assert set(due(store)) >= set(names[:5])


def test_waiting_names_do_not_use_up_the_limit(store, brands):
    collect(store, brands, "2026-01-01", {}, feed("kraken-help.com"))
    collect(store, brands, "2026-01-02", {}, feed("ledger-help.top", "trezor-help.top"))
    look_up(store, FakeLookups(refuse={"rdap.top"}), limit=2, workers=1)
    later = FakeLookups()
    look_up(store, later, limit=1, workers=1)
    assert later.asked == ["kraken-help.com"]


@pytest.mark.parametrize("at, expected", [("2026-01-01T12:00:00Z", False),
                                          ("2026-01-02T01:00:00Z", True)])
def test_names_are_looked_at_again_while_young(store, brands, at, expected):
    collect(store, brands, "2026-01-01", {}, feed("kraken-help.com"))
    store.db.execute("INSERT INTO checks VALUES ('kraken-help.com', 'registration', "
                     "'2026-01-01T06:00:00Z', 'ok')")
    when = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(timezone.utc)
    assert bool(due(store, when)) is expected
