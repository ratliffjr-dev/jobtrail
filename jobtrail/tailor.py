"""Tailoring: pick your strongest real bullets for one posting.

  1. Find which profile keywords the posting asks for.
  2. Score each bullet by the total weight of those keywords it already shows.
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
    covers: tuple[Keyword, ...]


@dataclass(frozen=True)
class Tailoring:
    asked: tuple[Keyword, ...]    # profile keywords the posting mentions, heaviest first
    picks: tuple[Scored, ...]     # strongest bullets, best first
    gaps: tuple[Keyword, ...]     # asked-for keywords none of your bullets show


def _by_weight(kws) -> tuple[Keyword, ...]:
    return tuple(sorted(kws, key=lambda k: (-k.weight, k.term.lower())))


def tailor(posting: str, keywords: Sequence[Keyword], bullets: Sequence[Bullet], top: int = 5) -> Tailoring:
    asked_m = [m for m in matchers(keywords) if m.found_in(posting)]
    asked = _by_weight(m.keyword for m in asked_m)
    scored = []
    for b in bullets:
        covers = _by_weight(m.keyword for m in asked_m if m.found_in(b.text))
        scored.append(Scored(b, sum(k.weight for k in covers), covers))
    covered = {k for s in scored for k in s.covers}
    picks = sorted((s for s in scored if s.score > 0), key=lambda s: -s.score)[:top]
    return Tailoring(asked, tuple(picks), tuple(k for k in asked if k not in covered))
