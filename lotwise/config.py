"""Environment-driven settings. Agent code never branches on LOCAL vs PROD; only config changes."""

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent

MODEL = os.getenv("LOTWISE_MODEL", "gemini-3.8-flash")
ENV = os.getenv("LOTWISE_ENV", "local")


def data_dir() -> Path:
    """Folder holding the rule tables. Read at call time so tests can override it."""
    return Path(os.getenv("LOTWISE_DATA_DIR", PACKAGE_DIR / "data"))
