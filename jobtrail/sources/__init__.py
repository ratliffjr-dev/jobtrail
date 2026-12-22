"""Adapters for public job-board APIs and feeds (rule 2: no scraping).

Each adapter takes a board name and an HTTP getter, and returns a list of Job.
`fetch_all` runs every source in a profile, and a failing source never stops the rest.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from jobtrail import http
from jobtrail.models import Job
from jobtrail.profiles import RoleProfile
from jobtrail.sources import ashby, greenhouse, lever, rss

ADAPTERS: dict[str, Callable[..., list[Job]]] = {
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "ashby": ashby.fetch,
    "rss": rss.fetch,
}


@dataclass
class SourceResult:
    kind: str
    name: str
    total: int = 0
    matched: list[Job] = field(default_factory=list)
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


def _word(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", re.IGNORECASE)


def title_matches(title: str, profile: RoleProfile) -> bool:
    """Keep jobs whose title contains a target title and none of the excluded seniority words."""
    t = title.lower()
    if not any(variant.lower() in t for variant in profile.titles):
        return False
    return not any(_word(x).search(title) for x in profile.exclude_titles)


def fetch_all(profile: RoleProfile, get_json=None, get_text=None) -> list[SourceResult]:
    get_json = get_json or http.get_json   # looked up at call time, so tests can swap them
    get_text = get_text or http.get_text
    results: list[SourceResult] = []
    for kind, names in profile.sources.items():
        adapter = ADAPTERS[kind]
        for name in names:
            result = SourceResult(kind, name)
            try:
                jobs = adapter(name, get_json=get_json, get_text=get_text)
                result.total = len(jobs)
                result.matched = [j for j in jobs if title_matches(j.title, profile)]
            except http.FetchError as exc:
                result.error = str(exc)
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                result.error = f"unexpected response shape ({type(exc).__name__}: {exc})"
            results.append(result)
    return results
