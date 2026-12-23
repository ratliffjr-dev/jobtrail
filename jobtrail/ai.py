"""Optional local AI (Ollama) that rephrases one bullet. Never sees anything but that bullet.

Ollama runs on this machine, so nothing leaves it (rule 3). If it isn't running, jobtrail
falls back to keyword-only tailoring. Every rewrite is still checked by review.py.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence

from jobtrail import http

PROMPT = """Rewrite this resume bullet so it reads naturally for a job posting that emphasizes: {focus}.

Rules:
- Keep every fact exactly the same. Do not add tools, skills, numbers, employers or results.
- Do not claim more ownership: never turn "helped" or "built" into "led" or "spearheaded".
- Do not undersell either: keep strong verbs like built, designed, automated, wrote.
- Keep precise technical terms word for word (e.g. zero-downtime, rolling updates, self-healing).
- Keep what each verb means: pushing an image is not deploying it; configuring is not building.
- No buzzwords (seamless, robust, leverage, cutting-edge). Do not make it longer.
- You may reorder and reword. Use the posting's wording only for things the bullet already says.
- One sentence, starting with a past-tense verb.
- Reply with only the rewritten bullet, nothing else.

Original: {bullet}"""

_PREFIX = re.compile(r"^(rewritten( bullet)?|bullet|here.*?:)\s*:?\s*", re.IGNORECASE)


def settings() -> tuple[str, str]:
    url = os.environ.get("OLLAMA_URL", "").strip().rstrip("/")
    return url, os.environ.get("OLLAMA_MODEL", "llama3.1:8b").strip()


def clean(reply: str) -> str:
    """Models add chatter ('Here is...'), quotes and bullet marks. Keep the sentence."""
    lines = [ln.strip() for ln in reply.strip().splitlines() if ln.strip()]
    if not lines:
        return ""
    line = lines[-1] if len(lines) > 1 and lines[0].endswith(":") else lines[0]
    line = _PREFIX.sub("", line).lstrip("-*• ").strip()
    return line.strip('"“”\'').strip()


def rephrase(bullet: str, focus: Sequence[str], url: str, model: str,
             post: Callable | None = None) -> str:
    """Ask Ollama for one rewrite. Raises http.FetchError if Ollama isn't reachable."""
    post = post or http.post_json
    payload = {
        "model": model,
        "prompt": PROMPT.format(focus=", ".join(focus) or "the role", bullet=bullet),
        "stream": False,
        "options": {"temperature": 0},
    }
    data = post(f"{url}/api/generate", payload)
    if not isinstance(data, dict) or not isinstance(data.get("response"), str):
        raise http.FetchError("unexpected reply from Ollama")
    return clean(data["response"])


def rephraser(enabled: bool):
    """(rephrase function, "") for packet.build, or (None, reason) when AI is off or not set up."""
    if not enabled:
        return None, ""
    url, model = settings()
    if not url:
        return None, "AI needs OLLAMA_URL in .env. Showing your originals only."
    return (lambda bullet, focus: rephrase(bullet, focus, url, model)), ""
