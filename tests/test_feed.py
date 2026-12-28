import csv
import hashlib
import io
import json
import logging
from datetime import datetime, timezone

import pytest

from throughline import feed
from throughline.assess import assess
from throughline.cli import main

DAY = "2026-01-10"
MORNING = datetime(2026, 1, 11, 5, 30, tzinfo=timezone.utc)
EVENING = datetime(2026, 1, 11, 17, 30, tzinfo=timezone.utc)


@pytest.fixture
def written(filled, tmp_path):
    def go(day=DAY, now=MORNING):
        feed.write(assess(filled, day), tmp_path, now)
        return tmp_path
    return go


def stix(folder):
    return json.loads((folder / "stix.json").read_text(encoding="utf-8"))["objects"]


def indicators(folder):
    return {o["name"]: o for o in stix(folder) if o["type"] == "indicator"}


def lookup(folder):
    return list(csv.DictReader(io.StringIO((folder / "crowdstrike.csv").read_text(encoding="utf-8"))))


def test_unproven_names_are_never_sent(written):
    out = written()
    for path in out.rglob("*.*"):
        assert "kraken-fans.com" not in path.read_text(encoding="utf-8")
        assert "300005-bakery.com" not in path.read_text(encoding="utf-8")


def test_the_level_decides_what_a_tool_should_do(written):
    rows = {r["domain"]: r for r in lookup(written())}
    assert (rows["300003-ledger.com"]["level"], rows["300003-ledger.com"]["action"]) == ("confirmed", "block")
    assert (rows["300001-kraken.com"]["level"], rows["300001-kraken.com"]["action"]) == ("likely", "alert")
    assert (rows["help-tangem.com"]["level"], rows["help-tangem.com"]["action"]) == ("possible", "hunt")


def test_lookup_matches_the_name_and_its_subdomains_only(written):
    patterns = {r["pattern"] for r in lookup(written()) if r["domain"] == "300001-kraken.com"}
    assert patterns == {"300001-kraken.com", "*.300001-kraken.com"}


def test_lookup_stays_under_crowdstrikes_limit_and_keeps_the_surest(written, monkeypatch, caplog):
    monkeypatch.setattr(feed, "GLOB_ROWS", 28)      # 13 confirmed names fill 26 rows
    with caplog.at_level(logging.WARNING):
        rows = lookup(written())
    assert len(rows) == 28
    assert {r["level"] for r in rows} == {"confirmed", "likely"}
    assert "3 names left out" in caplog.text


def test_only_confirmed_names_are_in_the_blocking_list(written):
    names = (written() / "block.txt").read_text(encoding="utf-8").split()
    assert "300003-ledger.com" in names
    assert "300001-kraken.com" not in names


def test_names_expire_sooner_when_we_are_less_sure(written):
    names = {r["domain"]: r["expires"] for r in lookup(written())}
    assert names["300003-ledger.com"] == "2026-07-09"
    assert names["300001-kraken.com"] == "2026-04-10"
    assert names["help-tangem.com"] == "2026-02-09"
    later = {r["domain"] for r in lookup(written("2026-02-20"))}
    assert "300001-kraken.com" in later and "help-tangem.com" not in later


def test_stix_says_what_to_match_and_how_sure_we_are(written):
    i = indicators(written())["300001-kraken.com"]
    assert i["pattern"] == "[domain-name:value = '300001-kraken.com']"
    assert (i["pattern_type"], i["spec_version"]) == ("stix", "2.1")
    assert i["confidence"] == feed.CONFIDENCE["likely"]
    assert (i["valid_from"], i["valid_until"]) == ("2026-01-10T00:00:00.000Z", "2026-04-10T00:00:00.000Z")
    assert "level:likely" in i["labels"] and "brand:kraken" in i["labels"]
    assert "same registration batch" in i["description"]


def test_every_stix_reference_points_at_something_in_the_file(written):
    objects = stix(written())
    ids = [o["id"] for o in objects]
    assert len(ids) == len(set(ids))
    for o in objects:
        refs = [v for k, v in o.items() if k.endswith("_ref")] + o.get("object_marking_refs", [])
        assert set(refs) <= set(ids)
    assert any(o["type"] == "campaign" for o in objects)
    assert any(o["type"] == "relationship" and o["relationship_type"] == "indicates" for o in objects)


def test_sentinel_file_has_only_types_it_accepts(written):
    objects = json.loads((written() / "sentinel.json").read_text(encoding="utf-8"))
    assert {o["type"] for o in objects} == {"indicator", "identity"}


def test_an_unchanged_name_keeps_its_modified_time(written):
    first = indicators(written())
    assert indicators(written(now=EVENING)) == first


def test_a_name_that_gets_listed_is_updated_not_duplicated(written, filled):
    before = indicators(written())["300001-kraken.com"]
    filled.add_facts("300001-kraken.com", "MetaMask", {"listed": "yes"})
    after = indicators(written(now=EVENING))["300001-kraken.com"]
    assert after["id"] == before["id"] and after["created"] == before["created"]
    assert after["modified"] == "2026-01-11T17:30:00.000Z" > before["modified"]
    assert after["confidence"] == feed.CONFIDENCE["confirmed"]


def test_a_name_we_no_longer_suspect_is_withdrawn(written, filled):
    written()
    # Without its registration record the name loses its link, and with it any evidence.
    filled.db.execute("DROP TRIGGER facts_no_delete")
    filled.db.execute("DELETE FROM facts WHERE domain = 'help-tangem.com'")
    out = written(now=EVENING)
    gone = indicators(out)["help-tangem.com"]
    assert gone["valid_until"] == gone["modified"] == "2026-01-11T17:30:00.000Z"
    assert "withdrawn" in gone["labels"] and gone["confidence"] == 0
    assert "help-tangem.com" not in {r["domain"] for r in lookup(out)}
    a = {x["value"]: x for x in misp_attributes(out)}["help-tangem.com"]
    assert a["deleted"] is True and a["to_ids"] is False
    next_day = datetime(2026, 1, 12, 5, 30, tzinfo=timezone.utc)
    assert indicators(written(now=next_day))["help-tangem.com"] == gone
    assert "help-tangem.com" not in indicators(written(now=datetime(2026, 3, 2, tzinfo=timezone.utc)))


def test_a_withdrawn_name_can_come_back(written, filled):
    first = indicators(written())["help-tangem.com"]
    filled.db.execute("DROP TRIGGER facts_no_delete")
    filled.db.execute("DELETE FROM facts WHERE domain = 'help-tangem.com'")
    written(now=EVENING)
    filled.add_facts("help-tangem.com", "MetaMask", {"listed": "yes"})
    back = indicators(written(now=datetime(2026, 1, 12, 5, 30, tzinfo=timezone.utc)))["help-tangem.com"]
    assert back["id"] == first["id"] and "withdrawn" not in back["labels"]
    assert back["confidence"] == feed.CONFIDENCE["confirmed"]


def test_a_damaged_previous_file_does_not_stop_the_feed(written, tmp_path):
    (tmp_path / "stix.json").write_text("{", encoding="utf-8")
    assert "300001-kraken.com" in indicators(written())


def misp_attributes(folder):
    for uuid in json.loads((folder / "misp" / "manifest.json").read_text(encoding="utf-8")):
        yield from json.loads((folder / "misp" / f"{uuid}.json").read_text(encoding="utf-8"))["Event"]["Attribute"]


def test_misp_feed_has_an_event_for_each_day(written):
    misp = written() / "misp"
    manifest = json.loads((misp / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(m["date"] for m in manifest.values()) == ["2026-01-01", "2026-01-10"]
    assert {p.stem for p in misp.glob("*-*.json")} == set(manifest)
    for uuid, m in manifest.items():
        event = json.loads((misp / f"{uuid}.json").read_text(encoding="utf-8"))["Event"]
        assert event["uuid"] == uuid
        assert {k: event[k] for k in m} == m
    ids = {a["value"]: a["to_ids"] for a in misp_attributes(misp.parent)}
    assert ids["300003-ledger.com"] and ids["300001-kraken.com"] and not ids["help-tangem.com"]


def test_misp_hashes_point_at_the_right_event(written):
    misp = written() / "misp"
    hashes = dict(line.split(",") for line in (misp / "hashes.csv").read_text(encoding="utf-8").split())
    event = json.loads((misp / f"{hashes[hashlib.md5(b'300001-kraken.com').hexdigest()]}.json")
                       .read_text(encoding="utf-8"))["Event"]
    assert "300001-kraken.com" in {a["value"] for a in event["Attribute"]}


def test_misp_only_refetches_days_that_changed(written, filled, tmp_path):
    def stamps():
        text = (tmp_path / "misp" / "manifest.json").read_text(encoding="utf-8")
        return {m["date"]: int(m["timestamp"]) for m in json.loads(text).values()}
    written()
    before = stamps()
    filled.add_facts("300001-kraken.com", "MetaMask", {"listed": "yes"})
    written(now=EVENING)
    assert stamps()["2026-01-01"] == before["2026-01-01"]
    assert stamps()["2026-01-10"] > before["2026-01-10"]


def test_expired_misp_days_are_removed_and_other_files_left_alone(written):
    misp = written() / "misp"
    (misp / "notes.json").write_text("{}", encoding="utf-8")
    written("2026-09-01", datetime(2026, 9, 2, tzinfo=timezone.utc))
    assert all(a["deleted"] for a in misp_attributes(misp.parent))
    written("2026-10-15", datetime(2026, 10, 16, tzinfo=timezone.utc))
    assert sorted(p.name for p in misp.glob("*.json")) == ["manifest.json", "notes.json"]


def test_a_run_writes_the_feed(filled, tmp_path, monkeypatch):
    monkeypatch.setattr("throughline.cli.Store", lambda path: filled)
    monkeypatch.setattr("throughline.cli.read_lists", lambda s: {"MetaMask": set()})
    monkeypatch.setattr("throughline.cli.note_listings", lambda *a: None)
    monkeypatch.setattr("throughline.cli.collect", lambda *a: None)
    monkeypatch.setattr("throughline.cli.Lookups", lambda: None)
    monkeypatch.setattr("throughline.cli.look_up", lambda *a: {})
    main(["run", "--days", "1", "--out", str(tmp_path / "site")])
    assert (tmp_path / "site" / "feed" / "stix.json").exists()
