"""Write the daily page, a JSON file with everything, and a CSV for lookups."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import date, timedelta
from html import escape
from io import StringIO
from pathlib import Path

from .assess import LEVELS, Assessment
from .links import Campaign
from .sources import SCAM_LISTS
from .store import Store

ACTIVE_DAYS = 14
CREDITS = "New registrations: SANS Internet Storm Center. Registration records: public RDAP servers."


def defang(domain: str) -> str:
    return domain.replace(".", "[.]")


def _nice(day: str) -> str:
    d = date.fromisoformat(day[:10])
    return f"{d.day} {d:%B %Y}"


def as_dict(a: Assessment) -> dict:
    def campaign(c: Campaign) -> dict:
        return {"id": c.id, "brands": c.brands,
                "first_registered": min((n.registered_at for n in c.names if n.registered_at),
                                        default=""),
                "links": [{"rule": x.rule, "detail": x.detail, "names": list(x.members)}
                          for x in c.links],
                "names": [{"domain": n.domain, "brand": n.brand, "style": n.style,
                           "first_seen": n.first_seen, "registered_at": n.registered_at,
                           "registrar": n.registrar, "suspended": n.suspended,
                           "level": a.verdicts[n.domain].level,
                           "reasons": a.verdicts[n.domain].reasons,
                           "lists": a.verdicts[n.domain].lists} for n in c.names]}
    alone = [v for v in a.verdicts.values() if v.level != "unproven"
             and v.name.domain not in {n.domain for c in a.campaigns for n in c.names}]
    return {"day": a.day, "credits": CREDITS,
            "track_record": {k: {"older_names": t, "confirmed_by_now": c}
                             for k, (t, c) in a.record.items()},
            "judged_before_any_list": {k: {"names": t, "listed_since": c}
                                       for k, (t, c) in a.ahead.items()},
            "campaigns": [campaign(c) for c in a.campaigns],
            "single_names": [{"domain": v.name.domain, "brand": v.name.brand, "level": v.level,
                              "first_seen": v.name.first_seen, "reasons": v.reasons,
                              "lists": v.lists} for v in alone],
            "missing_brands": a.missing_brands,
            "unexplained_groups": [campaign(c) for c in a.unexplained]}


def as_csv(a: Assessment) -> str:
    """Only names sure enough to alert on: confirmed and likely."""
    campaign = {n.domain: c.id for c in a.campaigns for n in c.names}
    out = StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["domain", "level", "brand", "campaign", "first_seen", "lists"])
    for d, v in sorted(a.verdicts.items()):
        if v.level in ("confirmed", "likely"):
            w.writerow([d, v.level, v.name.brand, campaign.get(d, ""), v.name.first_seen,
                        "; ".join(sorted(v.lists))])
    return out.getvalue()


STYLE = """
:root{--bg:#fbfaf7;--ink:#1d2126;--soft:#5d6570;--line:#dedbd3;--card:#fff;--mark:#a3331f;
--likely:#8a5a00;--ok:#2c6148;color-scheme:light dark}
@media(prefers-color-scheme:dark){:root{--bg:#15181c;--ink:#e8e6e1;--soft:#a0a7b0;--line:#30353c;
--card:#1c2025;--mark:#f0907c;--likely:#e3b45c;--ok:#86c7a6}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:60rem;margin:0 auto;padding:2.5rem 1.25rem 4rem}
h1{font-size:1.75rem;line-height:1.2;margin:0 0 .35rem;text-wrap:balance}
h2{font-size:1.2rem;margin:2.75rem 0 .5rem}p{margin:.4rem 0 1rem;max-width:44rem}
.soft{color:var(--soft)}code,.name{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.9em}
details{background:var(--card);border:1px solid var(--line);border-radius:8px;margin:.5rem 0}
summary{cursor:pointer;padding:.8rem 1rem;display:flex;flex-wrap:wrap;gap:.2rem 1rem;
align-items:baseline}summary:focus-visible{outline:2px solid var(--mark);outline-offset:2px}
summary b{flex:1 1 16rem}.body{padding:0 1rem 1rem}.body ul{margin:.3rem 0 1rem;padding-left:1.2rem}
.scroll{overflow-x:auto}.scroll td,.scroll th{white-space:nowrap}table{border-collapse:collapse;width:100%;font-size:.93rem}
th,td{text-align:left;padding:.4rem .9rem .4rem 0;border-bottom:1px solid var(--line);
vertical-align:top}th{font-weight:600;color:var(--soft)}td.n,th.n{text-align:right;
font-variant-numeric:tabular-nums}.confirmed{color:var(--mark);font-weight:600}
.likely{color:var(--likely);font-weight:600}.new{color:var(--ok);font-weight:600}
"""


def as_html(a: Assessment, store: Store) -> str:
    since = (date.fromisoformat(a.day) - timedelta(days=ACTIVE_DAYS)).isoformat()

    def order(c: Campaign):
        return (-sum(n.first_seen == a.day for n in c.names), -len(c.names), c.id)

    active = sorted((c for c in a.campaigns if max(n.first_seen for n in c.names) > since), key=order)
    groups = sorted((c for c in a.unexplained if max(n.first_seen for n in c.names) > since),
                    key=order)
    today = [v for v in a.verdicts.values() if v.name.first_seen == a.day and v.name.watched]
    levels = Counter(v.level for v in today)
    fresh = sum(any(n.first_seen == a.day for n in c.names) for c in active)
    days = store.days()
    read = next((d["names_read"] for d in days if d["day"] == a.day), 0)
    singles = [v for v in a.verdicts.values() if v.level != "unproven" and v.name.first_seen > since
               and not any(v.name in c.names for c in a.campaigns)]
    singles.sort(key=lambda v: (LEVELS.index(v.level), v.name.first_seen, v.name.domain))
    h = [f"<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport "
         f"content='width=device-width,initial-scale=1'><meta name=robots content=noindex>"
         f"<title>Scam campaigns, {_nice(a.day)}</title><style>{STYLE}</style></head><body><main>",
         f"<h1>Scam campaigns, {_nice(a.day)}</h1>",
         f"<p>{read:,} domains were registered. {len(today)} mention a watched brand: "
         f"{levels['confirmed']} are on a curated scam list, {levels['likely']} are likely scams and "
         f"{levels['possible']} are possible ones. {fresh} campaigns gained names.</p>",
         "<p class=soft>Names are written with [.] so they can't be opened by accident. "
         "None of these sites was visited.</p>",
         f"<h2>Active campaigns ({len(active)})</h2>",
         f"<p class=soft>Names that look like one operator's work, active in the last {ACTIVE_DAYS} "
         "days. The most new names come first.</p>"]
    h += [_campaign(c, a) for c in active] or ["<p>None.</p>"]
    h.append(f"<h2>Groups nobody has explained ({len(groups)})</h2><p class=soft>Registered together, "
             "but with no known scam among them. Some will be harmless.</p>")
    h += [_campaign(c, a) for c in groups] or ["<p>None.</p>"]
    if singles:
        h.append(f"<h2>Single names ({len(singles)})</h2><p class=soft>Not linked to a campaign.</p>"
                 f"<details><summary><b>Show names</b></summary><div class=body>"
                 f"{_names([v.name for v in singles], a)}</div></details>")
    if a.missing_brands:
        words = ", ".join(f"{escape(w)} ({n})" for w, n in list(a.missing_brands.items())[:15])
        h.append(f"<h2>Brands you may be missing</h2><p>These words appear in scam names but not in "
                 f"the brand file: {words}.</p>")
    h += [_accuracy(a), _sources(store), f"<p class=soft>{escape(CREDITS)}</p></main></body></html>"]
    return "\n".join(h)


def _campaign(c: Campaign, a: Assessment) -> str:
    levels = Counter(a.verdicts[n.domain].level for n in c.names)
    new = sum(n.first_seen == a.day for n in c.names)
    parts = [f"<span class={k}>{levels[k]} {k}</span>" for k in LEVELS if levels[k]]
    reasons = "".join(f"<li>{escape(x.rule.capitalize())}: {escape(x.detail)}"
                      f" ({len(x.members)} names)</li>" for x in c.links)
    brands = ", ".join(c.brands[:5]) + (f" and {len(c.brands) - 5} more" if len(c.brands) > 5 else "")
    return (f"<details id={c.id}><summary><b>{escape(brands)}</b><span>{len(c.names)} names</span>"
            + (f"<span class=new>{new} new</span>" if new else "")
            + f"{' '.join(parts)}<code class=soft>{c.id}</code></summary><div class=body>"
            f"<strong>Why they are linked</strong><ul>{reasons}</ul>{_names(c.names, a)}</div></details>")


def _names(names, a: Assessment) -> str:
    rows = []
    for n in names:
        v = a.verdicts[n.domain]
        note = ", ".join(sorted(v.lists)) or "none"
        rows.append(f"<tr><td class=name>{escape(defang(n.domain))}</td>"
                    f"<td class={v.level}>{v.level}</td>"
                    f"<td>{escape(n.registered_at.replace('T', ' ').rstrip('Z') or n.first_seen)}</td>"
                    f"<td>{escape(n.registrar or 'unknown')}</td><td>{escape(note)}</td>"
                    f"<td>{'suspended' if n.suspended else ''}</td></tr>")
    return ("<div class=scroll><table><thead><tr><th>Name</th><th>Level</th><th>Registered (UTC)</th>"
            "<th>Registrar</th><th>On lists</th><th>Status</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table></div>")


def _accuracy(a: Assessment) -> str:
    what = {"likely": "Scam naming style and a link to a confirmed name",
            "possible": "One of the two", "unproven": "A brand name and nothing else"}
    rows = "".join(f"<tr><td>{k.capitalize()}</td><td>{what[k]}</td><td class=n>{t:,}</td>"
                   f"<td class=n>{c:,}</td><td class=n>{c / t:.0%}</td></tr>"
                   for k, (t, c) in a.record.items() if t)
    styles = sorted((s for s in a.styles.values() if s.trusted), key=lambda s: -s.settled)
    srows = "".join(f"<tr><td><code>{escape(s.style)}</code></td><td class=n>{s.settled}</td>"
                    f"<td class=n>{s.confirmed}</td><td class=n>{s.share:.0%}</td></tr>" for s in styles)
    ahead = "".join(f"<li>{k.capitalize()}: {c:,} of {t:,} names have been listed since "
                    f"({c / t:.0%})</li>" for k, (t, c) in a.ahead.items())
    ahead = (f"<p>Judged at least a week ago, before a curated list had the name:</p><ul>{ahead}</ul>"
             if ahead else "<p>The real test, how many names get listed after we flag them, appears "
             "here once the tracker has run for a week.</p>")
    return ("<h2>How accurate this is</h2>" + ahead + "<p class=soft>The table judges every name at "
            "least a week old again, leaving out its own listing. It uses everything known today, so "
            "it looks better than a judgement made on the day.</p>"
            "<div class=scroll><table><thead><tr><th>Level</th><th>Evidence</th><th class=n>Older names"
            "</th><th class=n>Confirmed</th><th class=n>Share</th></tr></thead><tbody>" + rows
            + "</tbody></table></div><p></p><div class=scroll><table><thead><tr><th>Scam naming style"
            "</th><th class=n>Older names</th><th class=n>Confirmed</th><th class=n>Share</th></tr>"
            "</thead><tbody>" + (srows or "<tr><td colspan=4>None learned yet</td></tr>")
            + "</tbody></table></div>")


def _sources(store: Store) -> str:
    last, listed = store.last_lists(), store.listings()
    counts = Counter(name for found in listed.values() for name in found)
    rows = []
    for spec in SCAM_LISTS:
        r = last.get(spec.name)
        state = "never read" if r is None else (
            f"{r['entries']:,} entries" if r["outcome"] == "ok" else f"failed: {r['outcome']}")
        rows.append(f"<tr><td>{spec.name}</td><td>{'confirms a name' if spec.evidence else 'mentioned only'}"
                    f"</td><td class=n>{counts[spec.name]:,}</td><td>{escape(state)}</td></tr>")
    paused = "".join(f"<li>{escape(p['server'])}: {escape(p['reason'])}, asked again after "
                     f"{escape(p['until'][:16].replace('T', ' '))} UTC</li>"
                     for p in store.paused().values())
    return ("<h2>Sources</h2><div class=scroll><table><thead><tr><th>List</th><th>Use</th>"
            "<th class=n>Our names on it</th><th>Last read</th></tr></thead><tbody>" + "".join(rows)
            + "</tbody></table></div>" + (f"<p>Registries left alone for now:</p><ul>{paused}</ul>"
                                         if paused else ""))


def save(path: Path, text: str) -> Path:
    """Replace a file in one step, so nobody reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)
    return path


def write(a: Assessment, store: Store, out: str | Path) -> list[Path]:
    files = {"index.html": as_html(a, store), "campaigns.json": json.dumps(as_dict(a), indent=1),
             "indicators.csv": as_csv(a)}
    return [save(Path(out) / name, text) for name, text in files.items()]
