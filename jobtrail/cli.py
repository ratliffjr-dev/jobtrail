"""Command line entry point: `jobtrail <command>`."""
from __future__ import annotations

import argparse
import sys

from jobtrail import config, sources
from jobtrail.keywords import frequency
from jobtrail.profiles import ProfileError, list_profiles, load_profile
from jobtrail.store import Store


def _profile_or_exit(name: str):
    try:
        return load_profile(name)
    except ProfileError as exc:
        print(f"✗ {exc}")
        raise SystemExit(1) from exc


def _store() -> Store:
    return Store(config.data_dir() / "jobtrail.db")


def cmd_profiles(args) -> int:
    names = [args.show] if args.show else list_profiles()
    if not names:
        print("No profiles found in profiles/.")
        return 1
    status = 0
    for name in names:
        try:
            p = load_profile(name)
        except ProfileError as exc:
            print(f"✗ {exc}")
            status = 1
            continue
        print(f"✓ {p.name}: {p.display_name}  ({len(p.keywords)} keywords, "
              f"{sum(len(v) for v in p.sources.values())} sources)")
        if args.show:
            print(f"  titles: {', '.join(p.titles)}")
            for cat in p.categories:
                terms = ", ".join(f"{k.term}({k.weight})" for k in p.keywords_in(cat))
                print(f"  {cat}: {terms}")
    return status


def cmd_fetch(args) -> int:
    profile = _profile_or_exit(args.profile)
    count = sum(len(v) for v in profile.sources.values())
    print(f"Fetching jobs for {profile.display_name} from {count} sources...")
    results = sources.fetch_all(profile)
    store = _store()
    total_new = total_seen = 0
    for r in results:
        label = f"{r.kind}/{r.name}"
        if not r.ok:
            print(f"  ✗ {label:<55} skipped: {r.error}")
            continue
        new, seen = store.save(profile.name, r.matched)
        total_new += new
        total_seen += seen
        print(f"  ✓ {label:<55} {len(r.matched):>3} matching of {r.total:>4}  ({new} new)")
    store.close()
    failed = sum(1 for r in results if not r.ok)
    print(f"\n{total_new} new jobs, {total_seen} already seen. {failed} source(s) skipped.")
    return 0


def cmd_jobs(args) -> int:
    profile = _profile_or_exit(args.profile)
    store = _store()
    rows = store.jobs(profile.name)
    store.close()
    if not rows:
        print(f"No jobs stored for {profile.name}. Run: jobtrail fetch --profile {profile.name}")
        return 0
    for row in rows[: args.limit]:
        where = "Remote" if row["remote"] else (row["location"] or "-")
        date = row["posted_at"] or " " * 10
        print(f"  {date}  {row['company'][:18]:<18} {row['title'][:55]:<55} {where[:25]}")
    shown = f" (showing {args.limit})" if len(rows) > args.limit else ""
    print(f"\n{len(rows)} jobs stored for {profile.name}{shown}")
    return 0


def cmd_keywords(args) -> int:
    profile = _profile_or_exit(args.profile)
    store = _store()
    texts = [f"{r['title']} {r['description']}" for r in store.jobs(profile.name)]
    store.close()
    if not texts:
        print(f"No jobs stored yet. Run: jobtrail fetch --profile {profile.name}")
        return 0
    print(f"Keyword frequency across {len(texts)} {profile.display_name} postings\n")
    print(f"  {'keyword':<26}{'weight':>6}{'postings':>10}{'%':>7}   note")
    for f in frequency(texts, profile.keywords):
        term = f.keyword.term[:25]
        print(f"  {term:<26}{f.keyword.weight:>6}{f.postings:>10}{f.percent:>6.0f}%   {f.suggestion}")
    return 0


def main(argv: list[str] | None = None) -> int:
    config.load_dotenv()
    parser = argparse.ArgumentParser(prog="jobtrail", description="Local-first job search assistant.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("profiles", help="list and validate role profiles")
    p.add_argument("--show", metavar="NAME", help="show one profile's titles and keywords")
    p.set_defaults(func=cmd_profiles)

    p = sub.add_parser("fetch", help="pull new listings from the profile's public job boards")
    p.add_argument("--profile", required=True)
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("jobs", help="list stored jobs for a profile")
    p.add_argument("--profile", required=True)
    p.add_argument("--limit", type=int, default=25)
    p.set_defaults(func=cmd_jobs)

    p = sub.add_parser("keywords", help="how often each profile keyword appears in stored postings")
    p.add_argument("--profile", required=True)
    p.set_defaults(func=cmd_keywords)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
