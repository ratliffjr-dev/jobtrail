"""ATS-style view of a posting: how recruiters' search and filters are likely to see you.

Real applicant tracking systems mostly store applications; people filter them by
knockout questions, keyword searches and job titles. This module approximates that:

  - level of each asked-for keyword: ★ required, ○ preferred, or · mentioned, guessed
    from the posting's wording ("Requirements", "nice to have", "a plus"...)
  - hard-skill coverage, with required keywords counting double
  - title match between the posting and your target titles
  - knockout flags (years, work authorization, clearance, degree, on-site, travel),
    quoted from the posting for YOU to judge. jobtrail never hides a job because of them.

It reads only the posting text you already have; it never contacts an employer's ATS.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from jobtrail.keywords import matchers
from jobtrail.profiles import Keyword
from jobtrail.tailor import Tailoring

LEVELS = {"required": "★", "preferred": "○", "mentioned": "·"}
LEVEL_FACTOR = {"required": 2, "preferred": 1, "mentioned": 1}

_YOU = r"you(?:'|’)?ll|you will|you(?:'|’)?d|you should"
_REQUIRED = re.compile(
    r"\b(requirements?|required|must[- ]haves?|must have|minimum qualifications|basic qualifications|"
    r"qualifications|what (?:" + _YOU + r") (?:bring|need|have)|what you bring|what you need|"
    r"what we(?:'|’)?re looking for|what we are looking for|who you are|about you|you have|"
    r"(?:" + _YOU + r") have|your (?:skills|background|experience)|skills (?:and|&) experience)\b",
    re.IGNORECASE)
_PREFERRED = re.compile(
    r"\b(preferred(?: qualifications)?|nice[- ]to[- ]haves?|nice to have|bonus(?: points)?|"
    r"a plus|is a plus|are a plus|pluses|desired|ideally|extra credit)\b", re.IGNORECASE)
_SENTENCE = re.compile(r"[^.!?;\n•]+[.!?;\n•]?")

KNOCKOUTS = {
    "years": r"\d{1,2}\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years?|yrs?)",
    "authorization": "|".join([
        r"u\.?s\.? citizen(?:ship)?", r"citizens? only", r"authori[sz]ed to work",
        r"work authori[sz]ation", r"green card",
        r"(?:no|not|unable to|cannot|will not|won't) (?:provide |offer )?(?:visa )?sponsor\w*"]),
    "clearance": r"security clearance|clearance required|(?:top )?secret clearance|ts/sci|public trust",
    "degree": r"bachelor'?s?|master'?s?|b\.s\.|b\.a\.|degree in|college degree|ph\.?d",
    "on-site": r"on[- ]?site|in[- ]office|in the office|hybrid|relocat\w+|must (?:be located|reside|live)",
    "travel": r"travel(?:ing)? (?:up to )?\d{1,2}\s?%|\d{1,2}\s?% travel|travel required|willing to travel",
    "certification": r"certification required|must (?:be|hold|have) (?:a |an )?[a-z ]*certif\w+",
}
_KNOCKOUT_RE = {k: re.compile(rf"(?<![a-z0-9])(?:{v})(?![a-z0-9])", re.IGNORECASE)
                for k, v in KNOCKOUTS.items()}
_SENIORITY = re.compile(r"\b(senior|sr|junior|jr|lead|staff|principal|associate|entry[- ]level|"
                        r"i{1,3}|iv|[1-4])\b\.?", re.IGNORECASE)
_WORDS = re.compile(r"[a-z0-9/+#]+")


@dataclass(frozen=True)
class Asked:
    keyword: Keyword
    level: str                       # required | preferred | mentioned
    covered: str                     # direct | implied | ""   (do your bullets show it?)
    via: str = ""                    # for implied: the keyword your bullet names

    @property
    def mark(self) -> str:
        return {"direct": "✅", "implied": "🔗", "": "➖"}[self.covered]


@dataclass(frozen=True)
class Knockout:
    kind: str
    quote: str


@dataclass(frozen=True)
class Report:
    asked: tuple[Asked, ...]
    title_match: str                 # strong | partial | none
    title_target: str                # the target title it matched best
    knockouts: tuple[Knockout, ...]

    def _weights(self, covered_only: bool) -> int:
        return sum(a.keyword.weight * LEVEL_FACTOR[a.level] for a in self.asked
                   if a.covered or not covered_only)

    @property
    def hard_skills(self) -> int:
        """% of the posting's keyword weight you cover; required keywords count double."""
        total = self._weights(False)
        return round(100 * self._weights(True) / total) if total else 0

    @property
    def required(self) -> tuple[int, int]:
        req = [a for a in self.asked if a.level == "required"]
        return sum(1 for a in req if a.covered), len(req)

    def by_level(self, level: str) -> list[Asked]:
        return [a for a in self.asked if a.level == level]


# ---- pieces ------------------------------------------------------------------------------

def _sections(text: str) -> list[tuple[int, str]]:
    """(position, kind) for each required/preferred heading-like phrase, in order."""
    marks = [(m.start(), "required") for m in _REQUIRED.finditer(text)]
    marks += [(m.start(), "preferred") for m in _PREFERRED.finditer(text)]
    return sorted(marks)


def levels(posting: str, keywords: Sequence[Keyword]) -> dict[Keyword, str]:
    """Best guess at how strongly the posting asks for each keyword it mentions."""
    marks = _sections(posting)
    out: dict[Keyword, str] = {}
    rank = {"mentioned": 0, "preferred": 1, "required": 2}
    for sentence in _SENTENCE.finditer(posting):
        text, start = sentence.group(0), sentence.start()
        found = [m.keyword for m in matchers(keywords) if m.found_in(text)]
        if not found:
            continue
        if _PREFERRED.search(text):
            level = "preferred"                       # "Ansible a plus." beats any heading
        elif _REQUIRED.search(text):
            level = "required"                        # "Terraform required." in the same sentence
        else:
            current = [kind for pos, kind in marks if pos <= start]
            level = current[-1] if current else "mentioned"
        for k in found:
            if k not in out or rank[level] > rank[out[k]]:
                out[k] = level
    return out


def title_match(posting_title: str, targets: Sequence[str]) -> tuple[str, str]:
    """Compare titles without seniority words: 'Senior SRE II' vs 'Site Reliability Engineer'."""
    def words(t: str) -> set[str]:
        return set(_WORDS.findall(_SENIORITY.sub(" ", t.lower())))
    posting = words(posting_title)
    best, best_target = 0.0, ""
    for target in targets:
        tw = words(target)
        if not tw:
            continue
        overlap = len(posting & tw) / len(tw)
        if overlap > best:
            best, best_target = overlap, target
    if best >= 1:
        return "strong", best_target
    if best >= 0.5:
        return "partial", best_target
    return "none", best_target


def _is_end(text: str, i: int) -> bool:
    """A sentence ends at ! ? newline or bullet, or a period followed by a space ('U.S.' doesn't end one)."""
    c = text[i]
    return c in "!?\n•" or (c == "." and (i + 1 == len(text) or text[i + 1].isspace()))


def _sentence_at(text: str, start: int, end: int) -> tuple[int, int]:
    """The sentence around a match, trimmed to a readable length."""
    lo = start
    while lo > 0 and not _is_end(text, lo - 1) and start - lo < 120:
        lo -= 1
    hi = end
    while hi < len(text) and not _is_end(text, hi) and hi - end < 120:
        hi += 1
    hi = min(hi + 1, len(text))
    while lo < start and text[lo].isspace():
        lo += 1
    return lo, hi


def knockouts(posting: str) -> list[Knockout]:
    """Quote every sentence that might filter you out. Deciding is up to you."""
    found: list[Knockout] = []
    for kind, pattern in _KNOCKOUT_RE.items():
        quoted: set[tuple[int, int]] = set()
        for m in pattern.finditer(posting):
            lo, hi = _sentence_at(posting, m.start(), m.end())
            if kind == "years" and not re.search(r"experience|exp\b", posting[lo:hi], re.IGNORECASE):
                continue                                  # "12 years" of company history isn't a requirement
            if (lo, hi) in quoted:
                continue                                  # one quote per sentence
            quoted.add((lo, hi))
            found.append(Knockout(kind, " ".join(posting[lo:hi].split())))
    return found


def report(title: str, posting: str, keywords: Sequence[Keyword], result: Tailoring,
           targets: Sequence[str] = ()) -> Report:
    lv = levels(f"{title}\n{posting}", keywords)
    direct = {k for p in result.picks for k in p.covers}
    implied = {k: via for p in result.picks for k, via in p.implied}
    # coverage counts the whole bank, not just the picks, so use the gaps list as the source of truth
    asked = []
    for k in result.asked:
        if k in result.gaps:
            covered, via = "", ""
        elif k in implied and k not in direct:
            covered, via = "implied", implied[k].term
        else:
            covered, via = "direct", ""
        asked.append(Asked(k, lv.get(k, "mentioned"), covered, via))
    order = {"required": 0, "mentioned": 1, "preferred": 2}
    asked.sort(key=lambda a: (order[a.level], -a.keyword.weight, a.keyword.term.lower()))
    tm, target = title_match(title, targets)
    return Report(tuple(asked), tm, target, tuple(knockouts(posting)))
