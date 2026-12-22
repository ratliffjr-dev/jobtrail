"""Your bullet bank: real resume bullets, kept private in profiles/local/bullets.yml.

The bank is personal data, so it lives in the git-ignored profiles/local/ folder (rule 4).
profiles/example/bullets.yml is a committed template with made-up bullets.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from jobtrail.profiles import PROFILES_ROOT

DEFAULT_PATH = PROFILES_ROOT / "local" / "bullets.yml"


class BulletError(ValueError):
    """The bullet bank is missing or invalid. The message lists every problem found."""


@dataclass(frozen=True)
class Bullet:
    text: str
    context: str = ""   # where it happened, e.g. "Acme Corp, Systems Administrator"


def parse_bullets(data, source: str = "<bullets>") -> list[Bullet]:
    if not isinstance(data, dict) or not isinstance(data.get("bullets"), list) or not data["bullets"]:
        raise BulletError(f"{source}: needs a top-level 'bullets:' list with at least one bullet")
    bullets: list[Bullet] = []
    errors: list[str] = []
    for i, item in enumerate(data["bullets"]):
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            errors.append(f"bullets[{i}]: must be text or a mapping with 'text:'")
            continue
        text, context = item.get("text"), item.get("from", "")
        if not isinstance(text, str) or not text.strip():
            errors.append(f"bullets[{i}].text: required, non-empty text")
            continue
        if not isinstance(context, str):
            errors.append(f"bullets[{i}].from: must be text")
            continue
        bullets.append(Bullet(" ".join(text.split()), context.strip()))
    if errors:
        raise BulletError(f"{source} has {len(errors)} problem(s):\n  - " + "\n  - ".join(errors))
    return bullets


def load_bullets(path: Path | None = None) -> list[Bullet]:
    path = Path(path) if path else DEFAULT_PATH
    if not path.is_file():
        raise BulletError(
            f"No bullet bank at {path}.\n"
            "  Start from the template:\n"
            "    mkdir -p profiles/local && cp profiles/example/bullets.yml profiles/local/bullets.yml\n"
            "  Then replace the examples with your real bullets."
        )
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise BulletError(f"{path}: not valid YAML ({exc})") from exc
    return parse_bullets(data, str(path))
