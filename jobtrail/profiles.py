"""Role profiles: what a target role asks for, kept separate from the engine (rule 5).

A profile lives in profiles/<name>/role.yml. It holds title variants, weighted keywords
grouped by category, and which public job boards to read. Nothing personal goes here;
personal data (your resume bullets) lives in the git-ignored profiles/local/.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

PROFILES_ROOT = Path(__file__).resolve().parent.parent / "profiles"
SOURCE_TYPES = ("greenhouse", "lever", "ashby", "rss")
MIN_WEIGHT, MAX_WEIGHT = 1, 3


class ProfileError(ValueError):
    """A profile file is missing or invalid. The message lists every problem found."""


@dataclass(frozen=True)
class Keyword:
    term: str
    weight: int
    category: str
    aliases: tuple[str, ...] = ()
    implies: tuple[str, ...] = ()   # other keywords this one proves (Terraform -> infrastructure as code)

    @property
    def variants(self) -> tuple[str, ...]:
        """Every spelling that counts as this keyword, lowercased."""
        return tuple(dict.fromkeys(v.lower() for v in (self.term, *self.aliases)))

    @property
    def spellings(self) -> tuple[str, ...]:
        """Every spelling with its original casing: lowercase words get word forms, names don't."""
        out: dict[str, str] = {}
        for v in (self.term, *self.aliases):
            out.setdefault(v.lower(), v)
        return tuple(out.values())


@dataclass(frozen=True)
class RoleProfile:
    name: str
    display_name: str
    titles: tuple[str, ...]
    keywords: tuple[Keyword, ...]
    exclude_titles: tuple[str, ...] = ()
    sources: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def categories(self) -> list[str]:
        return list(dict.fromkeys(k.category for k in self.keywords))

    def keyword(self, term: str) -> Keyword | None:
        return next((k for k in self.keywords if k.term == term), None)

    def keywords_in(self, category: str) -> list[Keyword]:
        return [k for k in self.keywords if k.category == category]


def _str_list(value, where: str, errors: list[str], required: bool = False) -> tuple[str, ...]:
    if value is None:
        if required:
            errors.append(f"{where}: required, must be a non-empty list of text")
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        errors.append(f"{where}: must be a list of non-empty text values")
        return ()
    if required and not value:
        errors.append(f"{where}: must not be empty")
    return tuple(v.strip() for v in value)


def parse_profile(data, source: str = "<profile>") -> RoleProfile:
    """Validate raw YAML data and build a RoleProfile. Raises ProfileError listing all problems."""
    errors: list[str] = []
    if not isinstance(data, dict):
        raise ProfileError(f"{source}: the file must contain a mapping (key: value pairs) at the top level")

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name: required text, e.g. cloud-devops")
    display_name = data.get("display_name") or name or ""

    titles = _str_list(data.get("titles"), "titles", errors, required=True)
    exclude = _str_list(data.get("exclude_titles"), "exclude_titles", errors)

    keywords: list[Keyword] = []
    seen: dict[str, str] = {}
    raw_kw = data.get("keywords")
    if not isinstance(raw_kw, dict) or not raw_kw:
        errors.append("keywords: required, a mapping of category -> list of keywords")
        raw_kw = {}
    for category, entries in raw_kw.items():
        if not isinstance(entries, list) or not entries:
            errors.append(f"keywords.{category}: must be a non-empty list")
            continue
        for i, entry in enumerate(entries):
            where = f"keywords.{category}[{i}]"
            if not isinstance(entry, dict):
                errors.append(f"{where}: must be a mapping with 'term' and 'weight'")
                continue
            term = entry.get("term")
            weight = entry.get("weight")
            if not isinstance(term, str) or not term.strip():
                errors.append(f"{where}.term: required text")
                continue
            valid_weight = isinstance(weight, int) and not isinstance(weight, bool)
            if not valid_weight or not MIN_WEIGHT <= weight <= MAX_WEIGHT:
                errors.append(f"{where}.weight: must be a whole number from {MIN_WEIGHT} to {MAX_WEIGHT} "
                              f"(got {weight!r})")
                continue
            aliases = _str_list(entry.get("aliases"), f"{where}.aliases", errors)
            implies = _str_list(entry.get("implies"), f"{where}.implies", errors)
            kw = Keyword(term.strip(), weight, str(category), aliases, implies)
            for variant in kw.variants:
                if variant in seen:
                    errors.append(f"{where}: '{variant}' is already used by '{seen[variant]}'")
                else:
                    seen[variant] = kw.term
            keywords.append(kw)

    terms = {k.term for k in keywords}
    for k in keywords:
        for implied in k.implies:
            if implied == k.term:
                errors.append(f"keywords: '{k.term}' implies itself")
            elif implied not in terms:
                errors.append(f"keywords: '{k.term}' implies '{implied}', which isn't a keyword here")

    sources: dict[str, tuple[str, ...]] = {}
    raw_sources = data.get("sources") or {}
    if not isinstance(raw_sources, dict):
        errors.append("sources: must be a mapping of source type -> list")
        raw_sources = {}
    for kind, items in raw_sources.items():
        if kind not in SOURCE_TYPES:
            errors.append(f"sources.{kind}: unknown source type (allowed: {', '.join(SOURCE_TYPES)})")
            continue
        sources[kind] = _str_list(items, f"sources.{kind}", errors)

    if errors:
        raise ProfileError(f"{source} has {len(errors)} problem(s):\n  - " + "\n  - ".join(errors))

    return RoleProfile(name.strip(), str(display_name).strip(), titles, tuple(keywords), exclude, sources)


def load_profile(name_or_path: str | Path, root: Path = PROFILES_ROOT) -> RoleProfile:
    """Load profiles/<name>/role.yml, or a direct path to a role.yml file."""
    path = Path(name_or_path)
    if not path.suffix:
        path = Path(root) / str(name_or_path) / "role.yml"
    if not path.is_file():
        available = ", ".join(list_profiles(root)) or "none"
        raise ProfileError(f"No profile at {path} (available: {available})")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ProfileError(f"{path}: not valid YAML ({exc})") from exc
    return parse_profile(data, str(path))


def list_profiles(root: Path = PROFILES_ROOT) -> list[str]:
    """Names of shareable profiles (skips the private local/ folder and the example)."""
    root = Path(root)
    if not root.is_dir():
        return []
    return sorted(p.parent.name for p in root.glob("*/role.yml") if p.parent.name not in ("local", "example"))
