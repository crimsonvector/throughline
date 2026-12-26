"""One SQLite file. Facts are only ever added; the database itself refuses edits."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS days (
    day TEXT PRIMARY KEY, names_read INTEGER NOT NULL, kept INTEGER NOT NULL,
    sha256 TEXT NOT NULL, collected_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS names (
    domain TEXT PRIMARY KEY, first_seen TEXT NOT NULL, brand TEXT NOT NULL,
    style TEXT NOT NULL, watched INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS names_day ON names(first_seen);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, kind TEXT NOT NULL,
    value TEXT NOT NULL, source TEXT NOT NULL, seen_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS facts_domain ON facts(domain, kind, source, id);
CREATE TABLE IF NOT EXISTS checks (
    domain TEXT NOT NULL, kind TEXT NOT NULL, checked_at TEXT NOT NULL,
    outcome TEXT NOT NULL, PRIMARY KEY (domain, kind));
CREATE TABLE IF NOT EXISTS lists (
    name TEXT NOT NULL, fetched_at TEXT NOT NULL, entries INTEGER NOT NULL,
    outcome TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pauses (
    server TEXT PRIMARY KEY, until TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS facts_no_update BEFORE UPDATE ON facts
    BEGIN SELECT RAISE(ABORT, 'facts are never changed'); END;
CREATE TRIGGER IF NOT EXISTS facts_no_delete BEFORE DELETE ON facts
    BEGIN SELECT RAISE(ABORT, 'facts are never deleted'); END;
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # -- names ---------------------------------------------------------------
    def has_day(self, day: str) -> bool:
        return self.db.execute("SELECT 1 FROM days WHERE day = ?", (day,)).fetchone() is not None

    def add_day(self, day: str, names_read: int, sha256: str,
                names: Iterable[tuple[str, str, str]]) -> int:
        """Record one day of the feed and the (domain, brand, style) rows kept from it."""
        rows = [(d, day, b, s) for d, b, s in names]
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO names(domain, first_seen, brand, style) "
                "VALUES (?, ?, ?, ?)", rows)
            self.db.execute("INSERT OR REPLACE INTO days VALUES (?, ?, ?, ?, ?)",
                            (day, names_read, len(rows), sha256, now()))
        return len(rows)

    def add_unwatched(self, day: str, names: Iterable[tuple[str, str, str]]) -> int:
        """Names in a known scam style whose brand is not in the brand file."""
        with self.db:
            return self.db.executemany(
                "INSERT OR IGNORE INTO names(domain, first_seen, brand, style, watched) "
                "VALUES (?, ?, ?, ?, 0)", [(d, day, b, s) for d, b, s in names]).rowcount

    def watch(self, brands: Iterable[str]) -> None:
        """Count names kept as suggestions as watched, once their brand is in the file."""
        with self.db:
            self.db.executemany("UPDATE names SET watched = 1 WHERE watched = 0 AND brand = ?",
                                [(b,) for b in brands])

    def judgements(self) -> dict[str, dict[str, str]]:
        """domain -> {level: when we first gave it}, all made before a curated list had it."""
        out: dict[str, dict[str, str]] = defaultdict(dict)
        for r in self.db.execute("SELECT domain, value, seen_at FROM facts "
                                 "WHERE kind = 'level' ORDER BY id"):
            out[r["domain"]].setdefault(r["value"], r["seen_at"])
        return out

    def names(self, since: str = "", until: str = "9999") -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM names WHERE first_seen BETWEEN ? AND ? ORDER BY first_seen, domain",
            (since, until)).fetchall()

    def days(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM days ORDER BY day").fetchall()

    # -- facts ---------------------------------------------------------------
    def add_facts(self, domain: str, source: str, values: dict[str, str],
                  seen_at: str | None = None) -> int:
        """Add each value that differs from the last one this source gave."""
        added = 0
        with self.db:
            for kind, value in values.items():
                last = self.db.execute(
                    "SELECT value FROM facts WHERE domain = ? AND kind = ? AND source = ? "
                    "ORDER BY id DESC LIMIT 1", (domain, kind, source)).fetchone()
                if last is None or last["value"] != value:
                    self.db.execute(
                        "INSERT INTO facts(domain, kind, value, source, seen_at) "
                        "VALUES (?, ?, ?, ?, ?)", (domain, kind, value, source, seen_at or now()))
                    added += 1
        return added

    def latest(self) -> dict[str, dict[str, str]]:
        """The newest value of every registration and DNS fact, by domain."""
        out: dict[str, dict[str, str]] = defaultdict(dict)
        for r in self.db.execute("SELECT domain, kind, value FROM facts "
                                 "WHERE kind NOT IN ('listed', 'level') ORDER BY id"):
            out[r["domain"]][r["kind"]] = r["value"]
        return out

    def listings(self) -> dict[str, dict[str, str]]:
        """domain -> {list name: when it was first seen there}."""
        out: dict[str, dict[str, str]] = defaultdict(dict)
        for r in self.db.execute("SELECT domain, source, seen_at FROM facts "
                                 "WHERE kind = 'listed' ORDER BY id"):
            out[r["domain"]].setdefault(r["source"], r["seen_at"])
        return out

    # -- checks --------------------------------------------------------------
    def record_check(self, domain: str, kind: str, outcome: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO checks VALUES (?, ?, ?, ?)",
                            (domain, kind, now(), outcome))

    def checks(self, kind: str) -> dict[str, sqlite3.Row]:
        return {r["domain"]: r for r in
                self.db.execute("SELECT * FROM checks WHERE kind = ?", (kind,))}

    def pause(self, server: str, until: str, reason: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO pauses VALUES (?, ?, ?)",
                            (server, until, reason))

    def paused(self, at: str | None = None) -> dict[str, sqlite3.Row]:
        """Servers that asked us to stop, and until when."""
        return {r["server"]: r for r in
                self.db.execute("SELECT * FROM pauses WHERE until > ?", (at or now(),))}

    def record_list(self, name: str, entries: int, outcome: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO lists VALUES (?, ?, ?, ?)",
                            (name, now(), entries, outcome))

    def last_lists(self) -> dict[str, sqlite3.Row]:
        return {r["name"]: r for r in self.db.execute("SELECT * FROM lists ORDER BY fetched_at")}
