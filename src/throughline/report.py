"""Write a JSON file with everything and a CSV for lookups."""

from __future__ import annotations

import csv
import json
from io import StringIO
from pathlib import Path

from .assess import Assessment
from .links import Campaign

CREDITS = "New registrations: SANS Internet Storm Center. Registration records: public RDAP servers."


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


def save(path: Path, text: str) -> Path:
    """Replace a file in one step, so nobody reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)
    return path


def write(a: Assessment, out: str | Path) -> list[Path]:
    files = {"campaigns.json": json.dumps(as_dict(a), indent=1), "indicators.csv": as_csv(a)}
    return [save(Path(out) / name, text) for name, text in files.items()]
