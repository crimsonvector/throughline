"""Write the list in the forms security tools read.

crowdstrike.csv  a lookup file for Falcon Next-Gen SIEM, matched with mode=glob
sentinel.json    STIX objects for Microsoft Sentinel's file import or upload API
stix.json        the same plus campaigns, for OpenCTI and anything else that reads STIX 2.1
misp/            a MISP feed, which OpenCTI can read too
block.txt        confirmed names only, one per line

Every name carries its level, because they deserve different treatment: block what a
curated list confirms, alert on likely scams, and only search for possible ones.
Unproven names are never written.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from pathlib import Path

from .assess import LEVELS, Assessment, Verdict
from .report import save

log = logging.getLogger("throughline")
ACTION = {"confirmed": "block", "likely": "alert", "possible": "hunt"}
KEEP_DAYS = {"confirmed": 180, "likely": 90, "possible": 30}
# From the test on autumn 2026: 72% of likely names and 27% of possible ones were listed later.
CONFIDENCE = {"confirmed": 95, "likely": 70, "possible": 25}
WITHDRAWN_DAYS = 30     # how long a name stays in the feed marked as withdrawn
GLOB_ROWS = 20_000      # the most rows CrowdStrike's match(mode=glob) reads

_SPACE = uuid.UUID("6f0b1f0e-6c39-4a0e-9a53-0d5f8c0c7a51")      # fixed, so ids never change
_AMBER = {"type": "marking-definition", "spec_version": "2.1",
          "id": "marking-definition--f88d31f6-486f-44da-b317-01333bde0b82",
          "created": "2017-01-20T00:00:00.000Z", "definition_type": "tlp", "name": "TLP:AMBER",
          "definition": {"tlp": "amber"}}
_EVIDENCE = {"naming style": "a scam naming style",
             "batch": "same registration batch as a confirmed scam",
             "name servers": "same name servers as a confirmed scam"}


def _uuid(*parts: str) -> str:
    return str(uuid.uuid5(_SPACE, " ".join(parts)))


def _time(day: str) -> str:
    return f"{day}T00:00:00.000Z"


def _expires(v: Verdict) -> str:
    return (date.fromisoformat(v.name.first_seen) + timedelta(days=KEEP_DAYS[v.level])).isoformat()


def current(a: Assessment) -> list[Verdict]:
    """Names worth sending and not yet expired, surest and newest first."""
    keep = [v for v in a.verdicts.values() if v.level in ACTION and _expires(v) > a.day]
    keep.sort(key=lambda v: v.name.domain)
    keep.sort(key=lambda v: v.name.first_seen, reverse=True)
    return sorted(keep, key=lambda v: LEVELS.index(v.level))


def as_lookup(verdicts: list[Verdict], campaign: dict[str, str]) -> str:
    """Two rows for each name: the name itself, and anything under it."""
    room = GLOB_ROWS // 2
    if len(verdicts) > room:
        log.warning("crowdstrike.csv is full: %d names left out, the least sure and oldest",
                    len(verdicts) - room)
    out = StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["pattern", "domain", "level", "action", "confidence", "brand", "campaign",
                "first_seen", "expires"])
    for v in verdicts[:room]:
        d = v.name.domain
        for pattern in (d, f"*.{d}"):
            w.writerow([pattern, d, v.level, ACTION[v.level], CONFIDENCE[v.level], v.name.brand,
                        campaign.get(d, ""), v.name.first_seen, _expires(v)])
    return out.getvalue()


def _describe(v: Verdict) -> str:
    """No counts here: they change daily, and every tool would load every name again."""
    found = [text for start, text in _EVIDENCE.items() if any(r.startswith(start) for r in v.reasons)]
    if v.lists:
        found.insert(0, "listed by " + " and ".join(sorted(v.lists)))
    return f"{v.level.capitalize()} scam name using \"{v.name.brand}\": {', '.join(found)}."


def indicators(verdicts: list[Verdict], campaign: dict[str, str]) -> list[dict]:
    out = []
    for v in verdicts:
        d = v.name.domain
        labels = ["throughline", f"level:{v.level}", f"action:{ACTION[v.level]}",
                  f"brand:{v.name.brand}"]
        if d in campaign:
            labels.append(f"campaign:{campaign[d]}")
        out.append({"type": "indicator", "spec_version": "2.1", "id": "indicator--" + _uuid("name", d),
                    "created_by_ref": _identity()["id"], "created": _time(v.name.first_seen),
                    "modified": "", "name": d, "description": _describe(v),
                    "indicator_types": ["anomalous-activity" if v.level == "possible"
                                        else "malicious-activity"],
                    "pattern": f"[domain-name:value = '{d}']", "pattern_type": "stix",
                    "valid_from": _time(v.name.first_seen), "valid_until": _time(_expires(v)),
                    "confidence": CONFIDENCE[v.level], "labels": labels,
                    "object_marking_refs": [_AMBER["id"]]})
    return out


def _identity() -> dict:
    return {"type": "identity", "spec_version": "2.1", "id": "identity--" + _uuid("identity"),
            "created": _time("2026-12-26"), "modified": _time("2026-12-26"), "name": "Throughline",
            "description": "Finds scam campaigns among newly registered domains.",
            "identity_class": "system"}


def _campaigns(a: Assessment, sent: list[dict]) -> list[dict]:
    """Campaigns, and which names point at them."""
    ids, out = {i["name"]: i for i in sent}, []
    for c in a.campaigns:
        members = [ids[n.domain] for n in c.names if n.domain in ids]
        if not members:
            continue
        first = min(n.first_seen for n in c.names)
        common = {"spec_version": "2.1", "created_by_ref": _identity()["id"],
                  "object_marking_refs": [_AMBER["id"]], "modified": ""}
        target = "campaign--" + _uuid("campaign", c.id)
        brands = ", ".join(c.brands[:5]) + (f" and {len(c.brands) - 5} more" if len(c.brands) > 5 else "")
        out.append({"type": "campaign", "id": target, "created": _time(first), **common,
                    "name": f"{c.id}: {brands}", "first_seen": _time(first),
                    "description": f"{len(c.names)} names that look like one operator's work."})
        out += [{"type": "relationship", "id": "relationship--" + _uuid("indicates", i["name"], c.id),
                 "created": i["created"], **common, "relationship_type": "indicates",
                 "source_ref": i["id"], "target_ref": target} for i in members]
    return out


def _previous(path: Path) -> dict[str, dict]:
    try:
        return {o["id"]: o for o in json.loads(path.read_text(encoding="utf-8"))["objects"]}
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError) as e:
        log.warning("%s can't be read, so every name is sent as new: %s", path, e)
        return {}


def _stamp(objects: list[dict], old: dict[str, dict], now: str) -> None:
    """Whatever says the same as last time keeps its time, so tools don't load it again."""
    for o in objects:
        was = old.get(o["id"])
        same = was is not None and {**was, "modified": ""} == o
        o["modified"] = was["modified"] if same else now


def _withdrawn(sent: list[dict], old: dict[str, dict], now: datetime) -> list[dict]:
    """Names sent before that have expired or that we no longer suspect. A tool that keeps
    its own copy has to be told. They are ended, not revoked: STIX makes revoking permanent."""
    ids, stamp, out = {o["id"] for o in sent}, _iso(now), []
    limit = _iso(now - timedelta(days=WITHDRAWN_DAYS))
    for o in old.values():
        if o["type"] != "indicator" or o["id"] in ids:
            continue
        if "withdrawn" not in o["labels"]:
            o = {**o, "modified": stamp, "valid_until": min(o["valid_until"], stamp), "confidence": 0,
                 "labels": ["throughline", "withdrawn"], "description": "Withdrawn: expired or no longer suspected."}
        if o["modified"] > limit:
            out.append(o)
    return out


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def as_misp(sent: list[dict]) -> dict[str, str]:
    """A MISP feed: one event for each day names were first seen, a manifest, and value hashes."""
    days = defaultdict(list)
    for i in sent:
        days[i["valid_from"][:10]].append(i)
    files, manifest, hashes = {}, {}, []
    for day, names in sorted(days.items()):
        attributes = []
        for i in names:
            gone = "withdrawn" in i["labels"]
            attributes.append({
                "uuid": _uuid("attribute", i["name"]), "type": "domain", "category": "Network activity",
                "value": i["name"], "comment": i["description"], "deleted": gone,
                "to_ids": i["confidence"] >= CONFIDENCE["likely"], "timestamp": _epoch(i["modified"]),
                "disable_correlation": False,
                "Tag": [] if gone else [{"name": "throughline:" + x.replace(":", '="', 1) + '"',
                                         "colour": "#5b6770"} for x in i["labels"] if x.startswith("level:")]})
        key = _uuid("event", day)
        head = {"Orgc": {"name": "Throughline", "uuid": _uuid("identity")},
                "Tag": [{"name": "tlp:amber", "colour": "#ffc000"}],
                "info": f"Throughline: scam names first seen on {day}", "date": day, "analysis": "2",
                "threat_level_id": "2", "timestamp": max((x["timestamp"] for x in attributes), key=int)}
        manifest[key] = head
        event = {"uuid": key, **head, "published": True, "publish_timestamp": head["timestamp"],
                 "Attribute": attributes}
        files[f"{key}.json"] = json.dumps({"Event": event}, indent=1)
        hashes += [f"{hashlib.md5(x['value'].encode()).hexdigest()},{key}\n" for x in attributes]
    return files | {"hashes.csv": "".join(hashes), "manifest.json": json.dumps(manifest, indent=1)}


def _epoch(stamp: str) -> str:
    return str(int(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()))


def write(a: Assessment, out: str | Path, now: datetime | None = None) -> list[Path]:
    out, now = Path(out), now or datetime.now(timezone.utc)
    verdicts = current(a)
    campaign = {n.domain: c.id for c in a.campaigns for n in c.names}
    old = _previous(out / "stix.json")
    sent = indicators(verdicts, campaign)
    groups = _campaigns(a, sent)
    _stamp(sent + groups, old, _iso(now))
    sent += _withdrawn(sent, old, now)
    bundle = {"type": "bundle", "id": "bundle--" + _uuid("bundle", _iso(now)),
              "objects": [_identity(), _AMBER, *sent, *groups]}
    misp = as_misp(sent)
    files = {"crowdstrike.csv": as_lookup(verdicts, campaign),
             "block.txt": "".join(f"{v.name.domain}\n" for v in verdicts if v.level == "confirmed"),
             "sentinel.json": json.dumps([_identity(), *sent], indent=1),
             **{f"misp/{name}": text for name, text in misp.items()},
             "stix.json": json.dumps(bundle, indent=1)}
    paths = [save(out / name, text) for name, text in files.items()]
    for p in (out / "misp").glob("*.json"):
        if p.name not in misp and re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", p.stem):
            p.unlink()
    return [p for p in paths if p.parent == out] + [out / "misp" / "manifest.json"]
