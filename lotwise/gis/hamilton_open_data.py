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


_SUFFIXES = {
    "street": "ST", "st": "ST", "avenue": "AVE", "ave": "AVE", "road": "RD", "rd": "RD",
    "drive": "DR", "dr": "DR", "crescent": "CRES", "cres": "CRES", "court": "CRT", "crt": "CRT",
    "boulevard": "BLVD", "blvd": "BLVD", "place": "PL", "pl": "PL", "lane": "LANE",
    "way": "WAY", "trail": "TRAIL", "circle": "CIR", "terrace": "TERR", "parkway": "PKY",
}
_DIRECTIONS = {"east": "E", "west": "W", "north": "N", "south": "S", "e": "E", "w": "W", "n": "N", "s": "S"}


def parse_address(address: str) -> tuple[str, str, str | None, str | None] | None:
    """Split "101 Main Street East, Hamilton" into ("101", "MAIN", "ST", "E")."""
    text = re.split(r",", address)[0]
    words = re.findall(r"[A-Za-z0-9']+", text)
    if len(words) < 2 or not re.fullmatch(r"\d+[A-Za-z]?", words[0]):
        return None
    number, rest = words[0].upper(), [w.lower() for w in words[1:]]
    direction = _DIRECTIONS.get(rest[-1]) if len(rest) > 1 else None
    if direction:
        rest = rest[:-1]
    suffix = _SUFFIXES.get(rest[-1]) if len(rest) > 1 else None
    if suffix:
        rest = rest[:-1]
    return number, " ".join(rest).upper().replace("'", "''"), suffix, direction


def geocode(address: str, fetch: Fetch = http_get_json) -> list[dict]:
    """Return matching Hamilton address points (attributes plus x, y in EPSG:26917)."""
    parsed = parse_address(address)
    if parsed is None:
        return []
    number, street, suffix, direction = parsed
    where = [f"NUMBER_COMPLETE = '{number}'", f"UPPER(STREET_NAME) = '{street}'"]
    if suffix:
        where.append(f"UPPER(STREET_SUFFIX_TYPE) = '{suffix}'")
    if direction:
        where.append(f"UPPER(STREET_SUFFIX_DIRECTION) = '{direction}'")
    data = fetch(ADDRESSES, {
        "where": " AND ".join(where),
        "outFields": "NUMBER_COMPLETE,UNIT_NUMBER_COMPLETE,FULL_STREET_NAME,COMMUNITY,POSTAL_CODE",
        "returnGeometry": "true",
        "outSR": SR,
        "resultRecordCount": 10,
    })
    return [
        {**f["attributes"], "x": f["geometry"]["x"], "y": f["geometry"]["y"]}
        for f in data.get("features", [])
    ]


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


def buildings_near(x: float, y: float, radius_m: float = 15.0, fetch: Fetch = http_get_json) -> list[dict]:
    """Building footprints within radius_m of the address point, largest first."""
    rows = _point_query(
        BUILDINGS, x, y, "OBJECTID,Shape__Area", fetch,
        distance=radius_m, units="esriSRUnit_Meter",
    )
    return sorted(rows, key=lambda r: r.get("Shape__Area") or 0, reverse=True)
