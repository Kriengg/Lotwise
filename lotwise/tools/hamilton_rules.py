"""Deterministic Hamilton suite rules. The LLM calls these; it never decides zoning itself.

Phase 0 scope: Hamilton Zoning By-law 05-200 only (assumption, see data/hamilton/README.md).
All rule values are placeholders until Phase 1 transcribes and verifies them.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from lotwise.config import data_dir

SUITE_TYPES = ("basement", "garden", "laneway")


def _read_csv(*parts: str) -> list[dict[str, str]]:
    path: Path = data_dir().joinpath(*parts)
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _normalize(address: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", address.lower()).strip()


def _bool(value: str) -> bool:
    return value.strip().lower() == "true"


def lookup_parcel(address: str) -> dict:
    """Find a parcel by street address in the Hamilton parcel table.

    Phase 0 reads synthetic parcels only. Matching ignores case and punctuation,
    and "Hamilton" may be omitted.

    Args:
        address: Street address as the homeowner typed it, e.g. "101 Example Crescent".

    Returns:
        {"status": "found", "parcel": {...}} or {"status": "not_found", "reason": ...}.
    """
    wanted = _normalize(address).removesuffix(" hamilton").removesuffix(" on").strip()
    for row in _read_csv("synthetic", "parcels.csv"):
        full = _normalize(row["address"])
        if full == wanted or full.removesuffix(" hamilton") == wanted:
            return {
                "status": "found",
                "parcel": {
                    "parcel_id": row["parcel_id"],
                    "address": row["address"],
                    "zone": row["zone"],
                    "lot_area_m2": float(row["lot_area_m2"]),
                    "lot_frontage_m": float(row["lot_frontage_m"]),
                    "rear_yard_m": float(row["rear_yard_m"]),
                    "side_yard_m": float(row["side_yard_m"]),
                    "has_lane": _bool(row["has_lane"]),
                },
                "data_source": "synthetic",
            }
    return {"status": "not_found", "reason": f"No parcel matches '{address}'."}


def assess_hamilton_suites(
    zone: str,
    lot_area_m2: float,
    rear_yard_m: float,
    side_yard_m: float,
    has_lane: bool,
) -> dict:
    """Check each suite type (basement, garden, laneway) against Hamilton rule tables.

    Use the values returned by lookup_parcel. Returns one result per suite type with
    status "pass", "fail" or "needs_review", the reasons, and the by-law it cites.

    Args:
        zone: Zoning code from lookup_parcel, e.g. "R1".
        lot_area_m2: Lot area in square metres.
        rear_yard_m: Available distance to the rear lot line for a detached suite, metres.
        side_yard_m: Narrowest side yard, metres.
        has_lane: True if the lot backs onto a public lane.
    """
    zone_map = {r["zone"]: r for r in _read_csv("hamilton", "bylaw_map.csv")}
    mapping = zone_map.get(zone)
    if mapping is None:
        return _all_review(zone, f"Zone '{zone}' is not in the Hamilton by-law map.")
    if not _bool(mapping["in_scope"]):
        return _all_review(
            zone,
            f"Zone '{zone}' falls under by-law {mapping['bylaw']}; "
            "only By-law 05-200 is covered so far.",
            bylaw=mapping["bylaw"],
        )

    rules = {
        r["suite_type"]: r
        for r in _read_csv("hamilton", "suite_rules.csv")
        if r["zone"] == zone
    }
    results = []
    for suite in SUITE_TYPES:
        rule = rules.get(suite)
        if rule is None:
            results.append(_review(suite, f"No rule row for {zone}/{suite}.", mapping["bylaw"]))
            continue
        reasons: list[str] = []
        if not _bool(rule["permitted"]):
            reasons.append(f"{suite} suites are not permitted in zone {zone}.")
        else:
            if lot_area_m2 < float(rule["min_lot_area_m2"]):
                reasons.append(
                    f"Lot area {lot_area_m2:g} m2 is below the {float(rule['min_lot_area_m2']):g} m2 minimum."
                )
            if rear_yard_m < float(rule["min_rear_setback_m"]):
                reasons.append(
                    f"Rear yard {rear_yard_m:g} m is below the {float(rule['min_rear_setback_m']):g} m setback."
                )
            if side_yard_m < float(rule["min_side_setback_m"]):
                reasons.append(
                    f"Side yard {side_yard_m:g} m is below the {float(rule['min_side_setback_m']):g} m setback."
                )
            if _bool(rule["requires_lane"]) and not has_lane:
                reasons.append("A laneway suite needs a public lane at the rear of the lot.")
        results.append(
            {
                "suite_type": suite,
                "status": "fail" if reasons else "pass",
                "reasons": reasons or ["Meets every rule in the table."],
                "bylaw": rule["bylaw"],
                "section": rule["section"],
                "rule_verified": _bool(rule["verified"]),
            }
        )

    unverified = any(not r.get("rule_verified", False) for r in results)
    return {
        "zone": zone,
        "bylaw": mapping["bylaw"],
        "results": results,
        "caveat": (
            "Rule values are UNVERIFIED placeholders; do not rely on this result."
            if unverified
            else "Rules transcribed from the by-law; professional and City review still required."
        ),
    }


def _review(suite: str, reason: str, bylaw: str | None) -> dict:
    return {
        "suite_type": suite,
        "status": "needs_review",
        "reasons": [reason],
        "bylaw": bylaw,
        "section": None,
        "rule_verified": False,
    }


def _all_review(zone: str, reason: str, bylaw: str | None = None) -> dict:
    return {
        "zone": zone,
        "bylaw": bylaw,
        "results": [_review(s, reason, bylaw) for s in SUITE_TYPES],
        "caveat": "Not assessed automatically; a planner must review this parcel.",
    }
