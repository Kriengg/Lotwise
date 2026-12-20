"""Hamilton ADU building-permit checklist, per suite type.

Items come from data/hamilton/permit_checklist.csv, transcribed from the City's ADU page
(modified Nov 5 2026) and its ADU Requirement Checklist PDF (Jul 2025). Each row cites its
source and stays verified=false until a person checks it. The list is information for the
homeowner, not a substitute for the City's own checklist.
"""

from __future__ import annotations

from lotwise.tools._data import is_true, read_csv

SUITE_TYPES = ("internal", "detached")


def permit_checklist(suite_type: str) -> dict:
    """Return the ordered permit checklist for "internal" or "detached" suites in Hamilton."""
    if suite_type not in SUITE_TYPES:
        raise ValueError(f"suite_type must be one of {SUITE_TYPES}, got {suite_type!r}")
    rows = [
        r for r in read_csv("hamilton", "permit_checklist.csv")
        if suite_type in [s.strip() for s in r["suite_types"].split(";")]
    ]
    rows.sort(key=lambda r: int(r["order"]))
    stages: dict[str, list[dict]] = {}
    for r in rows:
        stages.setdefault(r["stage"], []).append({
            "id": r["id"],
            "item": r["item"],
            "detail": r["detail"],
            "required": r["required"],
            "source_url": r["source_url"],
            "verified": is_true(r["verified"]),
        })
    return {
        "suite_type": suite_type,
        "stages": [{"stage": name, "items": items} for name, items in stages.items()],
        "caveat": "Summarised from the City of Hamilton's ADU page and ADU Requirement Checklist. "
                  "The City's current checklist and your plan reviewer decide what is required.",
    }
