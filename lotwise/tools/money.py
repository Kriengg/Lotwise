"""Deterministic money tools: build-cost range, CMHC rent range, simple payback, and the
financing programs a Hamilton homeowner can use for a new suite.

Every number comes from data/hamilton/*.csv with a source URL; the LLM only explains it.
Costs are declared construction values on real City of Hamilton permits (2026). Rents are
CMHC's October 2026 Rental Market Survey. See data/hamilton/README.md for method and limits.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from lotwise.tools._data import community_of, is_true, num, read_csv

BEDROOMS = {"studio": "studio", "0": "studio", "bachelor": "studio", "1": "1", "2": "2", "3": "3"}
DEFAULT_RENT_GEOGRAPHY = "Hamilton City (Zones 1-6)"
FALLBACK_RENT_GEOGRAPHY = "Hamilton CMA"

COST_EXCLUDES = [
    "Design and permit-drawing fees, permit fees, surveys and grading plans",
    "Appliances and furnishings",
    "Service upgrades beyond what was on the permit (new water or sewer lateral, hydro)",
    "HST treatment, financing costs, and contingency",
]
PAYBACK_EXCLUDES = [
    "property tax increase, insurance, maintenance and utilities paid by the owner",
    "mortgage interest and CMHC premium",
    "income tax on rent",
]


def _bedroom_key(bedrooms: Any) -> Optional[str]:
    return BEDROOMS.get(str(bedrooms).strip().lower()) if bedrooms is not None else None


def build_cost(suite_type: str, gfa_m2: Optional[float] = None) -> dict:
    rows = {r["suite_type"]: r for r in read_csv("hamilton", "build_costs.csv")}
    row = rows[suite_type]
    low, mid, high = (float(row[k]) for k in ("low", "mid", "high"))
    if row["basis"] == "per_m2":
        if not gfa_m2:
            raise ValueError("gfa_m2 is required for a per-m2 cost basis")
        low, mid, high = (v * gfa_m2 for v in (low, mid, high))
        basis = f"{gfa_m2:g} m2 x ${float(row['low']):,.0f}-${float(row['high']):,.0f}/m2 (median ${float(row['mid']):,.0f})"
    else:
        basis = "per suite"
    return {
        "low": round(low, -2), "mid": round(mid, -2), "high": round(high, -2),
        "basis": basis,
        "sample_size": int(row["sample_size"]),
        "method": row["method"],
        "source_url": row["source_url"],
        "verified": is_true(row["verified"]),
        "excludes": COST_EXCLUDES,
        "small_sample": int(row["sample_size"]) < 20,
    }


def rent_estimate(community: str, bedrooms: str) -> dict:
    zones = {r["community"]: r["geography"] for r in read_csv("hamilton", "rent_zones.csv")}
    geography = zones.get(community, DEFAULT_RENT_GEOGRAPHY)
    rows = {(r["geography"], r["bedrooms"]): r for r in read_csv("hamilton", "rents.csv")}
    row = rows[(geography, bedrooms)]
    notes = []
    if num(row["vacant_avg_rent"]) is None or num(row["vacancy_pct"]) is None:
        notes.append(f"CMHC suppressed some {geography} figures for this size; Hamilton CMA used instead.")
        geography = FALLBACK_RENT_GEOGRAPHY
        row = rows[(geography, bedrooms)]
    low, high = float(row["occupied_avg_rent"]), float(row["vacant_avg_rent"])
    if "d" in (row["occupied_quality"], row["vacant_quality"]):
        notes.append("CMHC rates one of these figures 'poor, use with caution'.")
    return {
        "geography": geography,
        "bedrooms": bedrooms,
        "monthly_low": low,
        "monthly_high": high,
        "low_is": "average rent of occupied purpose-built apartments (many long-term tenants)",
        "high_is": "average asking rent of vacant purpose-built apartments (closer to a new lease)",
        "vacancy_pct": float(row["vacancy_pct"]),
        "survey": f"CMHC Rental Market Survey, {row['survey']}, tables {row['tables']}",
        "source_url": row["source_url"],
        "verified": is_true(row["verified"]),
        "notes": notes + [
            "CMHC surveys purpose-built rentals, not basement or garden suites; a suite's rent "
            "depends on size, finish, light and separate entrance."
        ],
    }


def _grant(cost: float) -> float:
    row = {r["id"]: r for r in read_csv("hamilton", "financing_programs.csv")}["hamilton_adu_multiplex_grant"]
    return min(cost * float(row["pct_of_costs"]) / 100, float(row["max_amount"]))


def _payback_years(cost: float, monthly_rent: float, vacancy_pct: float) -> float:
    return round(cost / (monthly_rent * 12 * (1 - vacancy_pct / 100)), 1)


def suite_economics(
    assessment: dict,
    parcel: dict,
    suite_type: str,
    bedrooms: Any,
    planned_gfa_m2: Optional[float] = None,
) -> dict:
    """Pure function. See estimate_suite_economics for args."""
    z = {r["suite_type"]: r for r in assessment.get("results", [])}.get(suite_type)
    if not z or z["status"] != "pass":
        return {"suite_type": suite_type, "status": "skipped",
                "reason": f"Zoning status is {z['status'] if z else 'missing'}; no estimate."}
    bed = _bedroom_key(bedrooms)
    if bed is None:
        return {"suite_type": suite_type, "status": "needs_input",
                "reason": "Ask the homeowner how many bedrooms the suite would have (studio, 1, 2 or 3)."}

    notes: list[str] = []
    gfa = None
    if suite_type == "detached":
        env = z["envelope"]
        largest_one_storey = min(env["max_footprint_m2"], env["max_gfa_m2"])
        if planned_gfa_m2 is None:
            gfa = largest_one_storey
            notes.append(f"Sized at {gfa:g} m2, the largest one-storey suite the zoning envelope allows "
                         f"(limited by {env['limited_by']}). Give a planned size to refine.")
        else:
            gfa = min(planned_gfa_m2, env["max_gfa_m2"])
            if planned_gfa_m2 > env["max_gfa_m2"]:
                notes.append(f"Planned {planned_gfa_m2:g} m2 exceeds the {env['max_gfa_m2']:g} m2 by-law "
                             "maximum; costed at the maximum.")
            if gfa > env["max_footprint_m2"]:
                notes.append(f"{gfa:g} m2 is larger than the {env['max_footprint_m2']:g} m2 footprint "
                             "limit, so it would need two storeys (max height "
                             f"{env['max_height_m']:g} m).")
        if gfa <= 0:
            return {"suite_type": suite_type, "status": "skipped",
                    "reason": "Zoning envelope leaves no floor area to cost."}

    cost = build_cost(suite_type, gfa)
    rent = rent_estimate(community_of(parcel), bed)
    rent_mid = (rent["monthly_low"] + rent["monthly_high"]) / 2
    scenarios = {
        "optimistic": (cost["low"], rent["monthly_high"]),
        "central": (cost["mid"], rent_mid),
        "conservative": (cost["high"], rent["monthly_low"]),
    }
    payback = {}
    for name, (c, r) in scenarios.items():
        grant = _grant(c)
        payback[name] = {
            "cost": c,
            "monthly_rent": round(r),
            "years": _payback_years(c, r, rent["vacancy_pct"]),
            "years_with_hamilton_grant": _payback_years(c - grant, r, rent["vacancy_pct"]),
            "hamilton_grant_if_approved": round(grant),
        }
    return {
        "suite_type": suite_type,
        "label": z.get("label"),
        "status": "estimated",
        "gfa_m2": gfa,
        "build_cost": cost,
        "rent": rent,
        "simple_payback": payback,
        "payback_method": (
            "cost / (monthly rent x 12 x (1 - CMHC vacancy rate)). Excludes "
            + "; ".join(PAYBACK_EXCLUDES) + "."
        ),
        "notes": notes,
    }


def estimate_suite_economics(
    tool_context: Any,
    suite_type: str,
    bedrooms: Optional[str] = None,
    planned_gfa_m2: Optional[float] = None,
) -> dict:
    """Estimate build cost, rent and simple payback for one suite type that passed zoning.

    Call after assess_hamilton_suites, once per suite type. Pass only what the homeowner said.

    Args:
        suite_type: "internal" (basement or in-house suite) or "detached" (garden/laneway suite).
        bedrooms: "studio", "1", "2" or "3". Required; if unknown, leave empty and ask.
        planned_gfa_m2: Planned floor area of a detached suite in m2. If empty, the tool uses the
            largest one-storey size the zoning envelope allows.
    """
    assessment = tool_context.state.get("assessment")
    parcel = tool_context.state.get("parcel") or {}
    if not assessment:
        return {"status": "error", "reason": "No zoning result in session. Run assess_hamilton_suites first."}
    if suite_type not in ("internal", "detached"):
        return {"status": "error", "reason": "suite_type must be 'internal' or 'detached'."}
    result = suite_economics(assessment, parcel, suite_type, bedrooms, planned_gfa_m2)
    tool_context.state.setdefault("economics", {})[suite_type] = result
    return result


# ---------------------------------------------------------------- financing


def _premium(total_loan: float, increase: float, value: float) -> dict:
    ltv = total_loan / value * 100
    for row in read_csv("hamilton", "cmhc_refinance_premiums.csv"):
        if ltv <= float(row["ltv_max_pct"]) + 1e-9:
            on_total = total_loan * float(row["total_loan_premium_pct"]) / 100
            on_increase = increase * float(row["increase_premium_pct"]) / 100
            return {
                "ltv_pct": round(ltv, 1),
                "premium": round(min(on_total, on_increase)),
                "rule": "lesser of the total-loan rate x total loan and the increase rate x increase",
                "source_url": row["source_url"],
            }
    return {"ltv_pct": round(ltv, 1), "premium": None, "rule": "LTV above 90%: not insurable"}


def financing_options(
    assessment: dict,
    as_improved_value: Optional[float] = None,
    existing_mortgage_balance: Optional[float] = None,
    project_cost: Optional[float] = None,
    owner_occupied: Optional[bool] = None,
    permit_issue_date: Optional[str] = None,
    expected_occupancy_date: Optional[str] = None,
    today: Optional[date] = None,
) -> dict:
    """Pure function. See list_financing_options for args."""
    today = today or date.today()
    programs = read_csv("hamilton", "financing_programs.csv")
    passing = [r["suite_type"] for r in assessment.get("results", []) if r["status"] == "pass"]
    out, excluded = [], []
    for p in programs:
        base = {
            "id": p["id"], "name": p["name"], "level": p["level"], "kind": p["kind"],
            "summary": p["summary"], "conditions": p["conditions"],
            "source_url": p["source_url"], "verified": is_true(p["verified"]),
        }
        if p["status"] != "active":
            excluded.append({"name": p["name"], "why_not": p["summary"], "source_url": p["source_url"]})
            continue
        if p["id"] == "cmhc_secondary_suite_refinance":
            base.update(_cmhc(p, as_improved_value, existing_mortgage_balance, project_cost, owner_occupied))
        elif p["id"] == "hamilton_adu_multiplex_grant":
            base.update(_hamilton_grant(p, project_cost, permit_issue_date, expected_occupancy_date, today))
        out.append(base)
    return {
        "eligible_suite_types": passing,
        "programs": out,
        "not_offered": excluded,
        "caveat": "Program terms change and funds are limited; confirm with the lender, insurer or City "
                  "before relying on them. Lotwise does not give financial advice.",
    }


def _cmhc(p, value, balance, cost, owner_occupied) -> dict:
    checks, numbers = [], {}
    max_value = float(p["max_as_improved_value"])
    if owner_occupied is None:
        checks.append("needs_input: is the home (or one unit) occupied by the owner or a relative rent-free?")
    elif not owner_occupied:
        checks.append("fail: an owner or relative must live in one unit rent-free.")
    if value is None:
        checks.append("needs_input: estimated property value after the suite is built (as-improved value).")
    elif value >= max_value:
        checks.append(f"fail: as-improved value must be under ${max_value:,.0f}.")
    else:
        max_loan = value * float(p["max_ltv_pct"]) / 100
        numbers["max_insured_mortgage"] = round(max_loan)
        if balance is not None:
            room = max_loan - balance
            numbers["room_for_suite"] = round(max(room, 0))
            if cost is not None:
                total = balance + min(cost, max(room, 0))
                numbers["premium"] = _premium(total, min(cost, max(room, 0)), value)
                if cost > room:
                    checks.append(f"warn: project cost exceeds room under 90% LTV by ${cost - room:,.0f}.")
        else:
            checks.append("needs_input: current mortgage balance, to compute room for the suite.")
    return {
        "status": "fail" if any(c.startswith("fail") for c in checks)
        else "needs_input" if any(c.startswith("needs_input") for c in checks) else "likely_eligible",
        "checks": checks,
        "numbers": numbers,
        "max_amortization_years": int(p["max_amortization_years"]),
    }


def _hamilton_grant(p, cost, permit_issue_date, expected_occupancy_date, today) -> dict:
    checks, numbers = [], {}
    start, deadline = date.fromisoformat(p["start_date"]), date.fromisoformat(p["deadline"])
    checks.append("confirm: the property is in the Housing for Hamilton Community Improvement Project "
                  "Area and not in Sub Area 2 Roxborough (ask the Housing Secretariat).")
    if today > deadline:
        checks.append(f"fail: program deadline {deadline.isoformat()} has passed.")
    if permit_issue_date:
        if date.fromisoformat(permit_issue_date) < start:
            checks.append(f"fail: building permit must be issued on or after {start.isoformat()}.")
    if expected_occupancy_date:
        if date.fromisoformat(expected_occupancy_date) > deadline:
            checks.append(f"fail: occupancy permit is needed by {deadline.isoformat()} at the latest.")
    else:
        days = (deadline - today).days
        checks.append(f"timing: occupancy must be reached by {deadline.isoformat()} ({days} days from "
                      "today) or within 18 months of conditional approval, whichever is earlier.")
    if cost is not None:
        grant = min(cost * float(p["pct_of_costs"]) / 100, float(p["max_amount"]))
        numbers["grant_up_to"] = round(grant)
        numbers["first_advance_up_to"] = round(min(grant * 0.2, 8000))
    return {
        "status": "fail" if any(c.startswith("fail") for c in checks) else "check_with_city",
        "checks": checks,
        "numbers": numbers,
    }


def list_financing_options(
    tool_context: Any,
    as_improved_value: Optional[float] = None,
    existing_mortgage_balance: Optional[float] = None,
    project_cost: Optional[float] = None,
    owner_occupied: Optional[bool] = None,
    permit_issue_date: Optional[str] = None,
    expected_occupancy_date: Optional[str] = None,
) -> dict:
    """List financing programs for a new suite in Hamilton and check basic eligibility.

    Call after assess_hamilton_suites. Pass only figures the homeowner gave; if project_cost
    is unknown, use the central build cost from estimate_suite_economics and say so.

    Args:
        as_improved_value: Estimated property value after the suite is built, CAD.
        existing_mortgage_balance: Current mortgage balance, CAD (0 if none).
        project_cost: Expected suite construction cost, CAD.
        owner_occupied: True if the owner or a relative lives in one unit rent-free.
        permit_issue_date: Building permit issue date, YYYY-MM-DD, if already issued.
        expected_occupancy_date: Expected occupancy permit date, YYYY-MM-DD.
    """
    assessment = tool_context.state.get("assessment")
    if not assessment:
        return {"status": "error", "reason": "No zoning result in session. Run assess_hamilton_suites first."}
    result = financing_options(assessment, as_improved_value, existing_mortgage_balance, project_cost,
                               owner_occupied, permit_issue_date, expected_occupancy_date)
    tool_context.state["financing"] = result
    return result
