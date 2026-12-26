"""Everything that comes from the network: the registration feed, scam lists, lookups.

Downloaded text is data. Nothing here opens a suspected site.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import threading
import time
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests

FEED = "https://isc.sans.edu/feeds/domaindata.{day}.json.gz"
RDAP_DIRECTORY = "https://data.iana.org/rdap/dns.json"
DNS = "https://dns.google/resolve"
AGENT = {"User-Agent": "throughline/0.1 (defensive research)"}
MIN_FEED_NAMES = 10_000
MAX_DOWNLOAD = 200_000_000
VALID = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


class SourceError(Exception):
    """A source could not be read. The message never contains the response body."""


@dataclass(frozen=True)
class ScamList:
    name: str
    url: str
    kind: str          # "text" (one per line) or "json" (a list, or `key` inside an object)
    evidence: bool     # curated lists confirm a name; the others are only mentioned
    min_entries: int
    key: str = ""


SCAM_LISTS = (
    ScamList("MetaMask", "https://raw.githubusercontent.com/MetaMask/eth-phishing-detect/main/"
             "src/config.json", "json", True, 50_000, "blacklist"),
    ScamList("CERT Polska", "https://hole.cert.pl/domains/v2/domains.txt", "text", True, 10_000),
    ScamList("PhishDestroy", "https://raw.githubusercontent.com/phishdestroy/destroylist/main/"
             "dns/active_domains.json", "json", False, 10_000),
    ScamList("ScamSniffer", "https://raw.githubusercontent.com/scamsniffer/scam-database/main/"
             "blacklist/domains.json", "json", False, 50_000),
    ScamList("phishunt", "https://phishunt.io/feed.txt", "text", False, 50),
)


def download(url: str, timeout: int = 90) -> bytes:
    host = urlsplit(url).hostname
    error = ""
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=timeout, headers=AGENT)
            if r.status_code == 200:
                if len(r.content) > MAX_DOWNLOAD:
                    raise SourceError(f"{host}: file is implausibly large")
                return r.content
            error = f"HTTP {r.status_code}"
            if r.status_code < 500 and r.status_code != 429:
                break
        except requests.RequestException as e:
            error = type(e).__name__
        time.sleep(2 ** attempt)
    raise SourceError(f"{host}: {error}")


def parse_feed(body: bytes) -> list[str]:
    try:
        if body[:2] == b"\x1f\x8b":
            body = gzip.decompress(body)
        # Each record becomes just its name as it is read: half a million records are large.
        rows = json.loads(body, object_hook=lambda r: str(r.get("domainname") or ""))
        if not isinstance(rows, list):
            raise ValueError("not a list")
        names = [r.strip().lower().strip(".") for r in rows]
    except (OSError, EOFError, zlib.error, ValueError, AttributeError, TypeError) as e:
        raise SourceError(f"registration feed: unreadable ({type(e).__name__})") from None
    names = [n for n in names if VALID.fullmatch(n)]
    if len(names) < MIN_FEED_NAMES:
        raise SourceError(f"registration feed: only {len(names)} names; the day may not be ready")
    return names


def feed_day(day: str) -> tuple[list[str], str]:
    body = download(FEED.format(day=day))
    return parse_feed(body), hashlib.sha256(body).hexdigest()


def parse_list(spec: ScamList, body: bytes) -> set[str]:
    text = body.decode("utf-8", "replace")
    try:
        if spec.kind == "json":
            data = json.loads(text)
            entries = data[spec.key] if spec.key else data
        else:
            entries = text.splitlines()
        found = {_host(str(e)) for e in entries}
    except (ValueError, KeyError, TypeError) as e:
        raise SourceError(f"{spec.name}: unreadable ({type(e).__name__})") from None
    found.discard("")
    if len(found) < spec.min_entries:
        raise SourceError(f"{spec.name}: only {len(found)} entries")
    return found


def _host(entry: str) -> str:
    entry = entry.strip().lower()
    host = re.sub(r"^[a-z]+://", "", entry).split("/")[0].split(":")[0].strip(".")
    host = host.removeprefix("www.")
    return host if VALID.fullmatch(host) else ""


class Paused(Exception):
    """A server refused or asked us to slow down, so it is left alone until `until`."""

    def __init__(self, server: str, seconds: int, reason: str):
        super().__init__(reason)
        self.server, self.seconds, self.reason = server, seconds, reason


class Pace:
    """At most one request per `gap` seconds to each server."""

    def __init__(self, gap: float, sleep=time.sleep, clock=time.monotonic):
        self.gap, self._sleep, self._clock = gap, sleep, clock
        self._next: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, server: str, gap: float | None = None) -> None:
        with self._lock:
            at = max(self._clock(), self._next.get(server, 0.0))
            self._next[server] = at + (self.gap if gap is None else gap)
        self._sleep(max(0.0, at - self._clock()))


class Lookups:
    """Registration records (RDAP) and DNS, both over HTTPS."""

    REFUSED_PAUSE = 7 * 86400
    LIMITED_PAUSE = 6 * 3600
    # Verisign answers for .com and .net and takes far more traffic than the others.
    GAPS = {"rdap.verisign.com": 0.1}

    def __init__(self, directory: dict | None = None, get=None, pace: Pace | None = None):
        self._local = threading.local()
        self._get = get or self._session_get
        self._pace = pace or Pace(1.0)
        self._refused: dict[str, Paused] = {}
        directory = directory or json.loads(download(RDAP_DIRECTORY, 30))
        self.servers = {tld: urls[0] for tlds, urls in directory["services"]
                        for tld in tlds if urls[0].startswith("https://")}

    def _session_get(self, url: str, **kw) -> requests.Response:
        s = getattr(self._local, "s", None)
        if s is None:
            s = self._local.s = requests.Session()
        return s.get(url, timeout=12, headers=AGENT, **kw)

    def server_for(self, domain: str) -> str:
        """The registry host that holds this name, or '' when it has no public one."""
        return urlsplit(self.servers.get(domain.rsplit(".", 1)[-1], "")).hostname or ""

    def registration(self, domain: str) -> tuple[str, dict[str, str]]:
        """('ok' | 'gone' | an error, facts). Raises Paused when told to stop."""
        base, server = self.servers[domain.rsplit(".", 1)[-1]], self.server_for(domain)
        outcome = "error"
        for _ in range(2):
            self._pace.wait(server, self.GAPS.get(server))
            if server in self._refused:         # said no while this one was queueing
                raise self._refused[server]
            try:
                r = self._get(f"{base.rstrip('/')}/domain/{domain}")
                if r.status_code == 200:
                    return "ok", parse_rdap(r.json())
            except (requests.RequestException, ValueError) as e:
                outcome = type(e).__name__
                continue
            if r.status_code == 404:
                return "gone", {}
            if r.status_code == 403:
                raise self._stop(server, self.REFUSED_PAUSE, "refused (HTTP 403)")
            if r.status_code == 429:
                asked = r.headers.get("Retry-After", "")
                raise self._stop(server, int(asked) if asked.isdigit() else self.LIMITED_PAUSE,
                                 "too many requests (HTTP 429)")
            outcome = f"HTTP {r.status_code}"
            if r.status_code < 500:
                break
        return outcome, {}

    def _stop(self, server: str, seconds: int, reason: str) -> Paused:
        self._refused[server] = Paused(server, seconds, reason)
        return self._refused[server]

    def dns(self, domain: str) -> tuple[str, dict[str, str]]:
        facts: dict[str, str] = {}
        for kind, number, name in (("A", 1, "address"), ("NS", 2, "nameservers"), ("MX", 15, "mail")):
            try:
                r = self._get(DNS, params={"name": domain, "type": kind})
                r.raise_for_status()
                answers = r.json().get("Answer") or []
            except (requests.RequestException, ValueError) as e:
                return type(e).__name__, {}
            values = sorted({str(a["data"]).lower().rstrip(".") for a in answers
                             if a.get("type") == number})
            facts[name] = " ".join(v.split()[-1] if kind == "MX" and v.split() else v for v in values)
        return "ok", facts


def parse_rdap(record: dict) -> dict[str, str]:
    """Keep the registrar, dates, name servers and status. Never the registrant."""
    facts = {}
    for entity in record.get("entities") or []:
        if "registrar" in (entity.get("roles") or []):
            card = (entity.get("vcardArray") or [None, []])[1]
            name = next((v[3] for v in card if v and v[0] == "fn" and isinstance(v[3], str)), "")
            if name:
                facts["registrar"] = name.strip()
    for event in record.get("events") or []:
        if event.get("eventAction") == "registration" and event.get("eventDate"):
            when = _utc(event["eventDate"])
            if when:
                facts["registered_at"] = when
    servers = sorted({str(n.get("ldhName", "")).lower().rstrip(".")
                      for n in record.get("nameservers") or []} - {""})
    if servers:
        facts["nameservers"] = " ".join(servers)
    facts["status"] = ", ".join(sorted(str(s).lower() for s in record.get("status") or []))
    return facts


def _utc(text: str) -> str:
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return ""
    when = when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when.astimezone(timezone.utc)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")
