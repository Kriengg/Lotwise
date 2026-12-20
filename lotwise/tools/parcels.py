"""lookup_parcel: address -> parcel record (zone, by-law, exceptions, lot facts if known).

Source is chosen by LOTWISE_PARCEL_SOURCE:
- "synthetic" (default): data/synthetic/parcels.csv, fully offline, every lot fact filled.
- "hamilton_open_data": live City of Hamilton layers (checked live Dec 20 2026). Gives zone, parent by-law, exceptions,
  holdings and a building-footprint estimate. Lot area, width and yards are NOT public
  (the assessment-parcel layer needs a token), so the homeowner supplies them.

The record is saved to session state["parcel"] so assess_hamilton_suites reads the zone
from data, not from the model's transcription.
"""

from __future__ import annotations

import csv
import re
from typing import Any, Optional

from lotwise.config import data_dir, parcel_source
from lotwise.gis import hamilton_open_data as hod

_FLOATS = (
    "lot_area_m2", "lot_width_m", "principal_gfa_m2", "principal_ground_floor_m2",
    "existing_coverage_m2", "rear_yard_depth_m", "min_side_yard_m",
)
LOT_FACTS = (*_FLOATS, "dwelling_type", "existing_units", "has_lane")


def _normalize(address: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", address.lower()).strip()


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(";") if v.strip()]


def _synthetic_row(row: dict[str, str]) -> dict:
    p: dict = {k: row[k] for k in ("parcel_id", "address", "zone", "parent_bylaw", "dwelling_type")}
    p.update({k: float(row[k]) for k in _FLOATS})
    p["existing_units"] = int(row["existing_units"])
    p["has_lane"] = row["has_lane"].strip().lower() == "true"
    p["exceptions"] = _split(row.get("exceptions"))
    p["holdings"] = []
    p["source"] = "synthetic"
    return p


def _lookup_synthetic(address: str) -> dict:
    wanted = _normalize(address).removesuffix(" on").removesuffix(" hamilton").strip()
    path = data_dir() / "synthetic" / "parcels.csv"
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if _normalize(row["address"]).removesuffix(" hamilton") == wanted:
                return {"status": "found", "parcel": _synthetic_row(row)}
    return {"status": "not_found", "reason": f"No parcel matches '{address}'."}


def _lookup_hamilton(address: str, fetch: hod.Fetch) -> dict:
    points = hod.geocode(address, fetch=fetch)
    if not points:
        return {"status": "not_found", "reason": f"No Hamilton municipal address matches '{address}'."}
    distinct = {(p["NUMBER_COMPLETE"], p["FULL_STREET_NAME"], p.get("COMMUNITY")) for p in points}
    if len(distinct) > 1:
        return {
            "status": "ambiguous",
            "reason": "More than one address matches; ask the homeowner which one.",
            "candidates": sorted(f"{n} {s}, {c}" for n, s, c in distinct),
        }
    pt = points[0]
    zones = hod.zoning_at(pt["x"], pt["y"], fetch=fetch)
    if not zones:
        return {"status": "not_found", "reason": "Address found but no zoning polygon covers it."}
    if len({z["ZONING_CODE"] for z in zones}) > 1:
        return {
            "status": "ambiguous",
            "reason": "Address point sits on a zone boundary; a planner must confirm the zone.",
            "candidates": sorted({z["ZONING_CODE"] for z in zones}),
        }
    z = zones[0]
    building = hod.main_building(pt["x"], pt["y"], fetch=fetch)
    footprint = round(building["Shape__Area"], 1) if building else None
    parcel: dict[str, Any] = {
        "parcel_id": f"HAM-{pt['NUMBER_COMPLETE']}-{pt['FULL_STREET_NAME']}".replace(" ", "_"),
        "address": f"{pt['NUMBER_COMPLETE']} {pt['FULL_STREET_NAME']}, {pt.get('COMMUNITY') or 'Hamilton'}",
        "zone": z.get("ZONING_CODE"),
        "zone_desc": z.get("ZONING_DESC"),
        "parent_bylaw": z.get("PARENT_BY_LAW_NUMBER"),
        "urban_rural": z.get("URBAN_RURAL_SETTLE"),
        "exceptions": [z.get(f"EXCEPTION{i}") for i in (1, 2, 3) if z.get(f"EXCEPTION{i}")],
        "holdings": [z.get(f"HOLDING{i}") for i in (1, 2, 3) if z.get(f"HOLDING{i}")],
        "source": "hamilton_open_data",
        "attribution": hod.ATTRIBUTION,
        "building_footprint_estimate_m2": footprint,
    }
    for fact in LOT_FACTS:
        parcel.setdefault(fact, None)
    return {
        "status": "found",
        "parcel": parcel,
        "ask_homeowner": [
            "dwelling type and number of units today",
            "lot area and width",
            "house gross floor area and ground-floor footprint"
            + (f" (aerial footprint estimate: {footprint} m2, confirm it)" if footprint else ""),
            "footprint of all buildings on the lot (house, garage, sheds)",
            "rear yard depth behind the house and narrower side yard width",
            "whether the lot backs onto a public lane",
        ],
    }


def lookup_parcel(address: str, tool_context: Optional[Any] = None) -> dict:
    """Find a Hamilton parcel by street address and record its zone and governing by-law.

    Args:
        address: Street address as the homeowner typed it, e.g. "101 Example Crescent".

    Returns:
        {"status": "found", "parcel": {...}, "ask_homeowner": [...]} or status "not_found" /
        "ambiguous" with a reason. Facts that are None must come from the homeowner.
    """
    source = parcel_source()
    if source == "hamilton_open_data":
        out = _lookup_hamilton(address, fetch=hod.http_get_json)
    elif source == "synthetic":
        out = _lookup_synthetic(address)
    else:
        return {"status": "error", "reason": f"Unknown LOTWISE_PARCEL_SOURCE '{source}'."}
    if out["status"] == "found" and tool_context is not None:
        tool_context.state["parcel"] = out["parcel"]
    return out
