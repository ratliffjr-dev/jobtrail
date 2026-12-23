"""Local SQLite storage for fetched jobs (git-ignored, under data/).

Ticket 1 stores listings and prevents duplicates. Ticket 3 adds application statuses and a
history of every status change. A job with no application row is simply "found".
New tables are created with IF NOT EXISTS, so an existing database upgrades itself.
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

CREATE TABLE IF NOT EXISTS applications (
    job_id      TEXT PRIMARY KEY REFERENCES jobs(id),
    status      TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id          INTEGER PRIMARY KEY,
    job_id      TEXT NOT NULL REFERENCES jobs(id),
    from_status TEXT NOT NULL,
    to_status   TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_job ON history(job_id);
"""

TRACKED = """
SELECT j.rowid AS ref, j.*, COALESCE(a.status, 'found') AS status,
       COALESCE(a.updated_at, j.first_seen) AS updated_at
FROM jobs j LEFT JOIN applications a ON a.job_id = j.id
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path, now=_now):
        self.now = now                     # swappable clock, so tests get fixed times
        self.path = Path(path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def save(self, profile: str, jobs: Iterable[Job]) -> tuple[int, int]:
        """Insert new jobs, refresh last_seen on known ones. Returns (new, already_seen)."""
        new = seen = 0
        now = self.now()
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

    # ---- Ticket 3: tracker -----------------------------------------------------------

    def ref_of(self, job_id: str) -> int | None:
        row = self.db.execute("SELECT rowid FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return row[0] if row else None

    def by_ref(self, ref: int) -> sqlite3.Row | None:
        """One job with its current status, by the # that `jobtrail jobs` shows."""
        return self.db.execute(TRACKED + " WHERE j.rowid = ?", (ref,)).fetchone()

    def set_status(self, job_id: str, from_status: str, to_status: str, note: str = "") -> str:
        """Record a status change and its history entry together (one transaction)."""
        at = self.now()
        with self.db:
            self.db.execute(
                "INSERT INTO applications (job_id, status, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(job_id) DO UPDATE SET"
                " status = excluded.status, updated_at = excluded.updated_at",
                (job_id, to_status, at),
            )
            self.db.execute(
                "INSERT INTO history (job_id, from_status, to_status, note, at) VALUES (?, ?, ?, ?, ?)",
                (job_id, from_status, to_status, note, at),
            )
        return at

    def history(self, job_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM history WHERE job_id = ? ORDER BY at, id", (job_id,)
        ).fetchall()

    def tracked(self, profile: str | None = None, status: str | None = None) -> list[sqlite3.Row]:
        """Jobs with their status, most recently changed first. Filters are optional."""
        where, args = [], []
        if profile:
            where.append("j.profile = ?")
            args.append(profile)
        if status:
            where.append("COALESCE(a.status, 'found') = ?")
            args.append(status)
        # Only fixed SQL fragments are joined here; every value goes in as a ? parameter.
        sql = TRACKED + (" WHERE " + " AND ".join(where) if where else "")  # noqa: S608
        return self.db.execute(sql + " ORDER BY updated_at DESC, j.title", args).fetchall()

    def counts(self, profile: str | None = None) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in self.tracked(profile):
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        return counts

    def close(self) -> None:
        self.db.close()
