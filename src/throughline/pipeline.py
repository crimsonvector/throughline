"""The daily steps: collect, compare with scam lists, look up registrations."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

from . import names as nm
from .sources import SCAM_LISTS, Lookups, Paused, ScamList, SourceError, download, feed_day, parse_list
from .store import Store
from .styles import learn, style_pattern

log = logging.getLogger("throughline")
RECHECK_AFTER = (1, 3, 7, 14)      # days after first seen: scam names are often suspended early


def pick(domains: Iterable[str], brands: dict[str, nm.Brand]) -> list[tuple[str, str, str]]:
    finder = nm.brand_finder(brands)
    out = {}
    for d in domains:
        r = nm.read(d, brands, finder)
        if r and nm.worth_checking(r, brands):
            out[r.domain] = (r.domain, r.brand, r.style)
    return list(out.values())


def unwatched_brands(domains: Iterable[str], trusted: Iterable[str],
                    brands: dict[str, nm.Brand]) -> list[tuple[str, str, str]]:
    """Names in a trusted scam style around a word the brand file does not have."""
    patterns = [(s, p) for s in trusted if (p := style_pattern(s))]
    out = {}
    for d in domains if patterns else ():
        label, ending = nm.split_domain(d)
        for style, pattern in patterns:
            m = pattern.fullmatch(label)
            if m and m["brand"] not in brands and m["brand"] not in nm.LURES:
                out[f"{label}.{ending}"] = (f"{label}.{ending}", m["brand"], style)
    return list(out.values())


def collect(store: Store, brands: dict[str, nm.Brand], day: str, lists: dict[str, set[str]],
            load: Callable[[str], tuple[list[str], str]] = feed_day) -> int:
    """Read one day of registrations and keep the names worth checking.

    A recent day is read again on every run, because the feed adds to it for some days.
    """
    if store.is_final(day):
        return 0
    domains, digest = load(day)
    new = store.add_day(day, len(domains), digest, pick(domains, brands))
    note_listings(store, lists)
    trusted = [s for s, r in learn(store.names(), confirmed(store), day).items() if r.trusted]
    extra = store.add_unwatched(day, unwatched_brands(domains, trusted, brands))
    log.info("%s: %d registrations, %d new names mention a watched brand, %d fit a scam style "
             "with another word", day, len(domains), new, extra)
    return new


def confirmed(store: Store) -> set[str]:
    curated = {s.name for s in SCAM_LISTS if s.evidence}
    return {d for d, found in store.listings().items() if curated & found.keys()}


def read_lists(store: Store, lists: Iterable[ScamList] = SCAM_LISTS,
               fetch: Callable[[str], bytes] = download) -> dict[str, set[str]]:
    """Download every scam list. One that fails is recorded and left out, never guessed."""
    lists = list(lists)

    def load(spec: ScamList):
        try:
            return parse_list(spec, fetch(spec.url)), "ok"
        except SourceError as e:
            return None, str(e)

    out = {}
    with ThreadPoolExecutor(5) as pool:
        for spec, (entries, outcome) in zip(lists, pool.map(load, lists)):
            store.record_list(spec.name, len(entries or ()), outcome)
            if entries is None:
                log.warning("list skipped: %s", outcome)
            else:
                out[spec.name] = entries
    return out


def note_listings(store: Store, lists: dict[str, set[str]]) -> dict[str, int]:
    """Record which of our names each list has."""
    ours = {n["domain"] for n in store.names()}
    already = store.listings()
    for name, entries in lists.items():
        for d in sorted(ours & entries):
            if name not in already.get(d, {}):
                store.add_facts(d, name, {"listed": "yes"})
    return {name: len(ours & entries) for name, entries in lists.items()}


def due(store: Store, at: datetime | None = None) -> list[str]:
    """Names never looked up, or due another look, newest first."""
    at = at or datetime.now(timezone.utc)
    done = store.checks("registration")
    out = []
    for n in reversed(store.names()):
        check = done.get(n["domain"])
        if check is None:
            out.append(n["domain"])
            continue
        if check["outcome"] in ("unsupported", "gone"):
            continue
        last = datetime.fromisoformat(check["checked_at"].replace("Z", "+00:00"))
        if check["outcome"] != "ok":
            if at - last > timedelta(hours=12):
                out.append(n["domain"])
            continue
        seen = datetime.fromisoformat(n["first_seen"]).replace(tzinfo=timezone.utc)
        if any(last < seen + timedelta(days=d) <= at for d in RECHECK_AFTER):
            out.append(n["domain"])
    return out


def look_up(store: Store, lookups: Lookups, limit: int = 2000, workers: int = 12) -> Counter:
    """Registration and DNS facts for names that are due.

    A registry that refuses, or asks us to wait, is not asked again until its pause
    ends. Its names stay due, and still get their DNS facts now.
    """
    paused = set(store.paused())
    told = set(paused)
    dns_done = store.checks("dns")
    outcomes: Counter = Counter()
    todo = []
    for d in due(store):
        if d in dns_done and lookups.server_for(d) in paused:
            outcomes["waiting"] += 1       # nothing to do until the registry's pause ends
        else:
            todo.append(d)
    if len(todo) > limit:
        log.warning("%d names are due, %d will wait for the next run", len(todo), len(todo) - limit)

    def one(domain: str):
        server = lookups.server_for(domain)
        if not server:
            result = ("unsupported", {})
        elif server in paused:
            result = ("waiting", {})
        else:
            try:
                result = lookups.registration(domain)
            except Paused as p:
                paused.add(server)
                result = ("waiting", {"": p})
        skip_dns = result[0] == "waiting" and domain in dns_done
        return domain, result, None if skip_dns else lookups.dns(domain)

    with ThreadPoolExecutor(workers) as pool:
        for future in as_completed([pool.submit(one, d) for d in todo[:limit]]):
            domain, (outcome, record), dns = future.result()
            if outcome == "waiting":
                if (p := record.get("")) and p.server not in told:
                    told.add(p.server)
                    until = datetime.now(timezone.utc) + timedelta(seconds=p.seconds)
                    store.pause(p.server, until.strftime("%Y-%m-%dT%H:%M:%SZ"), p.reason)
                    log.warning("%s: %s; leaving it alone until %s", p.server, p.reason,
                                until.strftime("%d %b %H:%M UTC"))
            else:
                store.record_check(domain, "registration", outcome)
                if outcome == "gone":
                    record = {"status": "not registered"}
                if record:
                    store.add_facts(domain, "registry", record)
            if dns:
                store.record_check(domain, "dns", dns[0])
                if dns[1]:
                    store.add_facts(domain, "dns", dns[1])
            outcomes[outcome] += 1
    return outcomes
