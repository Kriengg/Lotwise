"""Small helpers shared by the Phase 2 tools: read a data table, cite a row."""

from __future__ import annotations

import csv
from typing import Optional

from lotwise.config import data_dir


def read_csv(*parts: str) -> list[dict[str, str]]:
    with data_dir().joinpath(*parts).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def keyed(rows: list[dict[str, str]], key: str = "key") -> dict[str, dict[str, str]]:
    return {r[key]: r for r in rows}


def is_true(value: Optional[str]) -> bool:
    return (value or "").strip().lower() == "true"


def num(value: Optional[str]) -> Optional[float]:
    value = (value or "").strip()
    return float(value) if value else None


def community_of(parcel: dict) -> str:
    """'101 Main St, Dundas' -> 'Dundas'. Falls back to 'Hamilton'."""
    if parcel.get("community"):
        return str(parcel["community"]).strip().title()
    address = str(parcel.get("address") or "")
    return address.rsplit(",", 1)[1].strip().title() if "," in address else "Hamilton"
