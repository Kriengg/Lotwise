"""Builds the homeowner report from the deterministic tools, with no LLM in the loop.

The web form gives an address plus the facts the homeowner chose to state. This module runs
the same pure functions the ADK agents call (lookup -> zoning -> site -> money -> permits),
attaches the exact by-law text behind each fail, numbers every source, and returns one dict
that the template renders. Gemini is optional and only adds a plain-language summary
(see narrative.py); every verdict and figure here comes from code and data tables.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, fields
from datetime import date
from typing import Any, Optional

from lotwise.config import data_dir, parcel_source
from lotwise.tools import bylaw_text, feasibility, hamilton_rules, money, parcels, permits, report

SUITES = ("internal", "detached")
SUITE_NAMES = {"internal": "Basement or in-house suite", "detached": "Garden or laneway suite"}
LOT_FACT_FIELDS = (
    "dwelling_type", "existing_units", "lot_area_m2", "lot_width_m", "principal_gfa_m2",
    "principal_ground_floor_m2", "existing_coverage_m2", "rear_yard_depth_m", "min_side_yard_m",
    "has_lane",
)
FACT_LABELS = {
    "dwelling_type": "Dwelling type",
    "existing_units": "Units on the lot today",
    "lot_area_m2": "Lot area (m2)",
    "lot_width_m": "Lot width (m)",
    "principal_gfa_m2": "House floor area, all storeys (m2)",
    "principal_ground_floor_m2": "House ground-floor footprint (m2)",
    "existing_coverage_m2": "Footprint of all buildings today (m2)",
    "rear_yard_depth_m": "Rear yard depth (m)",
    "min_side_yard_m": "Narrower side yard (m)",
    "has_lane": "Backs onto a public lane",
}


@dataclass
class ReportRequest:
    """Everything the form can send. None means the homeowner did not state it."""

    address: str = ""
    # zoning facts
    dwelling_type: Optional[str] = None
    existing_units: Optional[int] = None
    lot_area_m2: Optional[float] = None
    lot_width_m: Optional[float] = None
    principal_gfa_m2: Optional[float] = None
    principal_ground_floor_m2: Optional[float] = None
    existing_coverage_m2: Optional[float] = None
    rear_yard_depth_m: Optional[float] = None
    min_side_yard_m: Optional[float] = None
    has_lane: Optional[bool] = None
    # site facts
    municipal_water_sewer: Optional[bool] = None
    path_to_suite_entrance_m: Optional[float] = None
    suite_location: Optional[str] = None
    basement_ceiling_height_m: Optional[float] = None
    basement_clear_under_beams_m: Optional[float] = None
    egress_window_area_m2: Optional[float] = None
    egress_window_min_dimension_m: Optional[float] = None
    # money facts
    bedrooms: Optional[str] = None
    planned_gfa_m2: Optional[float] = None
    owner_occupied: Optional[bool] = None

    @classmethod
    def field_names(cls) -> list[str]:
        return [f.name for f in fields(cls)]

    def stated(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}


class Sources:
    """Numbers each cited URL once, in order of first use, for [n] footnotes."""

    def __init__(self) -> None:
        self._index: dict[str, int] = {}
        self.items: list[dict] = []

    def cite(self, urls: Optional[str], label: str) -> list[int]:
        """Register one URL, or several separated by ";", and return their numbers."""
        out = []
        for url in (u.strip() for u in (urls or "").split(";")):
            if not url.startswith("https://"):
                continue
            if url not in self._index:
                self._index[url] = len(self.items) + 1
                self.items.append({"n": self._index[url], "url": url, "label": label})
            out.append(self._index[url])
        return out


def _bylaw_consolidation() -> str:
    with (data_dir() / "hamilton" / "sources.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["document"] == bylaw_text.SECTION4_DOC:
                return row["consolidation"].split(" (")[0]
    return "unknown"


def _headline(zoning: dict, site: Optional[dict]) -> dict:
    """One plain verdict per suite, combining the zoning and site results."""
    z = zoning["status"]
    if z == "fail":
        return {"tone": "fail", "text": "Not allowed by the zoning by-law"}
    if z == "needs_review" and _missing_facts(zoning):
        return {"tone": "input", "text": "Add your lot facts to finish the zoning check"}
    if z == "needs_review":
        return {"tone": "review", "text": "Needs a planner's review"}
    s = (site or {}).get("status")
    if s == "fail":
        return {"tone": "fail", "text": "Zoning allows it, but a site check failed"}
    if s == "needs_input":
        return {"tone": "input", "text": "Zoning allows it; answer the site questions to finish"}
    if s == "needs_review":
        return {"tone": "review", "text": "Zoning allows it; a site item needs a professional"}
    return {"tone": "pass", "text": "Looks feasible on zoning and basic site checks"}


def _missing_facts(zoning: dict) -> list[str]:
    for reason in zoning.get("reasons", []):
        if reason.startswith("Need these lot facts"):
            names = reason.split(":", 1)[1].strip().rstrip(".").split(", ")
            return [FACT_LABELS.get(n, n) for n in names]
    return []


def _quotes(zoning: dict) -> list[dict]:
    """Exact by-law text for each clause a failing result cites."""
    if zoning["status"] != "fail" or not zoning.get("clause"):
        return []
    seen, out = set(), []
    for ref in zoning["clause"].split(";"):
        q = bylaw_text.quote_bylaw(ref.strip())
        if q["status"] == "found" and q["clause"] not in seen:
            seen.add(q["clause"])
            out.append(q)
    return out


def build_report(req: ReportRequest, today: Optional[date] = None) -> dict:
    """Run the deterministic pipeline for one request. Never calls Gemini."""
    today = today or date.today()
    address = (req.address or "").strip()
    if not address:
        return {"status": "error", "message": "Enter a street address in Hamilton."}

    found = parcels.lookup_parcel(address)
    if found["status"] != "found":
        return {
            "status": found["status"],
            "message": found.get("reason", "Address lookup failed."),
            "candidates": found.get("candidates", []),
        }

    sources = Sources()
    parcel = dict(found["parcel"])
    stated = req.stated()
    lot_given = {k: stated[k] for k in LOT_FACT_FIELDS if k in stated}
    parcel.update(lot_given)
    assessment = hamilton_rules.assess_parcel(parcel)

    site = feasibility.site_checks(
        assessment,
        municipal_water_sewer=req.municipal_water_sewer,
        path_to_suite_entrance_m=req.path_to_suite_entrance_m,
        basement_ceiling_height_m=req.basement_ceiling_height_m,
        basement_clear_under_beams_m=req.basement_clear_under_beams_m,
        egress_window_area_m2=req.egress_window_area_m2,
        egress_window_min_dimension_m=req.egress_window_min_dimension_m,
        suite_location=req.suite_location,
    )
    site_by_type = {s["suite_type"]: s for s in site["suites"]}

    suites = []
    for z in assessment["results"]:
        t = z["suite_type"]
        s = site_by_type.get(t)
        z_cite = sources.cite(z.get("source_url"), f"City of Hamilton Zoning By-law 05-200, s. 4.33 "
                                                   f"({_bylaw_consolidation()} consolidation)")
        if s and s.get("checks"):
            for c in s["checks"]:
                c["cite"] = sources.cite(c.get("source_url"), f"Site rule: {c.get('clause', c['check'])}")
        econ = money.suite_economics(assessment, parcel, t, req.bedrooms, req.planned_gfa_m2)
        if econ["status"] == "estimated":
            econ["build_cost"]["cite"] = sources.cite(
                econ["build_cost"]["source_url"],
                "City of Hamilton building permit activity reports, Feb-Nov 2026 (declared values)")
            econ["rent"]["cite"] = sources.cite(econ["rent"]["source_url"], econ["rent"]["survey"])
        checklist = permits.permit_checklist(t) if z["status"] == "pass" else None
        if checklist:
            for stage in checklist["stages"]:
                for item in stage["items"]:
                    item["cite"] = sources.cite(item["source_url"], _permit_source_label(item["source_url"]))
        suites.append({
            "suite_type": t,
            "name": z.get("label") or SUITE_NAMES[t],
            "headline": _headline(z, s),
            "zoning": {**z, "cite": z_cite},
            "missing_facts": _missing_facts(z),
            "quotes": _quotes(z),
            "site": s,
            "economics": econ,
            "permits": checklist,
        })

    financing = money.financing_options(assessment, owner_occupied=req.owner_occupied, today=today)
    for p in financing["programs"]:
        p["cite"] = sources.cite(p["source_url"], p["name"])
    for p in financing["not_offered"]:
        p["cite"] = sources.cite(p["source_url"], p["name"])

    live = parcel.get("source") == "hamilton_open_data"
    return {
        "status": "ok",
        "generated": today.isoformat(),
        "address": parcel.get("address", address),
        "parcel": {
            "zone": assessment.get("zone") or parcel.get("zone"),
            "bylaw": assessment.get("bylaw") or parcel.get("parent_bylaw"),
            "source": "City of Hamilton open data (live)" if live else "Synthetic test parcel",
            "attribution": parcel.get("attribution"),
            "building_footprint_estimate_m2": parcel.get("building_footprint_estimate_m2"),
            "facts": [
                {"label": FACT_LABELS[k], "value": parcel.get(k),
                 "from": "you" if k in lot_given else ("test record" if not live else "not known")}
                for k in LOT_FACT_FIELDS
            ],
        },
        "suites": suites,
        "financing": financing,
        "not_checked": assessment.get("not_checked", []),
        "caveats": [c for c in (assessment.get("caveat"), site.get("caveat"), financing.get("caveat")) if c],
        "disclaimer": report.get_disclaimer()["disclaimer"],
        "bylaw_consolidation": _bylaw_consolidation(),
        "sources": sources.items,
        "parcel_source": parcel_source(),
    }


def _permit_source_label(url: str) -> str:
    if url.endswith(".pdf") and "checklist" in url:
        return "City of Hamilton, ADU Requirement Checklist (Jul 2025)"
    if "water-pipe" in url:
        return "City of Hamilton, water pipe sizing form (more than one dwelling unit)"
    if url.endswith("additional-dwelling-units"):
        return "City of Hamilton, Additional Dwelling Units page (modified Nov 5 2026)"
    return "City of Hamilton: " + url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
