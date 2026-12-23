"""Manual job entry: add a posting jobtrail doesn't fetch, by pasting it in yourself.

Rule 2 still holds: jobtrail never downloads the page at the URL. You paste the
description; the URL is stored only as the link you'll apply through. Tracking
parameters (utm_*) are stripped from it before saving.
"""
from __future__ import annotations

import hashlib
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from jobtrail.models import Job
from jobtrail.profiles import ProfileError, load_profile
from jobtrail.store import Store
from jobtrail.text import looks_remote

MAX_DESCRIPTION = 50_000          # a long posting is ~10k characters; this stops accidental pastes


class ManualError(ValueError):
    """The entry can't be saved. The message lists every problem."""


def clean_url(url: str) -> str:
    """Drop utm_* tracking parameters and the #fragment; keep everything else as given."""
    parts = urlparse(url.strip())
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    query = [(k, v) for k, v in pairs if not k.lower().startswith("utm_")]
    return urlunparse(parts._replace(query=urlencode(query), fragment=""))


def clean_text(text: str) -> str:
    """Tidy a pasted description: trim each line, collapse runs of blank lines."""
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    out: list[str] = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()


def make_job(title: str, company: str, url: str, description: str = "",
             location: str = "", remote: bool | None = None) -> Job:
    title, company, location = " ".join(title.split()), " ".join(company.split()), " ".join(location.split())
    description = clean_text(description or "")
    errors = []
    if not title:
        errors.append("title: required")
    if not company:
        errors.append("company: required")
    parts = urlparse(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        errors.append("url: required, the full link to the posting (starting with https://)")
    if len(description) > MAX_DESCRIPTION:
        errors.append(f"description: too long ({len(description):,} characters; max {MAX_DESCRIPTION:,})")
    if errors:
        raise ManualError("Can't add this job:\n  - " + "\n  - ".join(errors))
    link = clean_url(url)
    if remote is None:
        remote = looks_remote(location, title)
    return Job(
        source="manual",
        company=company,
        external_id=hashlib.sha256(link.encode()).hexdigest()[:16],    # same link = same job
        title=title,
        url=link,
        location=location,
        remote=remote,
        description=description,
        posted_at=date.today().isoformat(),                          # the day you added it
    )


def add(store: Store, profile: str, job: Job) -> tuple[int, bool]:
    """Save a manual job under a profile. Returns (its #, True if new / False if already stored)."""
    try:
        load_profile(profile)
    except ProfileError as exc:
        raise ManualError(str(exc)) from exc
    new, _ = store.save(profile, [job])
    return store.ref_of(job.id), bool(new)
