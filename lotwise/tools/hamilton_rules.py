"""Deterministic Hamilton suite rules (By-law 05-200, s. 4.33). The LLM calls these; it never
decides zoning itself.

Scope (decided Dec 20 2026): By-law 05-200 only. Parcels under legacy by-laws -> needs_review.
05-200 calls an in-house suite an "Additional Dwelling Unit" (ADU) and a garden or laneway
suite an "Additional Dwelling Unit - Detached". Rule values live in data/hamilton/*.csv,
each row citing its clause; rows stay verified=false until a person checks them.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Optional

from lotwise.config import data_dir

SUPPORTED_DWELLING_TYPES = {"single_detached"}

NOT_CHECKED = [
    "Ontario Building Code (fire separation, egress, ceiling height)",
    "Servicing capacity (water, sewer, hydro) and lot grading",
    "Parking (Section 5) and front-yard landscaping (4.35)",
    "Heritage designation and conservation authority regulation",
    "Official zoning confirmation: ask the City for a Zoning Verification Certificate",
]

INTERNAL_FACTS = ("dwelling_type", "existing_units")
DETACHED_FACTS = (
    "dwelling_type", "existing_units", "lot_area_m2", "lot_width_m", "principal_gfa_m2",
    "principal_ground_floor_m2", "existing_coverage_m2", "rear_yard_depth_m",
    "min_side_yard_m", "has_lane",
)


def _read_csv(*parts: str) -> list[dict[str, str]]:
    path: Path = data_dir().joinpath(*parts)
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _bool(value: str) -> bool:
    return value.strip().lower() == "true"


def _rules() -> dict[str, dict]:
    return {r["key"]: r for r in _read_csv("hamilton", "adu_rules.csv")}


def normalize_bylaw(value: str | None) -> str:
    """'By-law 05-200' / '05-200' / ' 05-200 ' -> '05-200'."""
    return (value or "").upper().replace("BY-LAW", "").replace("BYLAW", "").replace("NO.", "").strip()


def assess_hamilton_suites(
    tool_context: Any,
    dwelling_type: Optional[str] = None,
    existing_units: Optional[int] = None,
    lot_area_m2: Optional[float] = None,
    lot_width_m: Optional[float] = None,
    principal_gfa_m2: Optional[float] = None,
    principal_ground_floor_m2: Optional[float] = None,
    existing_coverage_m2: Optional[float] = None,
    rear_yard_depth_m: Optional[float] = None,
    min_side_yard_m: Optional[float] = None,
    has_lane: Optional[bool] = None,
) -> dict:
    """Check an in-house suite (ADU) and a garden/laneway suite (ADU - Detached) for the parcel
    found by lookup_parcel, against Hamilton By-law 05-200 s. 4.33.

    Call lookup_parcel first. Pass only lot facts the homeowner stated; leave the rest empty.
    A value given here overrides the parcel record. Missing facts give "needs_review" with
    the list of what is missing, never a guess.

    Args:
        dwelling_type: "single_detached", "semi_detached", "townhouse", "duplex" or "triplex".
        existing_units: Dwelling units on the lot today, counting the main house (usually 1).
        lot_area_m2: Lot area in square metres.
        lot_width_m: Lot frontage/width in metres.
        principal_gfa_m2: Gross floor area of the house, all storeys, square metres.
        principal_ground_floor_m2: Ground-floor footprint of the house, square metres.
        existing_coverage_m2: Footprint of all buildings on the lot today (house, garage, sheds).
        rear_yard_depth_m: Distance from the house's rear wall to the rear lot line, metres.
        min_side_yard_m: Width of the narrower side yard, metres.
        has_lane: True if the lot backs onto a public lane.
    """
    parcel = dict(tool_context.state.get("parcel") or {})
    if not parcel:
        return {"status": "error", "reason": "No parcel in session. Call lookup_parcel first."}
    given = {
        "dwelling_type": dwelling_type, "existing_units": existing_units,
        "lot_area_m2": lot_area_m2, "lot_width_m": lot_width_m,
        "principal_gfa_m2": principal_gfa_m2, "principal_ground_floor_m2": principal_ground_floor_m2,
        "existing_coverage_m2": existing_coverage_m2, "rear_yard_depth_m": rear_yard_depth_m,
        "min_side_yard_m": min_side_yard_m, "has_lane": has_lane,
    }
    parcel.update({k: v for k, v in given.items() if v is not None})
    result = assess_parcel(parcel)
    tool_context.state["assessment"] = result
    return result


def assess_parcel(parcel: dict) -> dict:
    """Pure rule check on a parcel dict (see lotwise.tools.parcels for its shape)."""
    bylaw = normalize_bylaw(parcel.get("parent_bylaw"))
    zone_code = parcel.get("zone")
    if bylaw != "05-200":
        return _all_review(
            parcel,
            f"This parcel is zoned under by-law {bylaw or 'unknown'}; "
            "Lotwise covers By-law 05-200 only so far.",
            bylaw=bylaw or None,
        )
    flags = [f for f in parcel.get("exceptions", []) + parcel.get("holdings", []) if f]
    if flags:
        return _all_review(
            parcel,
            f"Site-specific exception or holding provision applies ({', '.join(flags)}); "
            "it can change these rules, so a planner must read it.",
            "05-200",
        )
    zones = {r["zone"]: r for r in _read_csv("hamilton", "zones.csv")}
    zone = zones.get(zone_code)
    if zone is None or not _bool(zone["in_scope"]):
        return _all_review(parcel, f"Zone '{zone_code}' is not handled by Lotwise yet.", "05-200")
    if zone["category"] != "urban_residential":
        return _all_review(parcel, f"Zone category '{zone['category']}' is not handled yet.", "05-200")
    if parcel.get("dwelling_type") and parcel["dwelling_type"] not in SUPPORTED_DWELLING_TYPES:
        return _all_review(
            parcel,
            f"Dwelling type '{parcel['dwelling_type']}' is not handled yet "
            "(single detached only so far).",
            "05-200",
        )

    rules = _rules()
    results = []
    for suite, facts, check in (
        ("internal", INTERNAL_FACTS, _internal),
        ("detached", DETACHED_FACTS, _detached),
    ):
        missing = [f for f in facts if parcel.get(f) is None]
        if missing:
            results.append(_review(suite, f"Need these lot facts from the homeowner: {', '.join(missing)}.", "05-200"))
        else:
            results.append(check(parcel, rules))
    all_verified = all(rules[k]["verified"].lower() == "true" for k in rules)
    return {
        "parcel_id": parcel.get("parcel_id"),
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
        "clause": "; ".join(dict.fromkeys(rules[k]["clause"] for k in keys)),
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


def _detached(p: dict, rules: dict) -> dict:
    reasons: list[str] = []
    if p["existing_units"] >= _num(rules, "max_dwelling_units_per_lot"):
        reasons.append(f"Lot already has {p['existing_units']} units; the maximum is "
                       f"{_num(rules, 'max_dwelling_units_per_lot'):g}.")

    side = _num(rules, "detached_min_side_setback_m")
    rear = _num(rules, "detached_min_rear_setback_m")
    sep = _num(rules, "detached_min_separation_rear_m")
    walkway = _num(rules, "detached_min_walkway_m")

    # Round to the centimetre so float noise (5.2 - 4.0 - 1.2 = 1e-16) can't pass a zero-depth yard.
    usable_depth = round(p["rear_yard_depth_m"] - sep - rear, 2)
    usable_width = round(p["lot_width_m"] - 2 * side, 2)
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
    max_footprint = round(max(min(caps.values()), 0), 1)
    binding = min(caps, key=caps.get)
    max_gfa = min(_num(rules, "detached_max_gfa_m2"), p["principal_gfa_m2"])

    # By-law limits only: no Lotwise-specific minimum size (decided Dec 20 2026).
    if not reasons and max_footprint <= 0:
        reasons.append(f"The by-law leaves no room for a detached suite footprint (limited by {binding}).")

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
        **_cite(rules, "detached_min_side_setback_m", "detached_min_walkway_m",
                "detached_min_separation_rear_m", "detached_max_height_m", "detached_max_gfa_m2",
                "detached_max_combined_coverage_pct", "detached_small_house_footprint_cap_pct"),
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
        "parcel_id": p.get("parcel_id"),
        "zone": p.get("zone"),
        "bylaw": bylaw,
        "results": [_review(s, reason, bylaw) for s in ("internal", "detached")],
        "not_checked": NOT_CHECKED,
        "caveat": "Not assessed automatically; a planner must review this parcel.",
    }
