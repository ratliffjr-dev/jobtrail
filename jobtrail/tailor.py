"""Tailoring: pick your strongest real bullets for one posting.

  1. Find which profile keywords the posting asks for.
  2. Score each bullet by the total weight of those keywords it shows, directly or implied
     (a bullet naming Terraform also proves infrastructure as code; see `implies` in profiles).
  3. Return the top bullets, plus the gaps: asked-for keywords no bullet shows.

AI rewrites of the picks are checked separately, in review.py.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from jobtrail.bullets import Bullet
from jobtrail.keywords import matchers
from jobtrail.profiles import Keyword


@dataclass(frozen=True)
class Scored:
    bullet: Bullet
    score: int
    covers: tuple[Keyword, ...]                               # asked-for keywords the bullet names
    implied: tuple[tuple[Keyword, Keyword], ...] = ()         # (asked-for keyword, the named one proving it)

    @property
    def all_covered(self) -> tuple[Keyword, ...]:
        return self.covers + tuple(k for k, _ in self.implied)


@dataclass(frozen=True)
class Tailoring:
    asked: tuple[Keyword, ...]    # profile keywords the posting mentions, heaviest first
    picks: tuple[Scored, ...]     # strongest bullets, best first
    gaps: tuple[Keyword, ...]     # asked-for keywords none of your bullets show


def _by_weight(kws) -> tuple[Keyword, ...]:
    return tuple(sorted(kws, key=lambda k: (-k.weight, k.term.lower())))


def tailor(posting: str, keywords: Sequence[Keyword], bullets: Sequence[Bullet], top: int = 5) -> Tailoring:
    all_m = matchers(keywords)
    by_term = {k.term: k for k in keywords}
    asked = _by_weight(m.keyword for m in all_m if m.found_in(posting))
    asked_set = set(asked)
    scored = []
    for b in bullets:
        named = [m.keyword for m in all_m if m.found_in(b.text)]
        covers = _by_weight(k for k in named if k in asked_set)
        implied: dict[Keyword, Keyword] = {}
        for source in named:
            for term in source.implies:
                k = by_term.get(term)
                if k in asked_set and k not in covers:
                    implied.setdefault(k, source)
        pairs = tuple((k, implied[k]) for k in _by_weight(implied))
        score = sum(k.weight for k in covers) + sum(k.weight for k, _ in pairs)
        scored.append(Scored(b, score, covers, pairs))
    covered = {k for s in scored for k in s.all_covered}
    picks = sorted((s for s in scored if s.score > 0), key=lambda s: -s.score)[:top]
    return Tailoring(asked, tuple(picks), tuple(k for k in asked if k not in covered))
