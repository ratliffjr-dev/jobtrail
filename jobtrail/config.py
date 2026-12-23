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
    """The data folder as an absolute path, so every part of jobtrail agrees on where it is.

    A relative JOBTRAIL_DATA (like ./data) is resolved against the current folder once, here.
    Left relative, Flask's send_file would look for it inside the jobtrail/web package instead.
    """
    path = Path(os.environ.get("JOBTRAIL_DATA", "data")).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path
