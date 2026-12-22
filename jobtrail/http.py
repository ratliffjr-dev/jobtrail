"""Tiny HTTP client: HTTPS only, a clear User-Agent, a timeout. Swappable in tests.

One exception: plain HTTP is allowed to this machine only (localhost), for a local Ollama.
"""
from __future__ import annotations

import json
import urllib.request
from urllib.parse import urlparse

USER_AGENT = "jobtrail/0.1 (+https://github.com/ratliffjr-dev/jobtrail; public APIs only)"
TIMEOUT = 15
AI_TIMEOUT = 120          # a local model can take a while to load on first use
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class FetchError(RuntimeError):
    """A source could not be fetched or understood."""


def get_text(url: str) -> str:
    if urlparse(url).scheme != "https":
        raise FetchError(f"refusing non-HTTPS URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 (scheme checked above)
            return resp.read().decode("utf-8", errors="replace")
    except Exception as exc:  # network errors, HTTP 4xx/5xx, timeouts
        raise FetchError(f"{type(exc).__name__}: {exc}") from exc


def get_json(url: str):
    text = get_text(url)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise FetchError(f"not JSON ({exc.msg})") from exc


def post_json(url: str, payload: dict, timeout: int = AI_TIMEOUT):
    """POST JSON and parse the JSON reply. HTTPS anywhere, or plain HTTP to localhost only."""
    parts = urlparse(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOOPBACK):
        raise FetchError(f"refusing URL (HTTPS, or HTTP to localhost only): {url}")
    body = json.dumps(payload).encode()
    headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (scheme checked above)
            text = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        raise FetchError(f"{type(exc).__name__}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise FetchError(f"not JSON ({exc.msg})") from exc
