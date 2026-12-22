"""Ashby public Job Postings API: https://developers.ashbyhq.com/docs/public-job-posting-api"""
from __future__ import annotations

from urllib.parse import quote

from jobtrail.models import Job
from jobtrail.text import html_to_text, looks_remote

API = "https://api.ashbyhq.com/posting-api/job-board/{org}"


def fetch(org: str, get_json, **_) -> list[Job]:
    data = get_json(API.format(org=quote(org)))
    jobs = []
    for j in data["jobs"]:
        if j.get("isListed") is False:
            continue
        location = j.get("location") or ""
        jobs.append(Job(
            source="ashby", company=org, external_id=str(j["id"]), title=j["title"].strip(),
            url=j["jobUrl"], location=location,
            remote=bool(j.get("isRemote")) or looks_remote(location),
            description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
            posted_at=(j.get("publishedAt") or "")[:10],
        ))
    return jobs
