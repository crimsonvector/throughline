from datetime import datetime, timedelta, timezone

from throughline.links import Name, batches, campaigns, find_links, shared_pairs

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
CF = "eva.ns.cloudflare.com rohin.ns.cloudflare.com"


def name(domain, seconds, brand="ledger", style="{num6+} {brand}", registrar="R", ns=""):
    at = (T0 + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return Name(domain, brand, style, "2026-01-01", True, registrar, at, ns)


def test_batch_within_a_minute_joins_any_style():
    got = batches([name("a.com", 0), name("b.com", 59, "kraken", "{brand} help"), name("c.com", 200)])
    assert {frozenset(x.members) for x in got} >= {frozenset({"a.com", "b.com"})}


def test_slower_batch_needs_the_same_style():
    assert batches([name("a.com", 0), name("b.com", 280)])
    assert not batches([name("a.com", 0), name("b.com", 280, style="{brand} help")])
    assert not batches([name("a.com", 0), name("b.com", 301)])


def test_other_registrar_is_not_a_batch():
    assert not batches([name("a.com", 0), name("b.com", 1, registrar="S")])


def test_unknown_registrar_or_time_never_links():
    blank = [Name(d, "ledger", "{num6+} {brand}", "2026-01-01") for d in ("a.com", "b.com")]
    assert find_links(blank) == []


def test_brand_on_many_endings_is_left_alone():
    own = [name(f"bingx.{e}", i, "bingx", "{brand}") for i, e in enumerate(("guru", "rocks", "run"))]
    assert find_links(own) == []


def test_cloudflare_pair_links_but_ordinary_name_servers_do_not():
    day = 86400
    assert shared_pairs([name("a.com", 0, ns=CF), name("b.com", 5 * day, registrar="S", ns=CF)])
    assert not shared_pairs([name("a.com", 0, ns=CF), name("b.com", 15 * day, ns=CF)])
    plain = "ns1.host.com ns2.host.com"
    assert not shared_pairs([name("a.com", 0, ns=plain), name("b.com", 9, ns=plain)])


def test_chain_of_links_is_one_campaign_with_a_stable_id():
    a, b, c = name("a.com", 0, ns=CF), name("b.com", 30), name("c.com", 90000, ns=CF)
    first = campaigns([a, b], find_links([a, b]))
    both = campaigns([a, b, c], find_links([a, b, c]))
    assert [n.domain for n in both[0].names] == ["a.com", "b.com", "c.com"]
    assert both[0].id == first[0].id
