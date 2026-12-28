"""throughline run | show NAME"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import feed, page
from . import names as nm
from .assess import assess, remember
from .pipeline import collect, look_up, note_listings, read_lists
from .report import write
from .sources import Lookups, SourceError
from .store import Store

log = logging.getLogger("throughline")
STALE_DAYS = 3
FIRST_DAYS, CATCH_UP_DAYS = 31, 7     # styles are learned from names at least a week old


def run(args) -> int:
    """Collect missing days, refresh lists and records, write the report."""
    store = Store(args.db)
    brands = nm.load_brands(args.brands)
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    problems = 0
    store.watch({spelling: b.name for spelling, b in brands.items()})
    lists = read_lists(store)
    days = args.days or (CATCH_UP_DAYS if store.days() else FIRST_DAYS)
    for back in range(days - 1, -1, -1):
        day = (yesterday - timedelta(days=back)).isoformat()
        try:
            collect(store, brands, day, lists)
        except SourceError as e:
            problems += 1
            log.warning("%s not collected: %s", day, e)
    if not store.days():
        log.error("nothing collected yet; no report written")
        return 1
    note_listings(store, lists)
    try:
        outcomes = look_up(store, Lookups(), args.lookups)
        log.info("registration records: %s", ", ".join(f"{v} {k}" for k, v in outcomes.items())
                 or "none due")
    except SourceError as e:
        problems += 1
        log.warning("no registration lookups today: %s", e)
    latest = store.days()[-1]["day"]
    result = assess(store, latest)
    remember(store, result)
    for path in (*write(result, args.out), *feed.write(result, Path(args.out) / "feed"),
                 page.write(result, store, args.out)):
        log.info("wrote %s", path)
    if (yesterday - date.fromisoformat(latest)).days > STALE_DAYS or not lists:
        log.error("the report is out of date: newest day %s, lists read: %s", latest,
                  ", ".join(lists) or "none")
        return 1
    log.info("done%s", f" with {problems} problems, see above" if problems else "")
    return 0


def show(args) -> int:
    """Everything known about one name, with where and when each fact came from."""
    store = Store(args.db)
    domain = args.name.lower().replace("[.]", ".").strip(".")
    row = store.db.execute("SELECT * FROM names WHERE domain = ?", (domain,)).fetchone()
    if row is None:
        print(f"{domain}: not seen")
        return 1
    result = assess(store, store.days()[-1]["day"])
    v = result.verdicts[domain]
    print(f"{domain}: {v.level}, first seen {row['first_seen']}, brand {row['brand']}")
    for reason in v.reasons:
        print(f"  because  {reason}")
    for c in result.campaigns + result.unexplained:
        if any(n.domain == domain for n in c.names):
            print(f"  campaign {c.id} with {len(c.names) - 1} other names")
    for f in store.db.execute("SELECT * FROM facts WHERE domain = ? ORDER BY id", (domain,)):
        print(f"  fact     {f['kind']}: {f['value'] or '(none)'}  [{f['source']}, {f['seen_at']}]")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="throughline", description=__doc__)
    p.add_argument("--db", default="data/throughline.db")
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="do the daily work and write the report")
    r.add_argument("--days", type=int, help="collect missing days this far back "
                   f"(default: {FIRST_DAYS} the first time, then {CATCH_UP_DAYS})")
    r.add_argument("--lookups", type=int, default=2000, help="most names to look up in one run")
    r.add_argument("--brands", default=str(Path("config/brands.toml")))
    r.add_argument("--out", default="site")
    r.set_defaults(run=run)
    s = sub.add_parser("show", help="print the evidence for one name")
    s.add_argument("name")
    s.set_defaults(run=show)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    logging.getLogger("urllib3").setLevel(logging.ERROR)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
