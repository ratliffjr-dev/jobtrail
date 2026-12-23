"""Keyword matching with word boundaries.

`AD` must match "Active Directory (AD)" but not "advertising"; `CI/CD` and `TCP/IP`
contain slashes; `k8s` mixes letters and digits. So every keyword variant is matched
only when it isn't glued to other letters or digits on either side.

Word forms: a plain lowercase word like "automation" or "monitoring" also matches its
other forms (automate, automated, automating; monitor, monitored). Names and acronyms
(Python, AWS, Git) are matched exactly, so "GitHub" never counts as "Git".
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from jobtrail.profiles import Keyword

_SUFFIX = re.compile(r"(ations|ation|ions|ion|ing|ed|es|e|s)$")
_FORMS = r"(?:e|es|ed|ing|ion|ions|ation|ations|s|d)?"


def stem(word: str) -> str:
    """automation -> automat, monitoring -> monitor, runbooks -> runbook. Short words stay whole."""
    base = _SUFFIX.sub("", word)
    return base if len(base) >= 4 else word


def inflects(variant: str) -> bool:
    """Only plain lowercase single words get word forms; names and acronyms match exactly."""
    return variant.isalpha() and variant.islower() and len(variant) >= 5


def _pattern(variant: str) -> re.Pattern[str]:
    if inflects(variant):
        body = re.escape(stem(variant)) + _FORMS
    else:
        body = re.escape(variant.lower())
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])", re.IGNORECASE)


@dataclass(frozen=True)
class Matcher:
    keyword: Keyword
    patterns: tuple[re.Pattern[str], ...]

    def found_in(self, text: str) -> bool:
        return any(p.search(text) for p in self.patterns)


def matchers(keywords: Iterable[Keyword]) -> list[Matcher]:
    return [Matcher(k, tuple(_pattern(v) for v in k.spellings)) for k in keywords]


def keywords_in(text: str, keywords: Iterable[Keyword]) -> list[Keyword]:
    """Which keywords (counting their aliases) appear in the text."""
    return [m.keyword for m in matchers(keywords) if m.found_in(text)]


@dataclass(frozen=True)
class Frequency:
    keyword: Keyword
    postings: int
    total: int

    @property
    def percent(self) -> float:
        return 100.0 * self.postings / self.total if self.total else 0.0

    @property
    def suggestion(self) -> str:
        """Flag weights that disagree with what real postings ask for."""
        if self.total < 10:
            return ""
        if self.percent >= 50 and self.keyword.weight < 3:
            return "common: consider weight 3"
        if self.percent < 10 and self.keyword.weight == 3:
            return "rare: consider weight 1-2"
        return ""


def frequency(texts: list[str], keywords: Iterable[Keyword]) -> list[Frequency]:
    """How many postings mention each keyword, most common first."""
    ms = matchers(keywords)
    counts = [Frequency(m.keyword, sum(1 for t in texts if m.found_in(t)), len(texts)) for m in ms]
    return sorted(counts, key=lambda f: (-f.postings, -f.keyword.weight, f.keyword.term.lower()))
