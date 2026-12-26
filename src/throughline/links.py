"""Join names that look like the work of one operator, and say why.

Two rules, each tied to something an operator does once for several names:

* batch         same registrar, registered within a minute of each other, or
                within five minutes when the naming style is also the same
* name servers  same Cloudflare pair, with the same naming style within two
                weeks, or at the same registrar within a day

Tried and dropped: sharing a server address. Outside known scam styles only 18%
of names on a known scam's address were scams themselves, against 12% of all
names and 70% of names in the same batch. Most shared addresses are parking pages.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

BATCH_GAP, STYLE_BATCH_GAP = 60, 300                # seconds between neighbours
PAIR_SPAN, STYLE_PAIR_SPAN = 86400, 14 * 86400
_PAIR = re.compile(r"[a-z]+\.ns\.cloudflare\.com [a-z]+\.ns\.cloudflare\.com")


@dataclass(frozen=True)
class Name:
    domain: str
    brand: str
    style: str
    first_seen: str
    watched: bool = True
    registrar: str = ""
    registered_at: str = ""
    nameservers: str = ""
    status: str = ""

    @property
    def when(self) -> float:
        return datetime.fromisoformat(self.registered_at.replace("Z", "+00:00")).timestamp()

    @property
    def cloudflare_pair(self) -> str:
        return self.nameservers if _PAIR.fullmatch(self.nameservers) else ""

    @property
    def suspended(self) -> bool:
        return "hold" in self.status or self.status == "not registered"


@dataclass(frozen=True)
class Link:
    rule: str
    detail: str
    members: tuple[str, ...]


@dataclass
class Campaign:
    id: str
    names: list[Name]
    links: list[Link] = field(default_factory=list)

    @property
    def brands(self) -> list[str]:
        return sorted({n.brand for n in self.names})


def build_names(rows: Iterable, facts: dict[str, dict[str, str]]) -> list[Name]:
    keep = ("registrar", "registered_at", "nameservers", "status")
    return [Name(r["domain"], r["brand"], r["style"], r["first_seen"], bool(r["watched"]),
                 **{k: facts.get(r["domain"], {}).get(k, "") for k in keep}) for r in rows]


def _runs(names: list[Name], gap: float) -> list[list[Name]]:
    """Split time-ordered names wherever neighbours are more than `gap` apart."""
    names = sorted(names, key=lambda n: (n.when, n.domain))
    runs, current = [], names[:1]
    for a, b in zip(names, names[1:]):
        if b.when - a.when <= gap:
            current.append(b)
        else:
            runs.append(current)
            current = [b]
    runs.append(current)
    return [r for r in runs if len(r) > 1]


def batches(names: Iterable[Name]) -> list[Link]:
    return _group(names, "batch",
                  (lambda n: n.registrar, BATCH_GAP),
                  (lambda n: n.registrar and (n.registrar, n.style), STYLE_BATCH_GAP),
                  lambda run: f"{len(run)} names at {run[0].registrar} within "
                              f"{_span(run[-1].when - run[0].when)}")


def shared_pairs(names: Iterable[Name]) -> list[Link]:
    return _group(names, "name servers",
                  (lambda n: n.cloudflare_pair and n.registrar and
                   (n.cloudflare_pair, n.registrar), PAIR_SPAN),
                  (lambda n: n.cloudflare_pair and (n.cloudflare_pair, n.style), STYLE_PAIR_SPAN),
                  lambda run: "same Cloudflare name servers, " + " and ".join(
                      s.split(".")[0] for s in run[0].nameservers.split()))


def _group(names: Iterable[Name], rule: str, near: tuple, same_style: tuple,
           describe) -> list[Link]:
    """Runs under either key. A run contained in another adds nothing and is left out."""
    runs = []
    for key, gap in (near, same_style):
        groups = defaultdict(list)
        for n in names:
            if n.registered_at and (k := key(n)):
                groups[k].append(n)
        runs += [r for g in groups.values() for r in _runs(g, gap) if not _one_owner(r)]
    runs.sort(key=lambda r: (-len(r), r[0].domain))
    kept: list[tuple[set[str], list[Name]]] = []
    for r in runs:
        members = {n.domain for n in r}
        if not any(members <= k for k, _ in kept):
            kept.append((members, r))
    return [Link(rule, describe(r), tuple(n.domain for n in r)) for _, r in kept]


def _one_owner(run: list[Name]) -> bool:
    """The bare brand on many endings: usually the brand itself, or a reseller."""
    return len({n.brand for n in run}) == 1 and all(n.style == "{brand}" for n in run)


def find_links(names: list[Name]) -> list[Link]:
    return batches(names) + shared_pairs(names)


def campaigns(names: list[Name], links: list[Link]) -> list[Campaign]:
    """Names joined by any chain of links. The id follows the earliest name, so it is stable."""
    parent = {n.domain: n.domain for n in names}

    def root(d: str) -> str:
        while parent[d] != d:
            parent[d] = parent[parent[d]]
            d = parent[d]
        return d

    for link in links:
        for d in link.members[1:]:
            parent[root(d)] = root(link.members[0])
    groups, reasons = defaultdict(list), defaultdict(list)
    for n in names:
        groups[root(n.domain)].append(n)
    for link in links:
        reasons[root(link.members[0])].append(link)
    out = []
    for r, g in groups.items():
        if len(g) > 1:
            g.sort(key=lambda n: (n.registered_at or n.first_seen, n.domain))
            out.append(Campaign("T-" + hashlib.sha256(g[0].domain.encode()).hexdigest()[:6],
                                g, reasons[r]))
    return sorted(out, key=lambda c: (-len(c.names), c.id))


def _span(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.0f} seconds"
    if seconds < 5400:
        return f"{seconds / 60:.0f} minutes"
    return f"{seconds / 3600:.0f} hours" if seconds < 172800 else f"{seconds / 86400:.0f} days"
