"""Command line entry point: `jobtrail <command>`."""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from jobtrail import ai, ats, builder, config, http, manual, packet, sources, tracker
from jobtrail import resume as res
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


def print_ats(r: ats.Report) -> None:
    """The ATS view, compact: levels, coverage, title, then knockouts to check."""
    got, total = r.required
    target = f' ("{r.title_target}")' if r.title_match != "none" and r.title_target else ""
    print("\nATS view (best guess from the posting's wording; a recruiter decides):")
    print(f"  hard skills {r.hard_skills}%  ·  required {got}/{total}  ·  "
          f"title {packet.TITLE_MARK[r.title_match]}{target}")
    for level in ("required", "mentioned", "preferred"):
        items = r.by_level(level)
        if items:
            shown = ", ".join(f"{a.mark} {a.keyword.term}" + (f" (via {a.via})" if a.via else "")
                              for a in items)
            print(f"  {ats.LEVELS[level]} {level:<9} {shown}")
    if r.knockouts:
        print("  ⚠️  knockouts to check yourself:")
        for k in r.knockouts:
            print(f'     {k.kind}: "{k.quote}"')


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
    title, _, body = text.partition("\n")
    print_ats(ats.report(title, body, profile.keywords, result, profile.titles))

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
        print(f"         covers: {packet.covers_text(pick)}")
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


# ---- Ticket 3: tracker -----------------------------------------------------------------

def _when(iso: str) -> str:
    """Stored times are UTC; show them in this computer's local time."""
    return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")


def _label(status: str) -> str:
    return f"{tracker.ICONS[status]} {status}"


def cmd_status(args) -> int:
    store = _store()
    counts = store.counts(args.profile)
    store.close()
    total = sum(counts.values())
    scope = args.profile or "all profiles"
    if not total:
        print(f"No jobs stored for {scope}. Run: jobtrail fetch --profile <name>")
        return 0
    print(f"Pipeline for {scope} ({total} jobs)\n")
    for status in tracker.STATUSES:
        print(f"  {_label(status):<20}{counts.get(status, 0):>5}")
    print("\nMove a job with: jobtrail move <#> <status>   ·   see one with: jobtrail history <#>")
    return 0


def cmd_move(args) -> int:
    store = _store()
    try:
        job, old, new, _ = tracker.move(store, args.ref, args.status, args.note or "")
    except tracker.TrackerError as exc:
        print(f"✗ {exc}")
        return 1
    finally:
        store.close()
    print(f"✓ #{args.ref} {job['title']} at {job['company']}: {old} → {_label(new)}")
    if args.note:
        print(f'  note: "{args.note.strip()}"')
    nxt = tracker.allowed(new)
    print(f"  next: {', '.join(nxt)}" if nxt else "  This status is final.")
    return 0


def cmd_list(args) -> int:
    status = None
    if args.status:
        try:
            status = tracker.check_status(args.status)
        except tracker.TrackerError as exc:
            print(f"✗ {exc}")
            return 1
    store = _store()
    rows = store.tracked(args.profile, status)
    store.close()
    if not status:
        rows = [r for r in rows if r["status"] != "found"]      # default: only jobs you've acted on
    if not rows:
        what = f"in {status}" if status else "tracked yet"
        print(f"No jobs {what}. Start one with: jobtrail move <#> tailoring")
        return 0
    for r in rows[: args.limit]:
        print(f"  #{r['ref']:<4} {_label(r['status']):<20} {_when(r['updated_at'])}  "
              f"{r['company'][:18]:<18} {r['title'][:50]}")
    shown = f" (showing {args.limit})" if len(rows) > args.limit else ""
    print(f"\n{len(rows)} job(s){shown}")
    return 0


def cmd_history(args) -> int:
    store = _store()
    job = store.by_ref(args.ref)
    events = store.history(job["id"]) if job else []
    store.close()
    if job is None:
        print(f"✗ No job #{args.ref}. See: jobtrail jobs --profile <name>")
        return 1
    print(f"#{args.ref}  {job['title']} at {job['company']}")
    print(f"     {job['url']}")
    print(f"     now: {_label(job['status'])}\n")
    print(f"  {_when(job['first_seen'])}  {_label('found')} (fetched from {job['source']})")
    for e in events:
        note = f'   "{e["note"]}"' if e["note"] else ""
        print(f"  {_when(e['at'])}  {e['from_status']} → {_label(e['to_status'])}{note}")
    return 0


# ---- Ticket 4: review packet and local web app -------------------------------------------

def cmd_packet(args) -> int:
    store = _store()
    try:
        job = store.by_ref(args.ref)
        if job is None:
            print(f"✗ No job #{args.ref}. See: jobtrail jobs --profile <name>")
            return 1
        try:
            profile = load_profile(job["profile"])
            bank = load_bullets(args.bullets)
        except (ProfileError, BulletError) as exc:
            print(f"✗ {exc}")
            return 1
        rephrase, note = ai.rephraser(args.ai)
        if note:
            print(f"! {note}")
        if rephrase:
            print("Asking local AI for suggestions (the first one can take ~30s)...")
        p = packet.build(job, profile, bank, top=args.top, rephrase=rephrase)
        path = packet.write(p, config.data_dir() / "packets")
        steps = packet.to_ready(store, args.ref)
    finally:
        store.close()
    print(f"✓ Packet for #{args.ref} {job['title']} at {job['company']}")
    print(f"  match: {p.percent}% of keyword weight · {len(p.bullets)} bullets · {len(p.gaps)} gaps")
    if p.ai_note:
        print(f"! {p.ai_note}")
    print(f"  file:  {path}")
    for step in steps:
        print(f"  status: {step}")
    print("  Next: read it, apply yourself on the company's site, then:"
          f" jobtrail move {args.ref} applied")
    return 0


def cmd_add(args) -> int:
    if args.file:
        try:
            description = Path(args.file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"✗ Can't read {args.file}: {exc.strerror}")
            return 1
    elif args.description is not None:
        description = args.description
    elif sys.stdin.isatty():
        print("Paste the job description, then press Enter and Ctrl+D (or Ctrl+D twice) to finish:")
        description = sys.stdin.read()
    else:
        description = sys.stdin.read()          # piped in: cat posting.txt | jobtrail add ...
    try:
        job = manual.make_job(args.title, args.company, args.url, description,
                              args.location or "", True if args.remote else None)
        store = _store()
        try:
            ref, new = manual.add(store, args.profile, job)
        finally:
            store.close()
    except manual.ManualError as exc:
        print(f"✗ {exc}")
        return 1
    if new:
        print(f"✓ Added #{ref} {job.title} at {job.company} (manual, {args.profile})")
    else:
        print(f"• Already stored as #{ref} {job.title} at {job.company} (same link)")
    if not job.description:
        print("  ! No description saved, so tailoring has nothing to match. Re-add with --file.")
    print(f"  link: {job.url}")
    print(f"  next: jobtrail tailor --profile {args.profile} --job {ref}   ·   jobtrail packet {ref}")
    return 0


def print_built(t: builder.Tailored, path) -> None:
    """What went into a tailored resume, and anything you should know before sending it."""
    got, total = t.ats.required
    print(f"  file: {path}")
    print(f"  ATS on the finished resume: hard skills {t.ats.hard_skills}%  ·  required {got}/{total}  ·  "
          f"title {packet.TITLE_MARK[t.ats.title_match]}")
    for s in t.experience + t.projects:
        extra = f" ({s.left_out} left out)" if s.left_out else ""
        print(f"  {s.role.title or s.role.company}: {len(s.lines)} bullet(s){extra}")
    if t.skills_asked:
        print(f"  skills: {t.skills_asked} the posting asks for moved to the front")
    for note in t.fit_notes:
        print(f"  one page: {note}")
    for text in t.duplicates:
        print(f'  left out a near-copy of another bullet: "{text[:70]}"')
    if t.unmatched:
        print(f"  ! {len(t.unmatched)} bullet(s) aren't tied to a role or project in resume.yml, so they "
              "weren't used. Set their from: to \"Company, Title\" or a project name:")
        for b in t.unmatched[:5]:
            print(f'     - "{b.text[:70]}"' + (f"  (from: {b.context})" if b.context else ""))
    if t.ai_note:
        print(f"  ! {t.ai_note}")
    if any(t.tally.values()):
        n = t.tally
        print(f"  🤖 AI: {n['use']} ✅ applied · {n['check']} ⚠️ kept your original · "
              f"{n['blocked']} 🛑 blocked")
        for line in t.suggestions:
            print(f'     ⚠️  suggestion: "{line.review.candidate}"')
            print(f"         {'; '.join(line.review.warnings)}")


def cmd_resume(args) -> int:
    store = _store()
    job = store.by_ref(args.ref)
    store.close()
    if job is None:
        print(f"✗ No job #{args.ref}. See: jobtrail jobs --profile <name>")
        return 1
    try:
        profile = load_profile(job["profile"])
        details = res.load_resume(args.resume)
        bank = load_bullets(args.bullets)
    except (ProfileError, res.ResumeError, BulletError) as exc:
        print(f"✗ {exc}")
        return 1
    rephrase, note = ai.rephraser(args.ai)
    if note:
        print(f"! {note}")
    if rephrase:
        print("Asking local AI to tighten the picked bullets (the first one can take ~30s)...")
    t = builder.build(job, profile, details, bank, per_role=args.per_role, rephrase=rephrase)
    from jobtrail import pdf  # fpdf2 loads only when a PDF is made
    path = pdf.write(t, config.data_dir() / "resumes")
    print(f"✓ Tailored resume for #{args.ref} {job['title']} at {job['company']}")
    print_built(t, path)
    print("  Read it before sending. jobtrail never submits anything.")
    return 0


def cmd_web(args) -> int:
    from jobtrail.web import HOST, create_app  # Flask loads only when the web app is used

    os.environ.setdefault("FLASK_SKIP_DOTENV", "1")   # jobtrail reads .env itself; skip Flask's tip
    app = create_app(bullets_path=args.bullets)
    print(f"jobtrail web: http://{HOST}:{args.port}  (this computer only; Ctrl+C to stop)")
    app.run(host=HOST, port=args.port, debug=False)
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

    p = sub.add_parser("status", help="how many jobs are in each stage of your pipeline")
    p.add_argument("--profile", help="only this profile (default: all)")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("move", help="move a job to a new status (allowed moves only)")
    p.add_argument("ref", type=int, metavar="#", help="the job's # from `jobtrail jobs`")
    p.add_argument("status", help=", ".join(tracker.STATUSES))
    p.add_argument("--note", help="why, who, or what's next, saved in the history")
    p.set_defaults(func=cmd_move)

    p = sub.add_parser("list", help="jobs you're tracking, most recently changed first")
    p.add_argument("--status", help="only this status (default: everything except found)")
    p.add_argument("--profile", help="only this profile (default: all)")
    p.add_argument("--limit", type=int, default=25)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("history", help="one job's timeline: every status change, with times")
    p.add_argument("ref", type=int, metavar="#")
    p.set_defaults(func=cmd_history)

    p = sub.add_parser("packet", help="write a review packet for one job and mark it ready_for_review")
    p.add_argument("ref", type=int, metavar="#")
    p.add_argument("--bullets", metavar="PATH", help="bullet bank (default: profiles/local/bullets.yml)")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--ai", action="store_true", help="add reviewed AI suggestions from local Ollama")
    p.set_defaults(func=cmd_packet)

    p = sub.add_parser("add", help="add a job by hand (you paste the description; nothing is fetched)")
    p.add_argument("--profile", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--company", required=True)
    p.add_argument("--url", required=True, help="the posting's link (stored as a link only)")
    p.add_argument("--location", help="e.g. Remote, or Baltimore, MD")
    p.add_argument("--remote", action="store_true", help="mark it remote")
    text = p.add_mutually_exclusive_group()
    text.add_argument("--file", metavar="PATH", help="read the description from a text file")
    text.add_argument("--description", metavar="TEXT", help="the description as one argument")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("resume", help="build a tailored resume PDF for one job from your real details")
    p.add_argument("ref", type=int, metavar="#")
    p.add_argument("--ai", action="store_true", help="let local AI tighten bullets (only ✅ ones are used)")
    p.add_argument("--per-role", type=int, default=4, help="most bullets per role (default 4)")
    p.add_argument("--resume", metavar="PATH", help="resume details (default: profiles/local/resume.yml)")
    p.add_argument("--bullets", metavar="PATH", help="bullet bank (default: profiles/local/bullets.yml)")
    p.set_defaults(func=cmd_resume)

    p = sub.add_parser("web", help="open the local web app (binds to 127.0.0.1 only)")
    p.add_argument("--port", type=int, default=5000)
    p.add_argument("--bullets", metavar="PATH", help="bullet bank (default: profiles/local/bullets.yml)")
    p.set_defaults(func=cmd_web)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
