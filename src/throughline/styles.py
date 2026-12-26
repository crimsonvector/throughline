"""Learn which naming styles belong to scams, from what later happened to older names.

A style earns trust only from names old enough for the scam lists to have caught
up, and only when the pessimistic end of its record is still convincing.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from math import sqrt

SETTLE_DAYS = 7        # how long lists get to catch up before a name counts
MIN_SETTLED = 8        # fewer older names than this proves nothing
TRUSTED = 0.40         # lower bound of the confirmed share


@dataclass(frozen=True)
class Style:
    style: str
    settled: int       # older names in this style
    confirmed: int     # how many of those a curated list confirmed
    brands: int

    @property
    def share(self) -> float:
        return self.confirmed / self.settled if self.settled else 0.0

    @property
    def floor(self) -> float:
        """Lower end of the 95% Wilson interval for the confirmed share."""
        n, z = self.settled, 1.96
        if not n:
            return 0.0
        p = self.share
        return max(0.0, (p + z * z / (2 * n) - z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)))
                   / (1 + z * z / n))

    def without(self, confirmed: bool) -> Style:
        """The record with one of its own names left out."""
        return Style(self.style, self.settled - 1, self.confirmed - confirmed, self.brands)

    @property
    def trusted(self) -> bool:
        return self.settled >= MIN_SETTLED and self.floor >= TRUSTED


def learn(names: Iterable, confirmed: set[str], as_of: str,
          settle_days: int = SETTLE_DAYS) -> dict[str, Style]:
    """The record of every style, using names first seen `settle_days` before `as_of`."""
    cutoff = (date.fromisoformat(as_of) - timedelta(days=settle_days)).isoformat()
    groups = defaultdict(list)
    for n in names:
        if n["first_seen"] <= cutoff and n["watched"]:
            groups[n["style"]].append(n)
    return {s: Style(s, len(g), sum(n["domain"] in confirmed for n in g),
                     len({n["brand"] for n in g})) for s, g in groups.items()}


_SLOTS = {"{num6+}": r"\d{6,}", "{num4-5}": r"\d{4,5}", "{num}": r"\d{1,3}",
          "{year}": r"(?:19|20)\d\d", "{brand}": r"(?P<brand>[a-z]{4,20})"}


def style_pattern(style: str) -> re.Pattern | None:
    """Match the style with *any* word in the brand's place, to find brands nobody watches yet.

    Only for styles with a number beside the brand: with other styles any two
    words would match.
    """
    slots = style.split()
    if "{word}" in slots or not any(s in ("{num6+}", "{num4-5}") for s in slots):
        return None
    return re.compile("-?".join(_SLOTS.get(s, re.escape(s)) for s in slots))
