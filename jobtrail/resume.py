"""Your resume details: private, in profiles/local/resume.yml (git-ignored).

resume.yml holds what isn't a bullet: name, contact, links, summary, skills, roles with
dates, projects, education and certifications. Bullets stay in bullets.yml, each tagged
with `from:` (the role or project it belongs to), so tailoring and the resume builder
share one bank. profiles/example/resume.yml is a committed template with made-up data.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from jobtrail.bullets import Bullet
from jobtrail.profiles import PROFILES_ROOT

DEFAULT_PATH = PROFILES_ROOT / "local" / "resume.yml"


class ResumeError(ValueError):
    """resume.yml is missing or invalid."""


@dataclass
class Role:
    title: str = ""
    company: str = ""
    location: str = ""
    dates: str = ""                 # free text, as you'd print it: "Jan 2023 – Present"

    @property
    def key(self) -> str:
        """The `from:` value its bullets carry in bullets.yml."""
        return ", ".join(x for x in (self.company, self.title) if x)


@dataclass
class Resume:
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[str] = field(default_factory=list)
    summary: str = ""
    skills: list[str] = field(default_factory=list)
    experience: list[Role] = field(default_factory=list)
    projects: list[Role] = field(default_factory=list)       # title = project name; dates optional
    education: list[str] = field(default_factory=list)       # one line each: "B.S. Computer Science, School"
    certifications: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _strs(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise ResumeError("expected a list of text")
    return [" ".join(str(v).split()) for v in value if str(v).strip()]


def _roles(value, where: str) -> list[Role]:
    if not value:
        return []
    if not isinstance(value, list):
        raise ResumeError(f"{where}: must be a list")
    roles = []
    for i, item in enumerate(value):
        if not isinstance(item, dict):
            raise ResumeError(f"{where}[{i}]: must be a mapping with title, company, location, dates")
        fields = (" ".join(str(item.get(k) or "").split()) for k in ("title", "company", "location", "dates"))
        roles.append(Role(*fields))
    return roles


def parse_resume(data) -> Resume:
    if not isinstance(data, dict):
        raise ResumeError("resume.yml must be a mapping (key: value pairs)")
    text = {k: " ".join(str(data.get(k) or "").split()) for k in ("name", "email", "phone", "location")}
    return Resume(
        **text,
        links=_strs(data.get("links")),
        summary=" ".join(str(data.get("summary") or "").split()),
        skills=_strs(data.get("skills")),
        experience=_roles(data.get("experience"), "experience"),
        projects=_roles(data.get("projects"), "projects"),
        education=_strs(data.get("education")),
        certifications=_strs(data.get("certifications")),
    )


def load_resume(path: Path | None = None) -> Resume:
    path = Path(path) if path else DEFAULT_PATH
    if not path.is_file():
        raise ResumeError(f"No resume details at {path}. Upload your resume in the web app (My resume), "
                          "or copy profiles/example/resume.yml there and edit it.")
    try:
        return parse_resume(yaml.safe_load(path.read_text(encoding="utf-8")))
    except yaml.YAMLError as exc:
        raise ResumeError(f"{path}: not valid YAML ({exc})") from exc


HEADER = "# Your resume details. Private: profiles/local/ is git-ignored.\n# Bullets live in bullets.yml.\n\n"


def _backup(path: Path) -> None:
    if path.is_file():
        path.with_name(path.name + ".bak").write_bytes(path.read_bytes())


def save_resume(resume: Resume, path: Path | None = None) -> Path:
    """Write resume.yml, keeping the previous version as resume.yml.bak."""
    path = Path(path) if path else DEFAULT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    _backup(path)
    body = yaml.safe_dump(resume.to_dict(), sort_keys=False, allow_unicode=True, width=110)
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def _norm(text: str) -> str:
    return " ".join(text.lower().split()).rstrip(".")


def merge_bullets(existing: list[Bullet], new: list[Bullet]) -> tuple[list[Bullet], int, int]:
    """Add new bullets the bank doesn't have yet. Returns (merged, added, already_there)."""
    seen = {_norm(b.text) for b in existing}
    merged, added, dup = list(existing), 0, 0
    for b in new:
        if _norm(b.text) in seen:
            dup += 1
            continue
        seen.add(_norm(b.text))
        merged.append(b)
        added += 1
    return merged, added, dup


def save_bullets(bullets: list[Bullet], path: Path) -> Path:
    """Write bullets.yml (keeping a .bak of the previous version)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _backup(path)
    items = [{"text": b.text, **({"from": b.context} if b.context else {})} for b in bullets]
    body = yaml.safe_dump({"bullets": items}, sort_keys=False, allow_unicode=True, width=110)
    header = ("# My real resume bullets. Private: profiles/local/ is git-ignored.\n"
              "# Rule: only things I actually did. jobtrail picks and rephrases, never adds.\n\n")
    path.write_text(header + body, encoding="utf-8")
    return path
