"""Deterministic Hamilton suite rules (By-law 05-200, s. 4.33). The LLM calls these; it never
decides zoning itself.

Scope (decided Dec 20 2026): By-law 05-200 only. Parcels under legacy by-laws -> needs_review.
05-200 calls an in-house suite an "Additional Dwelling Unit" (ADU) and a garden or laneway
suite an "Additional Dwelling Unit - Detached". Rule values live in data/hamilton/*.csv,
each row citing its clause; rows stay verified=false until a person checks them.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from lotwise.config import data_dir

SUPPORTED_DWELLING_TYPES = {"single_detached"}

NOT_CHECKED = [
    "Ontario Building Code (fire separation, egress, ceiling height)",
    "Servicing capacity (water, sewer, hydro) and lot grading",
    "Parking (Section 5) and front-yard landscaping (4.35)",
    "Heritage designation, conservation authority and site-specific exceptions",
]


def _read_csv(*parts: str) -> list[dict[str, str]]:
    path: Path = data_dir().joinpath(*parts)
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _normalize(address: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", address.lower()).strip()


def _bool(value: str) -> bool:
    return value.strip().lower() == "true"


_FLOATS = (
    "lot_area_m2", "lot_width_m", "principal_gfa_m2", "principal_ground_floor_m2",
    "existing_coverage_m2", "rear_yard_depth_m", "min_side_yard_m",
)


def _parcel(row: dict[str, str]) -> dict:
    p: dict = {k: row[k] for k in ("parcel_id", "address", "zone", "dwelling_type")}
    p.update({k: float(row[k]) for k in _FLOATS})
    p["existing_units"] = int(row["existing_units"])
    p["has_lane"] = _bool(row["has_lane"])
    return p


def _find_parcel(parcel_id: str) -> dict | None:
    for row in _read_csv("synthetic", "parcels.csv"):
        if row["parcel_id"] == parcel_id:
            return _parcel(row)
    return None


def _rules() -> dict[str, dict]:
    return {r["key"]: r for r in _read_csv("hamilton", "adu_rules.csv")}


def _assumptions() -> dict[str, float]:
    return {r["key"]: float(r["value"]) for r in _read_csv("hamilton", "product_assumptions.csv")}


def lookup_parcel(address: str) -> dict:
    """Find a parcel by street address in the Hamilton parcel table.

    Phase 1a still reads synthetic parcels only. Matching ignores case and punctuation,
    and "Hamilton" may be omitted.

    Args:
        address: Street address as the homeowner typed it, e.g. "101 Example Crescent".

    Returns:
        {"status": "found", "parcel": {...}} or {"status": "not_found", "reason": ...}.
    """
    wanted = _normalize(address).removesuffix(" on").removesuffix(" hamilton").strip()
    for row in _read_csv("synthetic", "parcels.csv"):
        if _normalize(row["address"]).removesuffix(" hamilton") == wanted:
            return {"status": "found", "parcel": _parcel(row), "data_source": "synthetic"}
    return {"status": "not_found", "reason": f"No parcel matches '{address}'."}


def assess_hamilton_suites(parcel_id: str) -> dict:
    """Check an in-house suite (ADU) and a garden/laneway suite (ADU - Detached) for a parcel
    against Hamilton By-law 05-200 s. 4.33.

    Returns status "pass", "fail" or "needs_review" per suite type, with reasons, the clause
    and amending by-laws cited, and (for a detached suite) the largest footprint and floor area
    the rules leave room for.

    Args:
        parcel_id: The parcel_id returned by lookup_parcel, e.g. "SYN-0001".
    """
    parcel = _find_parcel(parcel_id)
    if parcel is None:
        return {"status": "not_found", "reason": f"Unknown parcel_id '{parcel_id}'."}

    zones = {r["zone"]: r for r in _read_csv("hamilton", "zones.csv")}
    zone = zones.get(parcel["zone"])
    if zone is None:
        return _all_review(parcel, f"Zone '{parcel['zone']}' is not in the Hamilton zone table.")
    if not _bool(zone["in_scope"]):
        return _all_review(
            parcel,
            f"Zone '{parcel['zone']}' falls under by-law {zone['bylaw']}; "
            "Lotwise covers By-law 05-200 only so far.",
            bylaw=zone["bylaw"],
        )
    if zone["category"] != "urban_residential":
        return _all_review(parcel, f"Zone category '{zone['category']}' is not handled yet.", "05-200")
    if parcel["dwelling_type"] not in SUPPORTED_DWELLING_TYPES:
        return _all_review(
            parcel,
            f"Dwelling type '{parcel['dwelling_type']}' is not handled yet "
            "(single detached only so far).",
            "05-200",
        )

    rules = _rules()
    results = [_internal(parcel, rules), _detached(parcel, rules, _assumptions())]
    all_verified = all(rules[k]["verified"].lower() == "true" for k in rules)
    return {
        "parcel_id": parcel_id,
        "zone": f"{zone['zone']} ({zone['name']}, s. {zone['section']})",
        "bylaw": "05-200",
        "results": results,
        "not_checked": NOT_CHECKED,
        "caveat": (
            "Rule values are transcribed from the by-law but not yet checked by a person."
            if not all_verified
            else "Rules checked against the by-law; professional and City review still required."
        ),
    }


def _num(rules: dict, key: str) -> float:
    return float(rules[key]["value"])


def _cite(rules: dict, *keys: str) -> dict:
    first = rules[keys[0]]
    return {
        "bylaw": "05-200",
        "clause": first["clause"],
        "amending_bylaws": first["amending_bylaws"],
        "source_url": first["source_url"],
        "rule_verified": all(rules[k]["verified"].lower() == "true" for k in keys),
    }


def _internal(p: dict, rules: dict) -> dict:
    reasons: list[str] = []
    max_units = _num(rules, "max_dwelling_units_per_lot")
    max_adu = _num(rules, "internal_max_adu_single_detached")
    existing_adus = p["existing_units"] - 1
    if p["existing_units"] >= max_units:
        reasons.append(f"Lot already has {p['existing_units']} units; the maximum is {max_units:g}.")
    elif existing_adus >= max_adu:
        reasons.append(f"Single detached dwelling already has {existing_adus} ADUs; the maximum is {max_adu:g}.")
    return {
        "suite_type": "internal",
        "label": "Basement or in-house suite (Additional Dwelling Unit)",
        "status": "fail" if reasons else "pass",
        "reasons": reasons or ["Zoning permits an additional dwelling unit inside the house."],
        **_cite(rules, "max_dwelling_units_per_lot", "internal_max_adu_single_detached"),
    }


def _detached(p: dict, rules: dict, assumptions: dict) -> dict:
    reasons: list[str] = []
    if p["existing_units"] >= _num(rules, "max_dwelling_units_per_lot"):
        reasons.append(f"Lot already has {p['existing_units']} units; the maximum is "
                       f"{_num(rules, 'max_dwelling_units_per_lot'):g}.")

    side = _num(rules, "detached_min_side_setback_m")
    rear = _num(rules, "detached_min_rear_setback_m")
    sep = _num(rules, "detached_min_separation_rear_m")
    walkway = _num(rules, "detached_min_walkway_m")

    usable_depth = p["rear_yard_depth_m"] - sep - rear
    usable_width = p["lot_width_m"] - 2 * side
    if usable_depth <= 0:
        reasons.append(
            f"Rear yard is {p['rear_yard_depth_m']:g} m deep; it needs more than {sep + rear:g} m "
            f"({sep:g} m from the house plus a {rear:g} m rear setback)."
        )
    if not p["has_lane"] and p["min_side_yard_m"] < walkway:
        reasons.append(
            f"Side yard is {p['min_side_yard_m']:g} m; a {walkway:g} m walkway to the suite is required "
            "and the lot has no lane."
        )

    coverage_cap = p["lot_area_m2"] * _num(rules, "detached_max_combined_coverage_pct") / 100
    coverage_room = coverage_cap - p["existing_coverage_m2"]
    caps = {
        "lot coverage": coverage_room,
        "rear yard envelope": max(usable_depth, 0) * max(usable_width, 0),
    }
    if p["principal_ground_floor_m2"] <= _num(rules, "detached_small_house_ground_floor_m2"):
        caps["70% of house ground floor"] = (
            p["principal_ground_floor_m2"] * _num(rules, "detached_small_house_footprint_cap_pct") / 100
        )
    max_footprint = max(min(caps.values()), 0)
    binding = min(caps, key=caps.get)
    max_gfa = min(_num(rules, "detached_max_gfa_m2"), p["principal_gfa_m2"])

    min_viable = assumptions["min_viable_detached_footprint_m2"]
    if not reasons and max_footprint < min_viable:
        reasons.append(
            f"Rules leave room for only {max_footprint:.0f} m2 of footprint (limited by {binding}); "
            f"Lotwise treats under {min_viable:g} m2 as impractical (product threshold, not a by-law rule)."
        )

    return {
        "suite_type": "detached",
        "label": "Laneway suite" if p["has_lane"] else "Garden suite",
        "status": "fail" if reasons else "pass",
        "reasons": reasons or ["Fits the setback, separation, walkway and coverage rules."],
        "envelope": {
            "max_footprint_m2": round(max_footprint, 1),
            "limited_by": binding,
            "max_gfa_m2": max_gfa,
            "max_height_m": _num(rules, "detached_max_height_m"),
            "location": "rear and/or interior side yard only",
        },
        **_cite(rules, "detached_min_rear_setback_m", "detached_min_separation_rear_m",
                "detached_max_combined_coverage_pct", "detached_max_gfa_m2"),
    }


def _review(suite: str, reason: str, bylaw: str | None) -> dict:
    return {
        "suite_type": suite,
        "status": "needs_review",
        "reasons": [reason],
        "bylaw": bylaw,
        "clause": None,
        "rule_verified": False,
    }


def _all_review(p: dict, reason: str, bylaw: str | None = None) -> dict:
    return {
        "parcel_id": p["parcel_id"],
        "zone": p["zone"],
        "bylaw": bylaw,
        "results": [_review(s, reason, bylaw) for s in ("internal", "detached")],
        "not_checked": NOT_CHECKED,
        "caveat": "Not assessed automatically; a planner must review this parcel.",
    }
