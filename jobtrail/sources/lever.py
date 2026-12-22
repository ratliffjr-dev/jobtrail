"""Lever public Postings API: https://github.com/lever/postings-api"""
from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote

from jobtrail.models import Job
from jobtrail.text import looks_remote

API = "https://api.lever.co/v0/postings/{company}?mode=json"


def fetch(company: str, get_json, **_) -> list[Job]:
    data = get_json(API.format(company=quote(company)))
    jobs = []
    for p in data:
        cats = p.get("categories") or {}
        location = cats.get("location") or ""
        created = p.get("createdAt")
        posted = datetime.fromtimestamp(created / 1000, tz=UTC).date().isoformat() if created else ""
        jobs.append(Job(
            source="lever", company=company, external_id=p["id"], title=p["text"].strip(),
            url=p["hostedUrl"], location=location,
            remote=p.get("workplaceType") == "remote" or looks_remote(location),
            description=(p.get("descriptionPlain") or "") + " " + (p.get("additionalPlain") or ""),
            posted_at=posted,
        ))
    return jobs
