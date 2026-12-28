"""Read a domain name the way an analyst does: which brand, which lure, which style.

A *style* is the name with its variable parts replaced, so that
``201581-ledger.com`` and ``843628coinbase.com`` both become ``{num6+} {brand}``.
Names made by one kit or one person tend to share a style across brands.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

LURES = frozenset("""
account accounts airdrop alert alerts app approve assist auth authorize bonus call care case
cancel center centre chat claim cloud confirm connect contact customer dashboard desk device
dispute download fraud gift giveaway guard help helpcenter helpdesk hub id identity install
invoice key kyc live lock login logon mail manage member message my notice notify official online
page passkey pay payment portal pro promo protect protection recover recovery refund register
release reset resolve restore review reward rewards safe safety secure secured security service
services session signin signon sso staff start status support suspend sync team ticket tracking
transfer unlock update upgrade user validate validation vault verification verify wallet web
webmail withdraw
""".split())
# Pieces of an address inside a name: "accounts.com-google-x7.com" reads like the real site.
ENDINGS = frozenset("com net org www".split())
SECOND_LEVEL = frozenset("ac co com edu gov net org".split())      # as in co.uk, com.au
MAX_LABEL = 63
_PIECES = re.compile(r"[a-z]+|\d+")
YEAR = re.compile(r"(?:19|20)\d\d")


@dataclass(frozen=True)
class Brand:
    name: str                   # one word, as compared with pieces of a name
    sites: tuple[str, ...]
    common: bool = False
    written: str = ""           # as in the brand file, perhaps with a hyphen: "q-ctrl"


@dataclass(frozen=True)
class Reading:
    domain: str
    brand: str
    style: str
    lures: tuple[str, ...]
    spelling: str               # as found in the name: "coinspo" for the brand "coinspot"


def load_brands(path: str | Path) -> dict[str, Brand]:
    """Every spelling to look for, misspellings included, with the brand it stands for."""
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    out = {}
    for written, v in raw.items():
        name, sites = written.replace("-", ""), tuple(v["sites"])
        out[name] = Brand(name, sites, bool(v.get("common")), written)
        out |= {wrong: Brand(name, sites, written=wrong) for wrong in v.get("misspelled", ())}
    return out


def split_domain(domain: str) -> tuple[str, str]:
    """The registered label and the ending ("com", "co.uk"); subdomains are ignored."""
    parts = domain.strip().lower().strip(".").split(".")
    size = 2 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL else 1
    return (parts[-size - 1], ".".join(parts[-size:])) if len(parts) > size else ("", "")


@lru_cache(maxsize=200_000)
def _segment(piece: str, brand: str) -> tuple[str, ...] | None:
    """Split run-together text into lure words around one brand, or None."""
    at = piece.find(brand)
    if at < 0:
        return None
    before, after = _lure_words(piece[:at]), _lure_words(piece[at + len(brand):])
    return None if before is None or after is None else (*before, "{brand}", *after)


def _lure_words(text: str) -> tuple[str, ...] | None:
    if not text:
        return ()
    for end in range(len(text), 1, -1):
        if text[:end] in LURES:
            rest = _lure_words(text[end:])
            if rest is not None:
                return (text[:end], *rest)
    return None


def number_slot(digits: str) -> str:
    if YEAR.fullmatch(digits):
        return "{year}"
    return "{num6+}" if len(digits) >= 6 else "{num4-5}" if len(digits) >= 4 else "{num}"


def read(domain: str, brands: dict[str, Brand], finder: re.Pattern | None = None) -> Reading | None:
    """The brand and style of a name, or None when no brand stands out in it."""
    label, ending = split_domain(domain)
    if not label or len(label) > MAX_LABEL or label.startswith("xn--"):
        return None
    if finder is not None and not finder.search(label):
        return None
    pieces = _pieces(_close_brands(label, brands), brands)
    best: tuple[str, list[str]] | None = None
    for i, piece in enumerate(pieces):
        if not piece.isalpha():
            continue
        for brand in (piece,) if piece in brands else (b for b in brands if b in piece):
            segment = ("{brand}",) if piece == brand else _segment(piece, brand)
            if segment and (best is None or len(brand) > len(best[0])):
                best = (brand, [*map(_slot, pieces[:i]), *segment, *map(_slot, pieces[i + 1:])])
    if best is None:
        return None
    spelling, slots = best
    if any(f"{label}.{ending}" == site or site.endswith(f".{label}.{ending}")
           for site in brands[spelling].sites):
        return None
    lures = tuple(s for s in slots if s in LURES)
    return Reading(f"{label}.{ending}", brands[spelling].name, " ".join(slots), lures, spelling)


def _close_brands(label: str, brands: dict[str, Brand]) -> str:
    """Write "q-ctrl" as "qctrl", so that cutting at hyphens leaves the brand whole.

    Not after a letter: "microsoft-mobile" is not about "t-mobile".
    """
    for b in brands.values():
        if "-" in b.written:
            label = re.sub(rf"(?<![a-z]){re.escape(b.written)}", b.name, label)
    return label


def _pieces(label: str, brands: dict[str, Brand]) -> list[str]:
    """Cut at hyphens and between letters and digits, but keep random codes whole."""
    out: list[str] = []
    for chunk in label.split("-"):
        parts = _PIECES.findall(chunk)
        known = any(p in LURES or p in brands or any(b in p for b in brands) for p in parts)
        if len(parts) > 1 and len(chunk) <= 8 and not known and max(map(len, parts)) <= 4:
            out.append(chunk)
        else:
            out.extend(parts)
    return out


def _slot(piece: str) -> str:
    if piece.isdigit():
        return number_slot(piece)
    if not piece.isalpha():
        return "{code}"
    return piece if piece in LURES else "{address}" if piece in ENDINGS else "{word}"


def brand_finder(brands: dict[str, Brand]) -> re.Pattern:
    spellings = {*brands, *(b.written for b in brands.values() if b.written)}
    return re.compile("|".join(sorted(map(re.escape, spellings), key=len, reverse=True)))


def worth_checking(reading: Reading, brands: dict[str, Brand]) -> bool:
    """An ordinary word such as "block" needs a number or a lure word beside it.

    A misspelling needs a number: it is often the real name of some other business.
    """
    if "{num6+}" in reading.style or "{num4-5}" in reading.style:
        return True
    if reading.spelling != reading.brand:
        return False
    return bool(reading.lures) or not brands[reading.brand].common
