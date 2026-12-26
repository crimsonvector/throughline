import gzip
import json

import pytest

from throughline.sources import (Lookups, Pace, Paused, ScamList, SourceError, parse_feed,
                                 parse_list, parse_rdap)

DIRECTORY = {"services": [[["com"], ["https://rdap.example/com/v1/"]], [["zz"], ["http://plain/"]]]}


class Reply:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        assert self.status_code < 400


def lookups(*replies):
    asked, queue = [], list(replies)

    def get(url, **kw):
        asked.append(url)
        return queue.pop(0)
    return Lookups(DIRECTORY, get, Pace(0)), asked


def test_feed_is_read_and_a_short_one_refused():
    rows = [{"domainname": f"N{i}.Example.com"} for i in range(10_000)] + [{"domainname": "<b>"}]
    names = parse_feed(gzip.compress(json.dumps(rows).encode()))
    assert len(names) == 10_000 and names[0] == "n0.example.com"
    for bad in (b"[]", b"<html>", b'{"a": 1}', b"\x1f\x8bjunk"):
        with pytest.raises(SourceError):
            parse_feed(bad)


def test_lists_are_reduced_to_hosts():
    text = ScamList("t", "", "text", True, 2)
    assert parse_list(text, b"https://www.a.com/x\nb.com:8080\n# note\n\n") == {"a.com", "b.com"}
    keyed = ScamList("j", "", "json", True, 1, "blacklist")
    assert parse_list(keyed, b'{"blacklist": ["a.com"], "whitelist": ["ok.com"]}') == {"a.com"}
    with pytest.raises(SourceError):
        parse_list(text, b"a.com")
    with pytest.raises(SourceError):
        parse_list(keyed, b'{"other": []}')


def test_registration_keeps_no_personal_details():
    record = {"entities": [
        {"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Reg Inc"]]]},
        {"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Jane Person"],
                                                            ["email", {}, "text", "jane@example.com"]]]}],
        "events": [{"eventAction": "registration", "eventDate": "2026-01-01T02:00:00+02:00"}],
        "nameservers": [{"ldhName": "B.NS.com"}, {"ldhName": "a.ns.com"}], "status": ["client hold"]}
    facts = parse_rdap(record)
    assert facts == {"registrar": "Reg Inc", "registered_at": "2026-01-01T00:00:00Z",
                     "nameservers": "a.ns.com b.ns.com", "status": "client hold"}


def test_missing_name_is_gone():
    assert lookups(Reply(404))[0].registration("a.com") == ("gone", {})


@pytest.mark.parametrize("reply, seconds", [
    (Reply(429, headers={"Retry-After": "58693"}), 58693),
    (Reply(429), Lookups.LIMITED_PAUSE), (Reply(403), Lookups.REFUSED_PAUSE)])
def test_a_refusal_is_not_retried(reply, seconds):
    look, asked = lookups(reply)
    with pytest.raises(Paused) as e:
        look.registration("a.com")
    assert e.value.seconds == seconds and len(asked) == 1


def test_queued_lookups_stop_after_a_refusal():
    look, asked = lookups(Reply(403), Reply(200))
    for name in ("a.com", "b.com"):
        with pytest.raises(Paused):
            look.registration(name)
    assert len(asked) == 1


def test_unsupported_ending_has_no_server():
    assert lookups()[0].server_for("a.zz") == ""
    assert lookups()[0].server_for("a.com") == "rdap.example"


def test_requests_to_one_server_are_spaced():
    slept, clock = [], [0.0]
    pace = Pace(1.0, slept.append, lambda: clock[0])
    for _ in range(3):
        pace.wait("a")
    pace.wait("b")
    assert slept == [0.0, 1.0, 2.0, 0.0]
