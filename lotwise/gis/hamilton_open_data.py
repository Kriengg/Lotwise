"""Thin client for City of Hamilton open data layers on ArcGIS Online.

Contains public sector Data made available under the City of Hamilton's Open Data Licence.

Layers used (all public, no token):
- Addresses (layer 1): point per municipal address, EPSG:26917.
- Zoning By-law Boundary (layer 1): zone polygons with parent by-law, exceptions, holdings.
- Buildings (layer 8): footprints digitised from aerial photos ("best-fit" rectangles).

Property parcels are NOT used: the Hamilton_Assessment_Parcel service (Teranet data) needs a
token, so lot area, width and yards come from the homeowner for now.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from typing import Any, Callable

BASE = "https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services"
ADDRESSES = f"{BASE}/Addresses/FeatureServer/1/query"
ZONING = f"{BASE}/Zoning_By_law_Boundary/FeatureServer/1/query"
BUILDINGS = f"{BASE}/Buildings/FeatureServer/8/query"
SR = 26917  # NAD83 / UTM zone 17N, metres; native SR of Addresses and Buildings
ATTRIBUTION = (
    "Contains public sector Data made available under the City of Hamilton's Open Data Licence."
)

ZONING_FIELDS = (
    "ZONING_CODE,ZONING_DESC,PARENT_BY_LAW_NUMBER,BY_LAW_NUMBER,URBAN_RURAL_SETTLE,"
    "EXCEPTION1,EXCEPTION2,EXCEPTION3,HOLDING1,HOLDING2,HOLDING3"
)

Fetch = Callable[[str, dict[str, Any]], dict]


def http_get_json(url: str, params: dict[str, Any], timeout: float = 15.0) -> dict:
    query = urllib.parse.urlencode({**params, "f": "json"})
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": "lotwise/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https host)
        data = json.load(resp)
    if "error" in data:
        raise RuntimeError(f"ArcGIS error from {url}: {data['error']}")
    return data


# Values as stored in the Addresses layer (full words, title case), checked live Dec 20 2026.
_SUFFIXES = {
    "st": "Street", "street": "Street", "ave": "Avenue", "av": "Avenue", "avenue": "Avenue",
    "rd": "Road", "road": "Road", "dr": "Drive", "drive": "Drive", "cres": "Crescent",
    "cr": "Crescent", "crescent": "Crescent", "crt": "Court", "ct": "Court", "court": "Court",
    "blvd": "Boulevard", "boulevard": "Boulevard", "pl": "Place", "place": "Place",
    "ln": "Lane", "lane": "Lane", "way": "Way", "trl": "Trail", "trail": "Trail",
    "cir": "Circle", "circle": "Circle", "terr": "Terrace", "ter": "Terrace", "terrace": "Terrace",
    "pkwy": "Parkway", "pky": "Parkway", "parkway": "Parkway", "sq": "Square", "square": "Square",
    "gate": "Gate", "grove": "Grove", "gdns": "Gardens", "gardens": "Gardens", "hts": "Heights",
    "heights": "Heights", "line": "Line", "path": "Path", "row": "Row", "close": "Close",
    "ridge": "Ridge", "rise": "Rise", "green": "Green", "hill": "Hill", "oval": "Oval",
    "sideroad": "Sideroad", "run": "Run", "pass": "Pass", "cove": "Cove", "quay": "Quay",
}
_DIRECTIONS = {
    "e": "East", "east": "East", "w": "West", "west": "West",
    "n": "North", "north": "North", "s": "South", "south": "South",
}
COMMUNITIES = {"ancaster", "dundas", "flamborough", "glanbrook", "hamilton", "stoney creek"}


def parse_address(address: str) -> dict | None:
    """Split "101 Main Street East, Dundas" into number, street, suffix, direction, community.

    Street name is upper-cased and SQL-quote-escaped for the where clause.
    """
    parts = [p.strip() for p in address.split(",")]
    community = next(
        (p.lower() for p in parts[1:] if p.lower().removesuffix(" on").strip() in COMMUNITIES), None
    )
    words = re.findall(r"[A-Za-z0-9']+", parts[0])
    if len(words) < 2 or not re.fullmatch(r"\d+[A-Za-z]?", words[0]):
        return None
    number, rest = words[0].upper(), [w.lower() for w in words[1:]]
    direction = _DIRECTIONS.get(rest[-1]) if len(rest) > 1 else None
    if direction:
        rest = rest[:-1]
    suffix = _SUFFIXES.get(rest[-1]) if len(rest) > 1 else None
    if suffix:
        rest = rest[:-1]
    return {
        "number": number,
        "street": " ".join(rest).upper().replace("'", "''"),
        "suffix": suffix,
        "direction": direction,
        "community": community.removesuffix(" on").strip().title() if community else None,
    }


def geocode(address: str, fetch: Fetch = http_get_json) -> list[dict]:
    """Return matching Hamilton address points (attributes plus x, y in EPSG:26917).

    A community after a comma ("..., Dundas") narrows the match; if that finds nothing
    (people often write "Hamilton" for any part of the city) the filter is dropped.
    """
    parsed = parse_address(address)
    if parsed is None:
        return []
    where = [f"NUMBER_COMPLETE = '{parsed['number']}'", f"UPPER(STREET_NAME) = '{parsed['street']}'"]
    if parsed["suffix"]:
        where.append(f"STREET_SUFFIX_TYPE = '{parsed['suffix']}'")
    if parsed["direction"]:
        where.append(f"STREET_SUFFIX_DIRECTION = '{parsed['direction']}'")
    attempts = [where + [f"COMMUNITY = '{parsed['community']}'"]] if parsed["community"] else []
    attempts.append(where)
    for clause in attempts:
        data = fetch(ADDRESSES, {
            "where": " AND ".join(clause),
            "outFields": "NUMBER_COMPLETE,UNIT_NUMBER_COMPLETE,FULL_STREET_NAME,COMMUNITY,POSTAL_CODE",
            "returnGeometry": "true",
            "outSR": SR,
            "resultRecordCount": 20,
        })
        rows = [
            {**f["attributes"], "x": f["geometry"]["x"], "y": f["geometry"]["y"]}
            for f in data.get("features", [])
        ]
        if rows:
            return rows
    return []


def _point_query(url: str, x: float, y: float, out_fields: str, fetch: Fetch, **extra) -> list[dict]:
    data = fetch(url, {
        "geometry": f"{x},{y}",
        "geometryType": "esriGeometryPoint",
        "inSR": SR,
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": out_fields,
        "returnGeometry": "false",
        **extra,
    })
    return [f["attributes"] for f in data.get("features", [])]


def zoning_at(x: float, y: float, fetch: Fetch = http_get_json) -> list[dict]:
    """Zoning polygons that contain the point (normally exactly one)."""
    return _point_query(ZONING, x, y, ZONING_FIELDS, fetch)


def _contains(ring: list[list[float]], x: float, y: float) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _centroid_distance(ring: list[list[float]], x: float, y: float) -> float:
    cx = sum(p[0] for p in ring) / len(ring)
    cy = sum(p[1] for p in ring) / len(ring)
    return ((cx - x) ** 2 + (cy - y) ** 2) ** 0.5


def main_building(x: float, y: float, radius_m: float = 20.0, fetch: Fetch = http_get_json) -> dict | None:
    """Best guess at the house footprint for an address point: the building that contains the
    point, else the one whose centre is nearest, within radius_m. Area in m2 (EPSG:26917).
    This is an estimate for the homeowner to confirm, never a rule input on its own."""
    data = fetch(BUILDINGS, {
        "geometry": f"{x},{y}",
        "geometryType": "esriGeometryPoint",
        "inSR": SR,
        "spatialRel": "esriSpatialRelIntersects",
        "distance": radius_m,
        "units": "esriSRUnit_Meter",
        "outFields": "OBJECTID,Shape__Area",
        "returnGeometry": "true",
        "outSR": SR,
    })
    best, best_key = None, None
    for f in data.get("features", []):
        ring = (f.get("geometry") or {}).get("rings", [[]])[0]
        if not ring:
            continue
        key = (0 if _contains(ring, x, y) else 1, _centroid_distance(ring, x, y))
        if best_key is None or key < best_key:
            best, best_key = f["attributes"], key
    return best
