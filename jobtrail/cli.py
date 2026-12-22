"""Command line entry point: `jobtrail <command>`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from jobtrail import ai, config, http, sources
from jobtrail.bullets import BulletError, load_bullets
from jobtrail.keywords import frequency
from jobtrail.profiles import ProfileError, list_profiles, load_profile
from jobtrail.review import VERDICTS, review
from jobtrail.store import Store
from jobtrail.tailor import tailor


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
        print(f"  #{row['ref']:<4} {date}  {row['company'][:18]:<18} {row['title'][:55]:<55} {where[:25]}")
    shown = f" (showing {args.limit})" if len(rows) > args.limit else ""
    print(f"\n{len(rows)} jobs stored for {profile.name}{shown}. Tailor one with: jobtrail tailor --job <#>")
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


def _posting(args, profile) -> tuple[str, str] | None:
    """(heading, text) for the job to tailor to: a stored job by #, or a text file."""
    if args.file:
        try:
            return f"posting in {args.file}", Path(args.file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"✗ Can't read {args.file}: {exc.strerror}")
            return None
    store = _store()
    row = store.job(profile.name, args.job)
    store.close()
    if row is None:
        print(f"✗ No job #{args.job} for {profile.name}. See: jobtrail jobs --profile {profile.name}")
        return None
    return f"{row['title']} at {row['company']} (#{row['ref']})", f"{row['title']}\n{row['description']}"


def cmd_tailor(args) -> int:
    profile = _profile_or_exit(args.profile)
    try:
        bullets = load_bullets(args.bullets)
    except BulletError as exc:
        print(f"✗ {exc}")
        return 1
    posting = _posting(args, profile)
    if posting is None:
        return 1
    heading, text = posting
    result = tailor(text, profile.keywords, bullets, top=args.top)

    print(f"Tailoring for: {heading}")
    if not result.asked:
        print("The posting mentions none of this profile's keywords. Is it the right profile?")
        return 0
    print("Posting asks for: " + ", ".join(f"{k.term}({k.weight})" for k in result.asked))

    url, model = ai.settings()
    use_ai = args.ai
    if use_ai and not url:
        print("\n! --ai needs OLLAMA_URL in .env. Using keyword-only tailoring.")
        use_ai = False

    print(f"\nYour strongest bullets ({len(result.picks)} of {len(bullets)}; "
          "score = total weight of the posting keywords each one shows):")
    if not result.picks:
        print("  None of your bullets show this posting's keywords.")
    tally = {"use": 0, "check": 0, "blocked": 0}
    for n, pick in enumerate(result.picks, 1):
        print(f"  {n}. [{pick.score}] {pick.bullet.text}")
        print(f"         covers: {', '.join(k.term for k in pick.covers)}")
        if not use_ai:
            continue
        try:
            candidate = ai.rephrase(pick.bullet.text, [k.term for k in pick.covers], url, model)
        except http.FetchError as exc:
            print(f"\n! Local AI unavailable ({exc}). Continuing keyword-only.")
            use_ai = False
            continue
        verdict = review(pick.bullet.text, candidate, profile.keywords, pick.covers)
        tally[verdict.verdict] += 1
        print(f"     🤖 {verdict.candidate}")
        label = f"{verdict.emoji} {verdict.verdict}"
        lines = verdict.blocks or verdict.warnings
        print(f"        {label}" + (f": {lines[0]}" if lines else ""))
        for line in lines[1:]:
            print(f"        {' ' * (len(verdict.verdict) + 5)}{line}")
        for note in verdict.notes:
            print(f"        ℹ️  {note}")
        print(f"        → {verdict.advice}")

    if any(tally.values()):
        print("\n🤖 AI review: " + " · ".join(f"{n} {VERDICTS[v]} {v}" for v, n in tally.items()))
        print("   The AI suggests. You decide: nothing goes on a resume without your own read.")

    if result.gaps:
        print("\nGaps: the posting asks for these, and none of your bullets show them:")
        print("  " + ", ".join(f"{k.term}({k.weight})" for k in result.gaps))
        print("  Only add a bullet for one if you have the real experience.")
    else:
        print("\nNo gaps: your bullets cover every keyword this posting asks for.")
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

    p = sub.add_parser("tailor", help="pick and (optionally) rephrase your real bullets for one job")
    p.add_argument("--profile", required=True)
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--job", type=int, metavar="#", help="a stored job's # from `jobtrail jobs`")
    which.add_argument("--file", metavar="PATH", help="a job posting saved as a text file")
    p.add_argument("--bullets", metavar="PATH", help="bullet bank (default: profiles/local/bullets.yml)")
    p.add_argument("--top", type=int, default=5, help="how many bullets to pick (default 5)")
    p.add_argument("--ai", action="store_true", help="rephrase with local Ollama, then review each rewrite")
    p.set_defaults(func=cmd_tailor)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
