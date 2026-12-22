"""Greenhouse public Job Board API: https://developers.greenhouse.io/job-board.html"""
from __future__ import annotations

from urllib.parse import quote

from jobtrail.models import Job
from jobtrail.text import html_to_text, looks_remote

API = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"


def fetch(board: str, get_json, **_) -> list[Job]:
    data = get_json(API.format(board=quote(board)))
    jobs = []
    for j in data["jobs"]:
        location = (j.get("location") or {}).get("name", "")
        description = html_to_text(j.get("content"))
        jobs.append(Job(
            source="greenhouse", company=board, external_id=str(j["id"]), title=j["title"].strip(),
            url=j["absolute_url"], location=location, remote=looks_remote(location, j["title"]),
            description=description, posted_at=(j.get("updated_at") or "")[:10],
        ))
    return jobs
