"""Local SQLite storage for fetched jobs (git-ignored, under data/).

Ticket 1 stores listings and prevents duplicates. Ticket 3 adds statuses and history.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from jobtrail.models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    profile     TEXT NOT NULL,
    source      TEXT NOT NULL,
    company     TEXT NOT NULL,
    title       TEXT NOT NULL,
    url         TEXT NOT NULL,
    location    TEXT,
    remote      INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    posted_at   TEXT,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_profile ON jobs(profile);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def save(self, profile: str, jobs: Iterable[Job]) -> tuple[int, int]:
        """Insert new jobs, refresh last_seen on known ones. Returns (new, already_seen)."""
        new = seen = 0
        now = _now()
        with self.db:
            for j in jobs:
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO jobs (id, profile, source, company, title, url, location, remote,"
                    " description, posted_at, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (j.id, profile, j.source, j.company, j.title, j.url, j.location, int(j.remote),
                     j.description, j.posted_at, now, now),
                )
                if cur.rowcount:
                    new += 1
                else:
                    seen += 1
                    self.db.execute("UPDATE jobs SET last_seen = ? WHERE id = ?", (now, j.id))
        return new, seen

    def jobs(self, profile: str) -> list[sqlite3.Row]:
        """Stored jobs, newest first. `ref` is a short number to pick a job by (SQLite's rowid)."""
        return self.db.execute(
            "SELECT rowid AS ref, * FROM jobs WHERE profile = ? ORDER BY posted_at DESC, title", (profile,)
        ).fetchall()

    def job(self, profile: str, ref: int) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT rowid AS ref, * FROM jobs WHERE profile = ? AND rowid = ?", (profile, ref)
        ).fetchone()

    def close(self) -> None:
        self.db.close()
