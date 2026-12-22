import json
from pathlib import Path

import pytest

from jobtrail import http
from jobtrail.profiles import parse_profile
from jobtrail.sources import ashby, fetch_all, greenhouse, lever, rss, title_matches

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text())


def fake_json(mapping):
    """A get_json stand-in: returns recorded data, or raises for 'down' sources."""
    def get(url):
        for key, value in mapping.items():
            if key in url:
                if isinstance(value, Exception):
                    raise value
                return value
        raise http.FetchError(f"HTTP Error 404: Not Found ({url})")
    return get


PROFILE = parse_profile({
    "name": "test",
    "titles": ["DevOps Engineer", "Site Reliability Engineer", "Cloud Engineer", "Platform Engineer"],
    "exclude_titles": ["Director"],
    "keywords": {"core": [{"term": "Terraform", "weight": 3}]},
    "sources": {"greenhouse": ["acme", "downco"], "lever": ["beta"], "ashby": ["gamma"],
                "rss": ["https://weworkremotely.com/feed.rss"]},
})


def test_greenhouse_normalizes_and_strips_html():
    jobs = greenhouse.fetch("acme", get_json=lambda url: load("greenhouse_jobs.json"))
    j = jobs[0]
    assert (j.source, j.company, j.external_id, j.title) == ("greenhouse", "acme", "101", "Senior DevOps Engineer")
    assert j.remote and j.location == "Remote - US" and j.posted_at == "2026-12-10"
    assert "<" not in j.description and "Terraform modules" in j.description
    assert j.id == "greenhouse:acme:101"


def test_lever_uses_workplace_type_and_dates():
    jobs = lever.fetch("beta", get_json=lambda url: load("lever_postings.json"))
    sre, mkt = jobs
    assert sre.remote and not mkt.remote
    assert sre.posted_at == "2025-12-08"
    assert "Linux and Python" in sre.description


def test_ashby_skips_unlisted_postings():
    jobs = ashby.fetch("gamma", get_json=lambda url: load("ashby_jobs.json"))
    assert [j.title for j in jobs] == ["Cloud Engineer"]


def test_rss_splits_company_and_skips_empty_items():
    text = (FIX / "feed.rss").read_text()
    jobs = rss.fetch("https://weworkremotely.com/feed.rss", get_text=lambda url: text)
    assert [(j.company, j.title) for j in jobs] == [("Delta Labs", "DevOps Engineer"),
                                                      ("Epsilon", "Customer Success Lead")]
    assert jobs[0].remote and jobs[0].posted_at == "2026-12-12"
    assert "Docker, Kubernetes" in jobs[0].description


def test_rss_ids_are_stable_across_fetches():
    text = (FIX / "feed.rss").read_text()
    first = rss.fetch("https://weworkremotely.com/feed.rss", get_text=lambda url: text)
    second = rss.fetch("https://weworkremotely.com/feed.rss", get_text=lambda url: text)
    assert [j.id for j in first] == [j.id for j in second]


@pytest.mark.parametrize("title, expected", [
    ("Senior DevOps Engineer", True),
    ("Site Reliability Engineer II", True),
    ("Director, Platform Engineer Org", False),     # excluded seniority word
    ("Account Executive", False),                     # not a target title
])
def test_title_filter(title, expected):
    assert title_matches(title, PROFILE) is expected


def test_fetch_all_keeps_going_when_sources_fail():
    feed = (FIX / "feed.rss").read_text()
    getter = fake_json({"boards/acme": load("greenhouse_jobs.json"), "postings/beta": load("lever_postings.json"),
                        "job-board/gamma": load("ashby_jobs.json")})
    results = {f"{r.kind}/{r.name}": r for r in fetch_all(PROFILE, get_json=getter, get_text=lambda u: feed)}

    assert not results["greenhouse/downco"].ok and "404" in results["greenhouse/downco"].error
    assert [j.title for j in results["greenhouse/acme"].matched] == ["Senior DevOps Engineer"]
    assert results["greenhouse/acme"].total == 3
    assert [j.title for j in results["lever/beta"].matched] == ["Site Reliability Engineer"]
    assert [j.title for j in results["ashby/gamma"].matched] == ["Cloud Engineer"]
    assert [j.title for j in results["rss/https://weworkremotely.com/feed.rss"].matched] == ["DevOps Engineer"]


def test_fetch_all_reports_unexpected_response_shape():
    profile = parse_profile({**{"name": "t", "titles": ["X"], "keywords": {"c": [{"term": "y", "weight": 1}]}},
                             "sources": {"greenhouse": ["weird"]}})
    [result] = fetch_all(profile, get_json=lambda url: {"unexpected": True})
    assert not result.ok and "unexpected response shape" in result.error


def test_fetch_all_reports_empty_board():
    profile = parse_profile({"name": "t", "titles": ["X"], "keywords": {"c": [{"term": "y", "weight": 1}]},
                             "sources": {"greenhouse": ["empty"]}})
    [result] = fetch_all(profile, get_json=lambda url: {"jobs": []})
    assert result.ok and result.total == 0 and result.matched == []
