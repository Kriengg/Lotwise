"""Deterministic site checks that run after zoning: fire access, servicing, basement code
minimums, and flags a professional must clear. The LLM calls check_site_feasibility; it never
judges a measurement itself.

Thresholds live in data/hamilton/site_rules.csv, each row with its source and verified=false
until a person checks it against the Ontario Building Code.
"""

from __future__ import annotations

from typing import Any, Optional

from lotwise.tools._data import is_true, keyed, read_csv

GRADING_URL = (
    "https://www.hamilton.ca/build-invest-grow/construction-renovation/"
    "residential-building-renovation/additional-dwelling-units"
)

ALWAYS_FLAG = [
    "Water and sewer lateral size and condition: a plumber or engineer must confirm the existing "
    "services can carry another unit, or whether a new or upsized service is needed.",
    "Electrical service capacity for another unit (ESA and the utility).",
    "Heritage designation, conservation authority regulation and other approvals: the City's ADU "
    "page says these may apply; confirm with Zoning before design.",
]
DETACHED_FLAGS = [
    "Grading and drainage: Hamilton requires a professional grading design for some detached ADUs "
    f"(see {GRADING_URL}).",
    "Spatial separation and fire-resistance of walls near lot lines and the house (OBC Part 9): "
    "set by the designer.",
]
INTERNAL_FLAGS = [
    "Fire separation between units, interconnected smoke and CO alarms, and separate heating or "
    "smoke-tight ducting (OBC 9.10 and Part 11): set by the designer.",
]


def _rules() -> dict[str, dict]:
    return keyed(read_csv("hamilton", "site_rules.csv"))


def _check(name: str, status: str, detail: str, rule: Optional[dict] = None) -> dict:
    out = {"check": name, "status": status, "detail": detail}
    if rule:
        out.update({
            "clause": rule["clause"],
            "source_url": rule["source_url"],
            "rule_verified": is_true(rule["verified"]),
        })
    return out


def _min_check(name: str, value: Optional[float], rule: dict, unit: str, ask: str) -> dict:
    limit = float(rule["value"])
    if value is None:
        return _check(name, "needs_input", f"Ask the homeowner: {ask} (minimum {limit:g} {unit}).", rule)
    if value >= limit:
        return _check(name, "pass", f"{value:g} {unit} meets the {limit:g} {unit} minimum.", rule)
    return _check(name, "fail", f"{value:g} {unit} is below the {limit:g} {unit} minimum.", rule)


def site_checks(
    assessment: dict,
    municipal_water_sewer: Optional[bool] = None,
    path_to_suite_entrance_m: Optional[float] = None,
    basement_ceiling_height_m: Optional[float] = None,
    basement_clear_under_beams_m: Optional[float] = None,
    egress_window_area_m2: Optional[float] = None,
    egress_window_min_dimension_m: Optional[float] = None,
    suite_location: Optional[str] = None,
) -> dict:
    """Pure function over the zoning assessment dict. See check_site_feasibility for args."""
    rules = _rules()
    by_type = {r["suite_type"]: r for r in assessment.get("results", [])}
    suites = []
    for suite_type in ("internal", "detached"):
        z = by_type.get(suite_type)
        if not z or z["status"] != "pass":
            suites.append({
                "suite_type": suite_type,
                "status": "skipped",
                "reason": f"Zoning status is {z['status'] if z else 'missing'}; site checks run only "
                          "after zoning passes.",
            })
            continue

        checks = []
        if municipal_water_sewer is None:
            checks.append(_check("municipal servicing", "needs_input",
                                 "Ask the homeowner whether the house is on City water and sewer."))
        elif municipal_water_sewer:
            checks.append(_check("municipal servicing", "pass",
                                 "On City water and sewer; capacity still needs a plumber's check."))
        else:
            checks.append(_check("municipal servicing", "needs_review",
                                 "Private well or septic: septic capacity for another unit needs an "
                                 "OBC Part 8 review by a qualified designer."))

        flags = list(ALWAYS_FLAG)
        if suite_type == "detached":
            rule = rules["fire_access_max_distance_m"]
            limit = float(rule["value"])
            if path_to_suite_entrance_m is None:
                checks.append(_check(
                    "fire access distance", "needs_input",
                    f"Ask the homeowner: walking distance along the side-yard path from the street to "
                    f"the suite's entrance (maximum {limit:g} m).", rule))
            elif path_to_suite_entrance_m <= limit:
                checks.append(_check(
                    "fire access distance", "pass",
                    f"{path_to_suite_entrance_m:g} m from the street is within {limit:g} m.", rule))
            else:
                checks.append(_check(
                    "fire access distance", "fail",
                    f"{path_to_suite_entrance_m:g} m from the street exceeds {limit:g} m; fire hoses "
                    "may not reach. A designer would need an alternative such as sprinklers, "
                    "subject to City approval.", rule))
            flags += DETACHED_FLAGS
            envelope = z.get("envelope") or {}
        else:
            envelope = None
            if suite_location in (None, "basement"):
                checks += [
                    _min_check("basement ceiling height", basement_ceiling_height_m,
                               rules["basement_min_ceiling_height_m"], "m",
                               "finished basement ceiling height"),
                    _min_check("clear height under beams and ducts", basement_clear_under_beams_m,
                               rules["basement_min_clear_under_beams_m"], "m",
                               "lowest clearance under beams or ducts"),
                    _min_check("bedroom egress window area", egress_window_area_m2,
                               rules["egress_window_min_area_m2"], "m2",
                               "openable area of each bedroom window"),
                    _min_check("bedroom egress window smallest dimension", egress_window_min_dimension_m,
                               rules["egress_window_min_dimension_m"], "m",
                               "narrowest openable width or height of each bedroom window"),
                ]
            flags += INTERNAL_FLAGS

        statuses = {c["status"] for c in checks}
        overall = ("fail" if "fail" in statuses
                   else "needs_input" if "needs_input" in statuses
                   else "needs_review" if "needs_review" in statuses
                   else "pass")
        suite = {
            "suite_type": suite_type,
            "label": z.get("label"),
            "status": overall,
            "checks": checks,
            "flags_for_professional": flags,
        }
        if envelope is not None:
            suite["zoning_envelope"] = envelope
        suites.append(suite)

    return {
        "suites": suites,
        "caveat": "Code thresholds are transcribed, not yet checked by a person. Site checks screen "
                  "for obvious problems only; a designer and the City's ADU team make the final call.",
    }


def check_site_feasibility(
    tool_context: Any,
    municipal_water_sewer: Optional[bool] = None,
    path_to_suite_entrance_m: Optional[float] = None,
    basement_ceiling_height_m: Optional[float] = None,
    basement_clear_under_beams_m: Optional[float] = None,
    egress_window_area_m2: Optional[float] = None,
    egress_window_min_dimension_m: Optional[float] = None,
    suite_location: Optional[str] = None,
) -> dict:
    """Screen each suite type that passed zoning for site problems: servicing, fire access for
    a garden/laneway suite, and basement height and egress-window minimums for an in-house suite.

    Call after assess_hamilton_suites. Pass only facts the homeowner stated; leave the rest
    empty and the result lists what to ask.

    Args:
        municipal_water_sewer: True if the house is on City water and sewer, False if well/septic.
        path_to_suite_entrance_m: Walking distance from the street to the detached suite's door, m.
        basement_ceiling_height_m: Finished ceiling height in the basement, m.
        basement_clear_under_beams_m: Lowest clearance under beams or ducts, m.
        egress_window_area_m2: Openable area of the smallest bedroom window, m2.
        egress_window_min_dimension_m: Narrowest openable width or height of that window, m.
        suite_location: "basement" (default) or "above_grade" for the in-house suite.
    """
    assessment = tool_context.state.get("assessment")
    if not assessment:
        return {"status": "error", "reason": "No zoning result in session. Run assess_hamilton_suites first."}
    result = site_checks(
        assessment, municipal_water_sewer, path_to_suite_entrance_m, basement_ceiling_height_m,
        basement_clear_under_beams_m, egress_window_area_m2, egress_window_min_dimension_m,
        suite_location,
    )
    tool_context.state["site_checks"] = result
    return result
