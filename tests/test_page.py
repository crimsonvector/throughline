import json
import re

import pytest

from conftest import ROOT
from throughline.assess import assess, remember
from throughline.cli import main
from throughline.page import SHOWN_DAYS, as_data, as_html, write


@pytest.fixture
def page(filled):
    return as_html(assess(filled, "2026-01-10"), filled)


def names(data):
    return {n[0]: n for n in data["names"]}


def test_page_needs_nothing_else(page):
    addresses = set(re.findall(r"https?://[^\s\"'<)]+", page))
    assert addresses == {"http://www.w3.org/2000/svg"}      # a name for a format, never fetched
    assert "default-src 'none'" in page
    assert not re.search(r"/\*[A-Z]+\*/", page)             # every part was filled in
    assert "<a " not in page


def test_page_cannot_be_broken_by_a_registrar(filled):
    evil = "</script><script>alert(1)</script>/*STYLE*/"
    filled.add_facts("300001-kraken.com", "registry", {"registrar": evil})
    html = as_html(assess(filled, "2026-01-10"), filled)
    assert "<script>alert" not in html
    inside = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)[1]
    assert evil in json.loads(inside)["registrars"]


def test_days_have_no_gaps_and_a_missed_day_says_so(filled):
    data = as_data(assess(filled, "2026-01-10"), filled)
    assert (data["days"][0], data["days"][-1], len(data["days"])) == ("2026-01-01", "2026-01-10", 10)
    assert data["read"] == [1000, *[None] * 8, 2000]


def test_every_name_has_its_day_level_and_campaign(filled):
    a = assess(filled, "2026-01-10")
    data = as_data(a, filled)
    rows = names(data)
    domain, brand, day, level, watched, registered, registrar, suspended, lists, why, group = (
        rows["300001-kraken.com"])
    assert (data["brands"][brand], day, level, watched) == ("kraken", 9, 1, 1)
    assert (registered, data["registrars"][registrar]) == ("2026-01-09T10:00:10Z", "<Reg>")
    assert (suspended, lists, why) == (0, {}, a.verdicts[domain].reasons)
    assert group == data["groups"][0][0] == a.campaigns[0].id
    assert rows["kraken-fans.com"][3:] == [3, 1]            # nothing more is known
    assert "300005-bakery.com" not in rows                  # not a watched brand, and no sign of a scam


def test_old_names_stay_only_in_campaigns_that_are_still_active(store):
    ns = "eva.ns.cloudflare.com rohin.ns.cloudflare.com"
    store.add_day("2026-01-01", 10, "x", [(d, "ledger", "{num6+} {brand}") for d in (
        "100001-ledger.com", "100002-ledger.com", "100003-ledger.com")])
    store.add_day("2026-06-01", 10, "y", [("100004-ledger.com", "ledger", "{num6+} {brand}")])
    for d, minute in (("100001-ledger.com", 1), ("100004-ledger.com", 2)):
        store.add_facts(d, "registry", {"nameservers": ns, "registrar": "R",
                                        "registered_at": f"2026-01-01T10:0{minute}:00Z"})
    store.add_facts("100001-ledger.com", "MetaMask", {"listed": "yes"})
    data = as_data(assess(store, "2026-06-01"), store)
    assert len(data["days"]) == SHOWN_DAYS and data["days"][-1] == "2026-06-01"
    assert {d: n[2] for d, n in names(data).items()} == {
        "100001-ledger.com": -62, "100004-ledger.com": SHOWN_DAYS - 1}


def test_the_feed_table_counts_what_the_feed_sends(filled):
    data = as_data(assess(filled, "2026-01-10"), filled)
    assert data["feed"] == {"confirmed": [13, 180], "likely": [1, 90], "possible": [3, 30]}


def test_real_accuracy_appears_once_names_were_judged_early(filled):
    a = assess(filled, "2026-01-10")
    assert as_data(a, filled)["ahead"] == []
    remember(filled, a)
    filled.add_facts("300001-kraken.com", "MetaMask", {"listed": "yes"})
    data = as_data(assess(filled, "2099-01-01"), filled)
    assert data["ahead"] == [["likely", 1, 1], ["possible", 3, 0]]


def test_endings_without_registration_records_are_named(store):
    store.add_day("2026-01-10", 10, "x", [(d, "ledger", "{num6+} {brand}") for d in (
        "100001-ledger.shop", "100002-ledger.shop", "100003-ledger.shop",       # one of three answered
        "100004-ledger.asia",                                                   # none
        "100005-ledger.top", "100006-ledger.top",                               # half: the registry works
        "100007-ledger.live")])                                                 # no longer registered
    for d in ("100003-ledger.shop", "100006-ledger.top"):
        store.add_facts(d, "registry", {"registered_at": "2026-01-09T10:00:00Z"})
    store.add_facts("100007-ledger.live", "registry", {"status": "not registered"})
    data = as_data(assess(store, "2026-01-10"), store)
    assert data["undated"] == [["shop", 2, 3], ["asia", 1, 1]]


def test_sources_show_failures_and_waits(filled):
    filled.record_list("MetaMask", 5, "ok")
    filled.record_list("CERT Polska", 0, "host: HTTP 503")
    filled.pause("rdap.example", "2099-01-01T00:00:00Z", "too many requests")
    data = as_data(assess(filled, "2026-01-10"), filled)
    assert data["sources"][:2] == [["MetaMask", True, 13, "5 entries"],
                                   ["CERT Polska", True, 0, "failed: host: HTTP 503"]]
    assert ["PhishDestroy", False, 0, "never read"] in data["sources"]
    assert data["paused"] == [["rdap.example", "too many requests", "2099-01-01 00:00"]]


def test_a_list_read_twice_knows_what_it_held_from_the_start(store):
    with store.db:
        store.db.executemany("INSERT INTO lists VALUES (?, ?, 1, ?)", [
            ("MetaMask", "2026-01-01T05:00:00Z", "ok"), ("MetaMask", "2026-01-01T17:00:00Z", "down"),
            ("MetaMask", "2026-01-02T05:00:00Z", "ok"), ("CERT Polska", "2026-01-01T05:00:00Z", "ok")])
    assert store.second_reads() == {"MetaMask": "2026-01-02T05:00:00Z"}


def test_write_replaces_the_page(filled, tmp_path):
    path = write(assess(filled, "2026-01-10"), filled, tmp_path)
    assert path == tmp_path / "index.html" and [p.name for p in tmp_path.iterdir()] == ["index.html"]
    assert path.read_bytes().startswith(b"<!DOCTYPE html>") and b"\r" not in path.read_bytes()


def test_learned_styles_are_listed(filled):
    data = as_data(assess(filled, "2026-01-10"), filled)
    assert data["styles"] == [["{num6+} {brand}", 12, 12]]


def test_a_run_writes_the_page_beside_the_data(filled, tmp_path, monkeypatch):
    for name, stand_in in {"Store": lambda path: filled, "read_lists": lambda store: {"MetaMask": set()},
                           "collect": lambda *a: None, "note_listings": lambda *a: None,
                           "Lookups": lambda: None, "look_up": lambda *a: {}}.items():
        monkeypatch.setattr(f"throughline.cli.{name}", stand_in)
    assert main(["run", "--brands", str(ROOT / "config" / "brands.toml"), "--out", str(tmp_path)]) == 1
    # 1 because the newest day here is long past, which a run reports after writing everything
    assert {p.name for p in tmp_path.iterdir()} == {"index.html", "campaigns.json", "indicators.csv", "feed"}
