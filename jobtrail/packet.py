"""Review packet: everything for one application in one place. This is where automation stops.

A packet holds the job summary and the link to the real posting, the match score, keyword
coverage and gaps, each picked bullet next to its original (and the reviewed AI suggestion,
if one was asked for), and a pre-submit checklist. A person reads it and applies themselves.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from jobtrail import ats, http, tracker
from jobtrail.bullets import Bullet
from jobtrail.profiles import Keyword, RoleProfile
from jobtrail.review import Review, review
from jobtrail.store import Store
from jobtrail.tailor import Scored, tailor

CHECKLIST = (
    "Every bullet is true, and you can talk about it in an interview",
    "AI suggestions marked ⚠️ or 🛑 were checked against your original",
    "Your resume uses the posting's words only for skills you really have",
    "Gaps: decide whether to address them honestly, or skip this job",
    "Contact info, links and dates on your resume are current",
    "You submit it yourself, on the company's own site (link above)",
)

Rephrase = Callable[[str, Sequence[str]], str]     # (bullet, focus keywords) -> candidate


@dataclass(frozen=True)
class PacketBullet:
    pick: Scored
    review: Review | None = None                   # None when no AI suggestion was asked for


@dataclass
class Packet:
    job: dict
    profile: RoleProfile
    asked: tuple[Keyword, ...]
    covered: tuple[Keyword, ...]
    gaps: tuple[Keyword, ...]
    bullets: list[PacketBullet]
    generated: str
    ats: ats.Report
    ai_note: str = ""                               # why AI wasn't used, if it was asked for
    path: Path | None = field(default=None)

    @property
    def percent(self) -> int:
        """Hard-skill coverage, ATS-style: required keywords count double."""
        return self.ats.hard_skills

    @property
    def tally(self) -> dict[str, int]:
        counts = {"use": 0, "check": 0, "blocked": 0}
        for b in self.bullets:
            if b.review:
                counts[b.review.verdict] += 1
        return counts


def build(job, profile: RoleProfile, bank: Sequence[Bullet], top: int = 5,
          rephrase: Rephrase | None = None) -> Packet:
    """Score the bank against one stored job. With `rephrase`, add reviewed AI suggestions."""
    job = dict(job)
    result = tailor(f"{job['title']}\n{job['description'] or ''}", profile.keywords, bank, top=top)
    view = ats.report(job["title"], job["description"] or "", profile.keywords, result, profile.titles)
    covered = tuple(k for k in result.asked if k not in result.gaps)
    bullets, ai_note = [], ""
    for pick in result.picks:
        verdict = None
        if rephrase and not ai_note:
            try:
                candidate = rephrase(pick.bullet.text, [k.term for k in pick.covers])
                verdict = review(pick.bullet.text, candidate, profile.keywords, pick.covers)
            except http.FetchError as exc:
                ai_note = f"Local AI unavailable ({exc}); showing your originals only."
        bullets.append(PacketBullet(pick, verdict))
    return Packet(job, profile, result.asked, covered, result.gaps, bullets,
                  datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"), view, ai_note)


TITLE_MARK = {"strong": "🎯 strong match", "partial": "〰️ partial match", "none": "✗ no match"}


def covers_text(pick: Scored) -> str:
    """'Terraform · implies AWS (via EC2)'"""
    named = ", ".join(k.term for k in pick.covers)
    implied = ", ".join(f"{k.term} (via {via.term})" for k, via in pick.implied)
    return " · implies ".join(x for x in (named, implied) if x)


def ats_markdown(r: ats.Report) -> list[str]:
    got, total = r.required
    target = f' with your target "{r.title_target}"' if r.title_target and r.title_match != "none" else ""
    lines = ["## ATS view", "",
             "_A best guess from the posting's wording. Real systems differ; a recruiter decides._", "",
             f"- **Hard skills:** {r.hard_skills}% of the posting's keyword weight"
             " (required ones count double)",
             f"- **Required keywords:** {got} of {total} shown in your bullets" if total
             else "- **Required keywords:** none detected in the posting's wording",
             f"- **Title:** {TITLE_MARK[r.title_match]}{target}", ""]
    if r.asked:
        lines += ["| | Keyword | Weight | Your bullets |", "|---|---|---|---|"]
        for a in r.asked:
            shown = {"direct": "✅", "implied": f"🔗 via {a.via}", "": "➖"}[a.covered]
            level = f"{ats.LEVELS[a.level]} {a.level}"
            lines.append(f"| {level} | {a.keyword.term} | {a.keyword.weight} | {shown} |")
        lines.append("")
    if r.knockouts:
        lines += ["**Knockouts to check yourself** (jobtrail never decides these for you):", ""]
        lines += [f'- **{k.kind}:** "{k.quote}"' for k in r.knockouts]
        lines.append("")
    return lines


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "job"


def filename(packet: Packet) -> str:
    j = packet.job
    return f"{j['ref']}-{slug(j['company'])}-{slug(j['title'])}.md"


def to_markdown(p: Packet) -> str:
    j = p.job
    where = "Remote" if j["remote"] else (j["location"] or "not listed")
    lines = [
        f"# Review packet: {j['title']} at {j['company']} (#{j['ref']})",
        "",
        "> jobtrail never submits applications. Review everything below, then apply yourself at the link.",
        "",
        f"- **Posting:** {j['url']}",
        f"- **Location:** {where}",
        f"- **Posted:** {j['posted_at'] or 'not listed'} · **Source:** {j['source']}"
        f" · **Profile:** {p.profile.name}",
        f"- **Generated:** {p.generated}",
        "",
        *ats_markdown(p.ats),
    ]
    if p.gaps:
        lines += ["**Gaps** (asked for, and none of your bullets show it): "
                  + ", ".join(f"{k.term} ({k.weight})" for k in p.gaps), "",
                  "Only add a bullet for a gap if you have the real experience.", ""]
    lines += ["## Bullets", ""]
    if p.ai_note:
        lines += [f"> {p.ai_note}", ""]
    if not p.bullets:
        lines += ["None of your bullets show this posting's keywords.", ""]
    for n, b in enumerate(p.bullets, 1):
        lines += [f"### {n}. Score {b.pick.score} · covers {covers_text(b.pick)}", "",
                  f"**Your original:** {b.pick.bullet.text}", ""]
        if b.review and b.review.unchanged:
            lines += ["The AI kept this bullet as is. Your original stands.", ""]
        elif b.review:
            r = b.review
            lines.append(f"**AI suggestion** ({r.emoji} {r.verdict}): {r.candidate}")
            lines.append("")
            lines += [f"- {msg}" for msg in r.blocks + r.warnings + r.notes]
            lines += [f"- → {r.advice}", ""]
            if r.verdict != "blocked":
                lines += ["Use: ☐ original ☐ suggestion", ""]
    if any(p.tally.values()):
        t = p.tally
        lines += [f"AI review: {t['use']} ✅ use · {t['check']} ⚠️ check · {t['blocked']} 🛑 blocked", ""]
    lines += ["## Before you submit", ""]
    lines += [f"- [ ] {item}" for item in CHECKLIST]
    lines += [f'- [ ] Then record it: `jobtrail move {j["ref"]} applied --note "..."`', ""]
    return "\n".join(lines)


def to_ready(store: Store, ref: int) -> list[str]:
    """Move a job forward to ready_for_review. Returns what happened, one line per step."""
    status = store.by_ref(ref)["status"]
    path = {"found": ["tailoring", "ready_for_review"], "tailoring": ["ready_for_review"]}.get(status)
    if path is None:
        if status == "ready_for_review":
            return ["already 👀 ready_for_review"]
        return [f"left at {tracker.ICONS[status]} {status} (packet refreshed, status unchanged)"]
    done = []
    for step in path:
        _, old, new, _ = tracker.move(store, ref, step, "review packet")
        done.append(f"{old} → {tracker.ICONS[new]} {new}")
    return done


def write(p: Packet, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p.path = folder / filename(p)
    p.path.write_text(to_markdown(p), encoding="utf-8")
    return p.path
