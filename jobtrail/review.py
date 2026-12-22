"""The reviewer: reads every AI rewrite against your original, like a picky human editor.

Each rewrite gets a verdict:
  ✅ use      same facts, new wording, nothing lost
  ⚠️ check    passes the fabrication guard, but something got vaguer, weaker or drifted
  🛑 blocked  claims something your original doesn't, so your original is used word for word

Blocking checks (fabrication): new numbers, new skills, new names (employers, tools,
certifications), inflated ownership ("helped" becoming "led"), heavy padding.
Warning checks (quality): drops a keyword the posting wants, drops a precise term
("zero-downtime", "rolling updates") or a named tool, swaps a verb for one that means
something else ("push" becoming "deploy"), undersells ("built" becoming "pushed"),
adds buzzwords, or gets wordier. A rewrite identical to the original is noted as unchanged.

These are rules, not another AI: they give the same answer every time and are tested.
A model grading its own rewrite would miss exactly what it got wrong the first time.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from jobtrail.keywords import matchers
from jobtrail.profiles import Keyword

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_NAME = re.compile(r"[A-Z][A-Za-z0-9&+/-]*(?:\.[A-Za-z0-9]+)*")    # Capitalized/ALLCAPS: AWS, Node.js
_ACRONYM = re.compile(r"\b[A-Z]{2,}\b")
_WORD = re.compile(r"[a-z0-9]+")

# Words that claim leadership or ownership. Fine if your original says so, fabrication if not.
_OWNERSHIP = re.compile(
    r"\b(led|lead|leads|leading|spearhead\w*|owned|owning|directed|directing|architected|"
    r"headed|drove|oversaw|oversee\w*|supervis\w*|mentor\w*)\b", re.IGNORECASE)

# Verb swaps that change what you did. (original, replacement, why it matters)
_DRIFT = [
    (r"\bpush\w*", r"\b(deploy\w*|releas\w*|ship|shipped|shipping)\b",
     "pushing an image to a registry isn't deploying it"),
    (r"\bconfigur\w*", r"\b(develop\w*|engineer\w*|creat\w*|built|build\w*|design\w*)\b",
     "configuring something isn't building it from scratch"),
    (r"\bmonitor\w*", r"\b(manag\w*|maintain\w*|administ\w*)\b",
     "watching a system isn't running it"),
    (r"\b(test|tested|testing)\b", r"\b(certif\w*|guarantee\w*)\b",
     "testing isn't certifying"),
]

# Underselling: a strong verb for what you did, swapped for one that makes it sound smaller.
_STRONG = re.compile(r"\b(built|build|builds|designed|created|developed|wrote|written|automated|"
                     r"engineered|implemented|launched|migrated|optimized|reduced|cut)\b", re.IGNORECASE)
_WEAK = re.compile(r"\b(pushed|configured|used|uploaded|worked|helped|assisted|supported|participated|"
                   r"contributed|maintained|handled|touched|tweaked)\b", re.IGNORECASE)

# Precise phrases hiring managers search for. Losing one makes a bullet weaker.
_PRECISE = ("rolling update", "zero downtime", "self healing", "blue green", "canary", "near zero",
            "least privilege", "high availability", "autoscaling", "root cause", "failover",
            "end to end", "idempotent", "multi az", "on call", "infrastructure as code")

_BUZZ = re.compile(
    r"\b(seamless\w*|robust|cutting[- ]edge|leverag\w*|synerg\w*|innovative|world[- ]class|"
    r"best[- ]in[- ]class|state[- ]of[- ]the[- ]art|dynamic|utiliz\w*|successfully|"
    r"various|numerous|passionate|results[- ]driven)\b", re.IGNORECASE)

VERDICTS = {"use": "✅", "check": "⚠️", "blocked": "🛑"}


@dataclass(frozen=True)
class Finding:
    level: str      # block | warn | note
    message: str


@dataclass(frozen=True)
class Review:
    original: str
    candidate: str
    findings: tuple[Finding, ...]

    def _of(self, level: str) -> list[str]:
        return [f.message for f in self.findings if f.level == level]

    @property
    def blocks(self) -> list[str]:
        return self._of("block")

    @property
    def warnings(self) -> list[str]:
        return self._of("warn")

    @property
    def notes(self) -> list[str]:
        return self._of("note")

    @property
    def verdict(self) -> str:
        return "blocked" if self.blocks else "check" if self.warnings else "use"

    @property
    def emoji(self) -> str:
        return VERDICTS[self.verdict]

    @property
    def text(self) -> str:
        """What to actually use: the rewrite, unless it was blocked."""
        return self.original if self.blocks else self.candidate

    @property
    def unchanged(self) -> bool:
        return _WORD.findall(self.original.lower()) == _WORD.findall(self.candidate.lower())

    @property
    def advice(self) -> str:
        if self.blocks:
            return "Using your original, word for word."
        if self.unchanged:
            return "Unchanged. Your original stands."
        if any(w.startswith(("drops", "undersells")) for w in self.warnings):
            return "Passes the guard, but your original is probably stronger."
        if self.warnings:
            return "Passes the guard. Read it before you use it."
        return "Same facts, new wording. Safe to use."


def _phrase(term: str) -> re.Pattern[str]:
    """'self-host' also matches 'self hosted'; 'rolling update' matches 'rolling updates'."""
    words = _WORD.findall(term.lower())
    return re.compile(r"\b" + r"[\s-]+".join(map(re.escape, words)) + r"\w*", re.IGNORECASE)


def _expanded_acronyms(original: str, candidate: str) -> dict[str, str]:
    """LLM -> 'Large Language Model': spelled-out acronyms from the original are fine."""
    found = {}
    for acr in dict.fromkeys(_ACRONYM.findall(original)):
        pattern = r"\b" + r"[\w-]*\s+".join(acr) + r"[\w-]*"
        m = re.search(pattern, candidate)
        if m and m.group(0) != acr:
            found[acr] = m.group(0)
    return found


def review(original: str, candidate: str, keywords: Sequence[Keyword],
           covers: Sequence[Keyword] = ()) -> Review:
    """Compare an AI rewrite to the original bullet. `covers` = posting keywords the original shows."""
    candidate = candidate.strip()
    out: list[Finding] = []

    def block(msg: str) -> None:
        out.append(Finding("block", msg))

    def warn(msg: str) -> None:
        out.append(Finding("warn", msg))

    if not candidate:
        return Review(original, candidate, (Finding("block", "the rewrite is empty"),))
    if _WORD.findall(original.lower()) == _WORD.findall(candidate.lower()):
        return Review(original, candidate, (Finding("note", "unchanged: the AI returned your bullet as is"),))

    # ---- fabrication: anything claimed that the original doesn't say --------------------
    orig_numbers = _NUMBER.findall(original)
    for num in dict.fromkeys(_NUMBER.findall(candidate)):
        if num not in orig_numbers:
            block(f"adds the number {num}, which isn't in your original")

    orig_words = set(_WORD.findall(original.lower()))
    claimed: set[str] = set()
    for m in matchers(keywords):
        if m.found_in(candidate) and not m.found_in(original):
            hint = ""
            short = re.split(r"[/ ]", m.keyword.term)[0].lower()
            if short != m.keyword.term.lower() and short in orig_words:
                hint = f" (yours says '{short.upper() if len(short) <= 3 else short}', a narrower claim)"
            block(f"claims {m.keyword.term}, a skill your original doesn't show{hint}")
            claimed.update(m.keyword.variants)

    expansions = _expanded_acronyms(original, candidate)
    allowed = {w.lower() for phrase in expansions.values() for w in _WORD.findall(phrase.lower())}
    for acr, phrase in expansions.items():
        out.append(Finding("note", f"spells out {acr} as '{phrase}' (fine)"))

    first = candidate.split(maxsplit=1)[0].rstrip(",.;:")
    for token in dict.fromkeys(_NAME.findall(candidate)):
        if token == first and candidate.startswith(token):
            continue                                   # the opening verb is capitalized
        parts = _WORD.findall(token.lower())
        if token.lower() in claimed or all(p in orig_words or p in allowed for p in parts):
            continue
        block(f"adds '{token}', a name that isn't in your original")

    for word in dict.fromkeys(w.lower() for w in _OWNERSHIP.findall(candidate)):
        if not _OWNERSHIP.search(original):
            block(f"says '{word}', which claims more ownership than your original")
            break

    if len(candidate) - sum(len(p) - len(a) for a, p in expansions.items()) > 1.6 * len(original) + 20:
        block("is much longer than your original (padding invites made-up claims)")

    # ---- quality: what got lost, vaguer or wrong ---------------------------------------
    for k in covers:
        if not matchers([k])[0].found_in(candidate):
            warn(f"drops {k.term}, which this posting asks for")

    precise: dict[str, str] = {}                     # normalized -> as shown; dedupes "zero-downtime"
    for term in [*re.findall(r"\w+(?:-\w+)+", original), *_PRECISE]:
        precise.setdefault(" ".join(_WORD.findall(term.lower())), term)
    for shown in precise.values():
        if _phrase(shown).search(original) and not _phrase(shown).search(candidate):
            warn(f"drops '{shown.lower()}', a precise term your original had")

    cand_words = set(_WORD.findall(candidate.lower()))
    first_orig = original.split(maxsplit=1)[0].rstrip(",.;:")
    for token in dict.fromkeys(_NAME.findall(original)):
        if token == first_orig or token in _ACRONYM.findall(original) and token in expansions:
            continue
        if not all(p in cand_words for p in _WORD.findall(token.lower())):
            warn(f"drops '{token}', a specific name from your original")

    for before, after, why in _DRIFT:
        old = re.search(before, original, re.IGNORECASE)
        new = re.search(after, candidate, re.IGNORECASE)
        if old and new and not re.search(before, candidate, re.IGNORECASE) \
                and not re.search(after, original, re.IGNORECASE):
            warn(f"changes '{old.group(0).lower()}' to '{new.group(0).lower()}': {why}")

    strong = [w.lower() for w in _STRONG.findall(original)]
    weak = [w.lower() for w in _WEAK.findall(candidate)
            if not re.search(rf"\b{w}\b", original, re.IGNORECASE)]
    if strong and weak and not any(re.search(rf"\b{w}\b", candidate, re.IGNORECASE) for w in strong):
        warn(f"undersells: '{strong[0]}' became '{weak[0]}', which makes your work sound smaller")

    for word in dict.fromkeys(w.lower() for w in _BUZZ.findall(candidate)):
        if not re.search(rf"\b{re.escape(word)}\b", original, re.IGNORECASE):
            warn(f"adds '{word}', a buzzword that says less than your own words")

    spelled_out = sum(len(phrase) - len(acr) for acr, phrase in expansions.items())
    growth = (len(candidate) - spelled_out - len(original)) / max(len(original), 1)
    if 0.25 < growth and not any("much longer" in f.message for f in out):
        warn(f"is {growth:.0%} longer without adding facts")

    order = {"block": 0, "warn": 1, "note": 2}
    unique = list(dict.fromkeys(out))
    return Review(original, candidate, tuple(sorted(unique, key=lambda f: order[f.level])))
