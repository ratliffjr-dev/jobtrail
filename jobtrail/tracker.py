"""The application pipeline: which statuses exist and which moves between them are allowed.

    found → tailoring → ready_for_review → applied → interview → offer
                                                └──────────┴────→ rejected
    any active status → withdrawn          withdrawn → found (reopen)

Rules live here; storage lives in store.py. Every allowed move is recorded with a time.
"""
from __future__ import annotations

import difflib

from jobtrail.store import Store

STATUSES = ("found", "tailoring", "ready_for_review", "applied",
            "interview", "offer", "rejected", "withdrawn")

# Where each status may go next. Backward moves are allowed only before you apply,
# because once an application is out, you can't un-send it.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "found":            ("tailoring", "withdrawn"),
    "tailoring":        ("ready_for_review", "found", "withdrawn"),
    "ready_for_review": ("applied", "tailoring", "withdrawn"),
    "applied":          ("interview", "rejected", "withdrawn"),
    "interview":        ("offer", "rejected", "withdrawn"),
    "offer":            ("withdrawn",),          # you declined it
    "rejected":         (),                      # final
    "withdrawn":        ("found",),              # changed your mind
}

ICONS = {"found": "🔍", "tailoring": "🧵", "ready_for_review": "👀", "applied": "📨",
         "interview": "🤝", "offer": "🎉", "rejected": "❌", "withdrawn": "🚪"}


class TrackerError(ValueError):
    """A move was refused. The message says why and what is allowed instead."""


def check_status(name: str) -> str:
    name = name.strip().lower().replace("-", "_").replace(" ", "_")
    if name in STATUSES:
        return name
    guess = difflib.get_close_matches(name, STATUSES, n=1, cutoff=0.6)
    hint = f" Did you mean '{guess[0]}'?" if guess else ""
    raise TrackerError(f"Unknown status '{name}'.{hint} Statuses: {', '.join(STATUSES)}")


def allowed(status: str) -> tuple[str, ...]:
    return TRANSITIONS[status]


def move(store: Store, ref: int, to: str, note: str = ""):
    """Move job #ref to a new status. Returns (job_row, from_status, to_status, time)."""
    to = check_status(to)
    job = store.by_ref(ref)
    if job is None:
        raise TrackerError(f"No job #{ref}. See: jobtrail jobs --profile <name>")
    current = job["status"]
    if to == current:
        raise TrackerError(f"#{ref} is already {current}.")
    if to not in TRANSITIONS[current]:
        options = ", ".join(TRANSITIONS[current]) or "nothing (it's final)"
        raise TrackerError(
            f"Can't move #{ref} from {current} to {to}. From {current} you can go to: {options}."
        )
    at = store.set_status(job["id"], current, to, note.strip())
    return job, current, to, at
