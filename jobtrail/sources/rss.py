"""RSS 2.0 job feeds (e.g. We Work Remotely). Parsed with defusedxml, since feeds are untrusted input."""
from __future__ import annotations

import hashlib
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from defusedxml import ElementTree

from jobtrail.models import Job
from jobtrail.text import html_to_text, looks_remote


def _date(raw: str | None) -> str:
    try:
        return parsedate_to_datetime(raw).date().isoformat() if raw else ""
    except (TypeError, ValueError):
        return ""


def fetch(url: str, get_text, **_) -> list[Job]:
    root = ElementTree.fromstring(get_text(url))
    feed = urlparse(url).netloc.removeprefix("www.")
    jobs = []
    for item in root.iter("item"):
        raw_title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not raw_title or not link:
            continue
        # Many job feeds use "Company: Job title"
        company, sep, title = raw_title.partition(": ")
        if not sep:
            company, title = feed, raw_title
        guid = item.findtext("guid") or link
        region = item.findtext("region") or ""
        jobs.append(Job(
            source="rss", company=company.strip(), external_id=hashlib.sha1(guid.encode()).hexdigest()[:16],  # noqa: S324
            title=title.strip(), url=link, location=region,
            remote=looks_remote(region, raw_title) or "remote" in feed,
            description=html_to_text(item.findtext("description")), posted_at=_date(item.findtext("pubDate")),
        ))
    return jobs
