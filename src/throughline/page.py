"""Write the daily page: one file with its data, script, styles and typefaces inside.

The browser draws the page from the data, so filters and charts work without a server.
Domain names and registrars are chosen by strangers. The script only ever adds them as text,
and the page's own policy lets nothing run or load except the two scripts written here.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import struct
import zlib
from collections import Counter
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

from .assess import LEVELS, Assessment
from .feed import ACTION, KEEP_DAYS, current
from .links import Name
from .report import save
from .sources import SCAM_LISTS
from .store import Store

SHOWN_DAYS = 90
WEB = Path(__file__).parent / "web"


def as_data(a: Assessment, store: Store) -> dict:
    """Everything the page shows. Days are counted from the first one shown."""
    read = {d["day"]: d["names_read"] for d in store.days() if d["day"] <= a.day}
    last = date.fromisoformat(a.day)
    first = max(last - timedelta(days=SHOWN_DAYS - 1), date.fromisoformat(min(read, default=a.day)))
    days = [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]

    groups = [(kind, c) for kind, found in (("campaign", a.campaigns), ("group", a.unexplained))
              for c in found if max(n.first_seen for n in c.names) >= days[0]]
    group = {n.domain: c.id for _, c in groups for n in c.names}
    shown = [v for d, v in a.verdicts.items() if d in group or (
        v.name.first_seen >= days[0] and (v.name.watched or v.level != "unproven"))]
    brands = sorted({v.name.brand for v in shown})
    registrars = sorted({v.name.registrar for v in shown if v.name.registrar})
    brand_at, registrar_at = ({x: i for i, x in enumerate(xs)} for xs in (brands, registrars))

    names, at = [], {}
    for v in shown:
        n = v.name
        row = [n.domain, brand_at[n.brand], (date.fromisoformat(n.first_seen) - first).days,
               LEVELS.index(v.level), int(n.watched)]
        known = [n.registered_at, registrar_at.get(n.registrar, -1), int(n.suspended), v.lists,
                 v.reasons, group.get(n.domain, "")]
        at[n.domain] = len(names)
        names.append(row + (known if known != ["", -1, 0, {}, [], ""] else []))

    sent = Counter(v.level for v in current(a))
    trusted = sorted((s for s in a.styles.values() if s.trusted), key=lambda s: (-s.settled, s.style))
    return {"days": days, "read": [read.get(d) for d in days],
            "brands": brands, "registrars": registrars, "names": names,
            "groups": [[c.id, kind, [[x.rule, x.detail, len(x.members)] for x in c.links],
                        [at[n.domain] for n in c.names]] for kind, c in groups],
            "record": [[k, *counts] for k, counts in a.record.items()],
            "ahead": [[k, *counts] for k, counts in a.ahead.items()],
            "undated": _undated(v.name for v in shown),
            "styles": [[s.style, s.settled, s.confirmed] for s in trusted],
            "missing": list(a.missing_brands.items())[:15],
            "feed": {k: [sent[k], KEEP_DAYS[k]] for k in ACTION},
            "second": store.second_reads(), **_sources(store)}


def _undated(names: Iterable[Name]) -> list[list]:
    """[ending, names without a registration date, all names] where most have none.

    Links need that date, so these names can never join a campaign.
    """
    every, without = Counter(), Counter()
    for n in names:
        if n.status != "not registered":
            ending = n.domain.rsplit(".", 1)[-1]
            every[ending] += 1
            without[ending] += not n.registered_at
    return sorted(([e, w, every[e]] for e, w in without.items() if 2 * w > every[e]),
                  key=lambda r: (-r[1], r[0]))


def _sources(store: Store) -> dict:
    last = store.last_lists()
    counts = Counter(name for found in store.listings().values() for name in found)

    def state(name: str) -> str:
        r = last.get(name)
        if r is None:
            return "never read"
        return f"{r['entries']:,} entries" if r["outcome"] == "ok" else f"failed: {r['outcome']}"
    return {"sources": [[s.name, s.evidence, counts[s.name], state(s.name)] for s in SCAM_LISTS],
            "paused": [[p["server"], p["reason"], p["until"][:16].replace("T", " ")]
                       for p in store.paused().values()]}


def as_html(a: Assessment, store: Store) -> str:
    day = date.fromisoformat(a.day)
    theme, script = _part("theme.js"), _part("page.js")
    allowed = " ".join(f"'sha256-{_b64(hashlib.sha256(s.encode()).digest())}'" for s in (theme, script))
    parts = {
        "POLICY": f"default-src 'none'; script-src {allowed}; style-src 'unsafe-inline'; "
                  "font-src data:; base-uri 'none'; form-action 'none'",
        "TITLE": f"Scam campaigns, {day.day} {day:%B %Y}",
        "STYLE": _font("UbuntuSans", "100 800", "font-stretch:75% 100%")
                 + _font("UbuntuSansMono", "400 700") + _part("page.css"),
        "THEME": theme, "SCRIPT": script,
        # Without "<", nothing in the data can close the element it sits in.
        "DATA": json.dumps(as_data(a, store), separators=(",", ":"),
                           ensure_ascii=False).replace("<", "\\u003c")}
    # One pass, so a name that looks like a placeholder stays as it is.
    return re.sub(r"/\*([A-Z]+)\*/", lambda m: parts[m[1]], _part("page.html"))


def _part(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _font(name: str, weights: str, more: str = "") -> str:
    data = _b64(_woff((WEB / "fonts" / f"{name}.ttf").read_bytes()))
    return (f"@font-face{{font-family:'{name}';src:url(data:font/woff;base64,{data}) format('woff');"
            f"font-weight:{weights};{more}}}\n")


def _woff(ttf: bytes) -> bytes:
    """Pack a font as WOFF: the same tables, each compressed, which halves the page."""
    count = struct.unpack(">H", ttf[4:6])[0]
    start, size = 44 + 20 * count, 12 + 16 * count
    entries, body = b"", b""
    for i in range(count):
        tag, check, offset, length = struct.unpack(">4sLLL", ttf[12 + 16 * i:28 + 16 * i])
        table = ttf[offset:offset + length]
        packed = min(zlib.compress(table, 9), table, key=len)
        entries += struct.pack(">4sLLLL", tag, start + len(body), len(packed), length, check)
        body += packed + b"\0" * (-len(packed) % 4)
        size += length + -length % 4
    return struct.pack(">4s4sLHHLHHLLLLL", b"wOFF", ttf[:4], start + len(body), count, 0, size,
                       1, 0, 0, 0, 0, 0, 0) + entries + body


def write(a: Assessment, store: Store, out: str | Path) -> Path:
    return save(Path(out) / "index.html", as_html(a, store))
