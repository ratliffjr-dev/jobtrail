"""Settings from the environment, with an optional git-ignored .env file (rule 4)."""
from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: Path = Path(".env")) -> None:
    """Read KEY=value lines from .env without overriding real environment variables."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def data_dir() -> Path:
    path = Path(os.environ.get("JOBTRAIL_DATA", "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path
