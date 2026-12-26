"""Decide how sure we are about each name, and keep score of past judgements.

confirmed  a curated scam list has it
likely     two kinds of evidence: a scam naming style, and a link to a confirmed name
possible   one of the two
unproven   a brand name and nothing else; counted, never reported as a scam

A name around a word that is not in the brand file gets no credit for its style,
because almost any word fits. A link to a confirmed name still counts.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from .links import Campaign, Link, Name, build_names, campaigns, find_links
from .pipeline import confirmed
from .store import Store
from .styles import SETTLE_DAYS, Style, learn

LEVELS = ("confirmed", "likely", "possible", "unproven")
MIN_UNEXPLAINED = 3


@dataclass
class Verdict:
    name: Name
    level: str
    reasons: list[str]
    lists: dict[str, str] = field(default_factory=dict)


@dataclass
class Assessment:
    day: str
    verdicts: dict[str, Verdict]
    campaigns: list[Campaign]          # contain a confirmed, likely or possible name
    unexplained: list[Campaign]        # linked names with no sign of a scam yet
    styles: dict[str, Style]
    record: dict[str, tuple[int, int]]  # level without lists -> (older names, confirmed by now)
    ahead: dict[str, tuple[int, int]]   # level given before any list -> (names, listed since)
    missing_brands: dict[str, int]      # words in scam names that the brand file lacks


def assess(store: Store, day: str) -> Assessment:
    rows = [r for r in store.names() if r["first_seen"] <= day]
    listed, known = store.listings(), confirmed(store)
    styles = learn(rows, known, day)
    names = build_names(rows, store.latest())
    links = find_links(names)
    partners = _partners(links)
    verdicts = {}
    settled = (date.fromisoformat(day) - timedelta(days=SETTLE_DAYS)).isoformat()
    record: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for n in names:
        reasons = []
        style = styles.get(n.style) if n.watched else None
        if style and style.trusted:
            reasons.append(f"naming style {n.style}: {style.confirmed} of {style.settled} "
                           "older names were confirmed scams")
        seen = [(link, sorted((set(link.members) & known) - {n.domain}))
                for link in partners.get(n.domain, ())]
        reasons += [f"{link.rule}: {link.detail}, with confirmed {_few(others)}"
                    for link, others in seen if others]
        linked = any(others for _, others in seen)
        by_evidence = _level(bool(style and style.trusted), linked)
        if n.first_seen <= settled and n.watched:
            own = style.without(n.domain in known)
            level = _level(own.trusted, linked)
            record[level][0] += 1
            record[level][1] += n.domain in known
        level = "confirmed" if n.domain in known else by_evidence
        verdicts[n.domain] = Verdict(n, level, reasons, listed.get(n.domain, {}))
    groups = campaigns(names, links)
    shown = [c for c in groups if any(verdicts[n.domain].level != "unproven" for n in c.names)]
    other = [c for c in groups if c not in shown and len(c.names) >= MIN_UNEXPLAINED]
    missing = Counter(v.name.brand for v in verdicts.values()
                      if not v.name.watched and v.level != "unproven")
    return Assessment(day, verdicts, shown, other, styles,
                      {k: tuple(record[k]) for k in LEVELS[1:] if k in record},
                      _ahead(store, known, settled),
                      dict(missing.most_common()))


def remember(store: Store, a: Assessment) -> None:
    """Log each judgement made before a curated list had the name, to be scored later."""
    for d, v in a.verdicts.items():
        if v.level in ("likely", "possible"):
            store.add_facts(d, "throughline", {"level": v.level})


def _ahead(store: Store, known: set[str], settled: str) -> dict[str, tuple[int, int]]:
    out = {}
    for level in ("likely", "possible"):
        old = [d for d, given in store.judgements().items() if given.get(level, "9")[:10] <= settled]
        if old:
            out[level] = (len(old), sum(d in known for d in old))
    return out


def _partners(links: list[Link]) -> dict[str, list[Link]]:
    out = defaultdict(list)
    for link in links:
        for d in link.members:
            out[d].append(link)
    return out


def _level(style: bool, linked: bool) -> str:
    return "likely" if style and linked else "possible" if style or linked else "unproven"


def _few(domains: list[str]) -> str:
    return ", ".join(domains[:3]) + (f" and {len(domains) - 3} more" if len(domains) > 3 else "")
