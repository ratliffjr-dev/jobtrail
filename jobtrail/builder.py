"""Build a tailored resume for one job, from your real details and bullets only (part 2 of #14).

For each role and project in resume.yml, its own bullets (bullets.yml entries whose `from:`
matches) are ranked against the posting, and the strongest are kept. Skills the posting asks
for move to the front; none are removed. With AI, only rewrites the reviewer marks ✅ use are
applied; ⚠️ check and 🛑 blocked keep your original, word for word.

Then the finished resume, which is what an ATS actually reads, gets its own ATS check.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from jobtrail import ats, http
from jobtrail.bullets import Bullet
from jobtrail.keywords import keywords_in
from jobtrail.profiles import RoleProfile
from jobtrail.resume import Resume, Role
from jobtrail.review import Review, review
from jobtrail.tailor import tailor

Rephrase = Callable[[str, Sequence[str]], str]


@dataclass
class Line:
    """One bullet as it will appear, with where it came from."""
    original: str
    text: str
    score: int
    review: Review | None = None


@dataclass
class Section:
    role: Role
    lines: list[Line]
    left_out: int = 0                 # this role's bullets that didn't make the cut
    copies: list[str] = field(default_factory=list)          # near-copies of a kept bullet


@dataclass
class Tailored:
    resume: Resume
    job: dict
    experience: list[Section]
    projects: list[Section]
    skills: list[str]                 # reordered: asked-for first
    skills_asked: int                 # how many of them the posting asks for
    unmatched: list[Bullet]           # bank bullets not tied to any role or project
    ats: ats.Report
    ai_note: str = ""
    suggestions: list[Line] = field(default_factory=list)    # ⚠️ rewrites left for you to judge
    duplicates: list[str] = field(default_factory=list)      # near-copies left out
    fit_notes: list[str] = field(default_factory=list)       # how the PDF was fitted to one page
    pages: int = 0

    @property
    def tally(self) -> dict[str, int]:
        counts = {"use": 0, "check": 0, "blocked": 0}
        for s in self.experience + self.projects:
            for line in s.lines:
                if line.review:
                    counts[line.review.verdict] += 1
        return counts

    def all_text(self) -> str:
        parts = [self.resume.summary, ", ".join(self.skills)]
        parts += [ln.text for s in self.experience + self.projects for ln in s.lines]
        return "\n".join(parts)


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


_STOP = {"that", "with", "every", "from", "into", "this", "their", "them", "then", "they", "have", "were",
         "when", "which", "while", "using", "across", "about", "after", "before", "over", "each", "more"}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9/+#]+", text.lower())
    return {re.sub(r"(ing|ed|es|s)$", "", w) for w in words if len(w) > 3 and w not in _STOP}


def near_duplicate(a: str, b: str) -> bool:
    """Two bullets saying mostly the same thing: most of the shorter one's words are in the other."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.45


def _pick(role: Role, bank: Sequence[Bullet], posting: str, profile: RoleProfile, limit: int,
          minimum: int = 2) -> Section:
    mine = [b for b in bank if b.context and _norm(b.context) == _norm(role.key)]
    if not mine:
        return Section(role, [])
    scored = tailor(posting, profile.keywords, mine, top=len(mine)).picks
    score = {p.bullet: p.score for p in scored}
    # strongest first; ties keep your own order, so your best-first writing is respected
    ranked = sorted(mine, key=lambda b: (-score.get(b, 0), mine.index(b)))
    # bullets that match the posting first; unrelated ones only to give a role at least `minimum` lines
    distinct: list[Bullet] = []
    copies: list[str] = []
    for b in ranked:                     # a near-copy of a stronger bullet adds nothing
        if any(near_duplicate(b.text, d.text) for d in distinct):
            copies.append(b.text)
        else:
            distinct.append(b)
    keep = [b for b in distinct if score.get(b, 0) > 0][:limit]
    keep += [b for b in distinct if b not in keep][: max(0, min(minimum, limit) - len(keep))]
    section = Section(role, [Line(b.text, b.text, score.get(b, 0)) for b in keep],
                      len(mine) - len(keep) - len(copies))
    section.copies = copies
    return section


def build(job, profile: RoleProfile, resume: Resume, bank: Sequence[Bullet], per_role: int = 4,
          per_project: int = 2, max_projects: int = 3, rephrase: Rephrase | None = None) -> Tailored:
    job = dict(job)
    posting = f"{job['title']}\n{job['description'] or ''}"

    experience = [_pick(r, bank, posting, profile, per_role) for r in resume.experience]
    projects = [_pick(r, bank, posting, profile, per_project) for r in resume.projects]
    # projects: the most relevant first, and only as many as fit
    projects = sorted(projects, key=lambda s: -sum(ln.score for ln in s.lines))[:max_projects]
    keys = {_norm(r.key) for r in resume.experience + resume.projects}
    unmatched = [b for b in bank if not b.context or _norm(b.context) not in keys]

    asked = {k.term for k in tailor(posting, profile.keywords, []).asked}
    first = [s for s in resume.skills if {k.term for k in keywords_in(s, profile.keywords)} & asked]
    skills = first + [s for s in resume.skills if s not in first]

    dupes = [c for sec in experience + projects for c in sec.copies]
    t = Tailored(resume, job, experience, projects, skills, len(first), unmatched, ats.report(
        job["title"], job["description"] or "", profile.keywords,
        tailor(posting, profile.keywords, []), profile.titles), duplicates=dupes)

    if rephrase:
        for section in experience + projects:
            for line in section.lines:
                if t.ai_note:
                    break
                covers = [k.term for k in keywords_in(line.original, profile.keywords)
                          if k.term in asked]
                try:
                    candidate = rephrase(line.original, covers)
                except http.FetchError as exc:
                    t.ai_note = f"Local AI unavailable ({exc}); using your bullets as written."
                    break
                kws = [k for k in profile.keywords if k.term in covers]
                line.review = review(line.original, candidate, profile.keywords, kws)
                if line.review.verdict == "use" and not line.review.unchanged:
                    line.text = line.review.candidate
                elif line.review.verdict == "check":
                    t.suggestions.append(line)

    # the ATS view of the finished resume: score what's actually on the page
    final = [Bullet(text) for text in t.all_text().split("\n") if text.strip()]
    t.ats = ats.report(job["title"], job["description"] or "", profile.keywords,
                       tailor(posting, profile.keywords, final, top=len(final)), profile.titles)
    return t
