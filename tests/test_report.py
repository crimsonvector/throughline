import csv
import io
import json

import pytest

from throughline.assess import assess, remember
from throughline.cli import main
from throughline.report import as_csv, as_html, write

NS = "eva.ns.cloudflare.com rohin.ns.cloudflare.com"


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


def test_levels(filled):
    level = {d: v.level for d, v in assess(filled, "2026-01-10").verdicts.items()}
    assert level["300003-ledger.com"] == "confirmed"
    assert level["300001-kraken.com"] == "likely"
    assert level["300002-trezor.com"] == level["help-tangem.com"] == "possible"
    assert level["kraken-fans.com"] == "unproven"


def test_an_unknown_word_gets_no_credit_for_style_alone(filled):
    a = assess(filled, "2026-01-10")
    assert a.verdicts["300005-bakery.com"].level == "unproven"
    assert a.verdicts["300004-coinsafe.com"].level == "possible"
    assert a.missing_brands == {"coinsafe": 1}


def test_every_judgement_says_why(filled):
    a = assess(filled, "2026-01-10")
    for v in a.verdicts.values():
        assert bool(v.reasons) or v.level in ("unproven", "confirmed")
    assert any("300003-ledger.com" in r for r in a.verdicts["300001-kraken.com"].reasons)


def test_track_record_ignores_a_names_own_listing(store):
    pair = [("111111-ledger.com", "ledger", "{num6+} {brand}"), ("kraken-help.com", "kraken", "{brand} help")]
    store.add_day("2026-01-01", 1, "x", pair)
    store.add_facts("111111-ledger.com", "MetaMask", {"listed": "yes"})
    assert assess(store, "2026-01-10").record == {"unproven": (2, 1)}


def test_style_record_leaves_out_the_name_being_judged(store):
    names = [(f"{200000 + i}-ledger.com", "ledger", "{num6+} {brand}") for i in range(8)]
    store.add_day("2026-01-01", 1, "x", names)
    for d, *_ in names:
        store.add_facts(d, "MetaMask", {"listed": "yes"})
    a = assess(store, "2026-01-10")
    assert a.styles["{num6+} {brand}"].trusted      # eight names are just enough
    assert a.record == {"unproven": (8, 8)}         # seven others are not


def test_judgements_are_logged_once_and_scored_later(filled):
    a = assess(filled, "2026-01-10")
    assert a.ahead == {}
    remember(filled, a)
    remember(filled, a)
    given = filled.judgements()
    assert set(given["300001-kraken.com"]) == {"likely"} and "300003-ledger.com" not in given
    assert filled.db.execute("SELECT count(*) FROM facts WHERE kind = 'level'").fetchone()[0] == 4
    filled.add_facts("300001-kraken.com", "MetaMask", {"listed": "yes"})
    later = assess(filled, "2099-01-01")
    assert later.ahead == {"likely": (1, 1), "possible": (3, 0)}
    assert "1 of 1 names have been listed since" in as_html(later, filled)


def test_adding_a_suggested_brand_counts_its_names(filled):
    filled.watch(["coinsafe"])
    a = assess(filled, "2026-01-10")
    assert a.verdicts["300004-coinsafe.com"].level == "likely" and not a.missing_brands


def test_report_day_hides_later_names(filled):
    assert "300001-kraken.com" not in assess(filled, "2026-01-05").verdicts


def test_csv_has_only_confirmed_and_likely(filled):
    rows = list(csv.DictReader(io.StringIO(as_csv(assess(filled, "2026-01-10")))))
    assert {r["level"] for r in rows} == {"confirmed", "likely"}
    assert "300002-trezor.com" not in {r["domain"] for r in rows}


def test_page_is_escaped_and_defanged(filled):
    page = as_html(assess(filled, "2026-01-10"), filled)
    assert "300001-kraken[.]com" in page and "300001-kraken.com</td>" not in page
    assert "<Reg>" not in page and "&lt;Reg&gt;" in page
    assert "<a " not in page and "<script" not in page


def test_write_and_show(filled, tmp_path, capsys, monkeypatch):
    paths = write(assess(filled, "2026-01-10"), filled, tmp_path / "site")
    assert sorted(p.name for p in paths) == ["campaigns.json", "index.html", "indicators.csv"]
    assert json.loads((tmp_path / "site/campaigns.json").read_text())["day"] == "2026-01-10"
    monkeypatch.setattr("throughline.cli.Store", lambda path: filled)
    assert main(["show", "300001-kraken[.]com"]) == 0
    shown = capsys.readouterr().out
    assert "likely" in shown and "registrar" in shown
    assert main(["show", "nothing.com"]) == 1
