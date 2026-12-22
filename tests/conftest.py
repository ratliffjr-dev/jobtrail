"""Shared test setup.

Keep every test isolated from the developer's own machine: jobtrail reads `.env` from the
current folder, so a real `.env` (with OLLAMA_URL set) would leak into tests that expect
no AI. Each test runs from its own empty temp folder instead of the repo.
"""
import pytest


@pytest.fixture(autouse=True)
def isolated_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
