"""The one shape every job takes, no matter which board it came from."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Job:
    source: str            # greenhouse | lever | ashby | rss
    company: str
    external_id: str       # the board's own id for the posting
    title: str
    url: str               # link to the real posting (where a person applies)
    location: str = ""
    remote: bool = False
    description: str = ""  # plain text, HTML stripped
    posted_at: str = ""    # ISO 8601 date when the board provides one

    @property
    def id(self) -> str:
        """Stable id across fetches: the same posting always gets the same id."""
        return f"{self.source}:{self.company}:{self.external_id}".lower()
