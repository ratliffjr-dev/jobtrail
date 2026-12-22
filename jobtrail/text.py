"""Small text helpers shared by the adapters and the keyword matcher."""
from __future__ import annotations

import html
import re

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_REMOTE = re.compile(r"(?<![a-z])remote(?![a-z])", re.IGNORECASE)


def html_to_text(raw: str | None) -> str:
    """HTML (possibly entity-escaped, as Greenhouse returns it) -> plain text."""
    if not raw:
        return ""
    text = html.unescape(html.unescape(raw))       # Greenhouse double-escapes
    text = _TAG.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


def looks_remote(*fields: str | None) -> bool:
    return any(f and _REMOTE.search(f) for f in fields)
