"""Environment-driven settings. Agent code never branches on LOCAL vs PROD; only config changes."""

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent

MODEL = os.getenv("LOTWISE_MODEL", "gemini-3.8-flash")
ENV = os.getenv("LOTWISE_ENV", "local")


def data_dir() -> Path:
    """Folder holding the rule tables. Read at call time so tests can override it."""
    return Path(os.getenv("LOTWISE_DATA_DIR", PACKAGE_DIR / "data"))


def parcel_source() -> str:
    """Where lookup_parcel gets data: "synthetic" (default, offline) or "hamilton_open_data"
    (live City of Hamilton ArcGIS layers). Read at call time so tests can override it."""
    return os.getenv("LOTWISE_PARCEL_SOURCE", "synthetic")
