"""Site feasibility checks: deterministic, synthetic parcels only."""

from lotwise.tools import feasibility as fz
from lotwise.tools import hamilton_rules as hr
from lotwise.tools.parcels import lookup_parcel


class Ctx:
    def __init__(self):
        self.state = {}


def zoned(address: str) -> Ctx:
    ctx = Ctx()
    assert lookup_parcel(address, ctx)["status"] == "found"
    hr.assess_hamilton_suites(ctx)
    return ctx


def by_type(result: dict) -> dict:
    return {s["suite_type"]: s for s in result["suites"]}


def checks(suite: dict) -> dict:
    return {c["check"]: c for c in suite["checks"]}


def test_requires_zoning_first():
    assert fz.check_site_feasibility(Ctx())["status"] == "error"


def test_missing_facts_ask_the_homeowner_never_guess():
    res = by_type(fz.check_site_feasibility(zoned("101 Example Crescent")))
    assert res["internal"]["status"] == "needs_input"
    assert res["detached"]["status"] == "needs_input"
    det = checks(res["detached"])
    assert det["fire access distance"]["status"] == "needs_input"
    assert "45 m" in det["fire access distance"]["detail"]
    assert det["fire access distance"]["rule_verified"] is False


def test_all_facts_pass():
    ctx = zoned("101 Example Crescent")
    out = fz.check_site_feasibility(
        ctx, municipal_water_sewer=True, path_to_suite_entrance_m=30,
        basement_ceiling_height_m=2.1, basement_clear_under_beams_m=1.9,
        egress_window_area_m2=0.4, egress_window_min_dimension_m=0.4,
    )
    res = by_type(out)
    assert res["internal"]["status"] == "pass"
    assert res["detached"]["status"] == "pass"
    # garden-suite envelope from the zoning tool is carried through
    assert res["detached"]["zoning_envelope"]["max_footprint_m2"] == 66.5
    assert ctx.state["site_checks"] is out
    assert any("Grading" in f for f in res["detached"]["flags_for_professional"])


def test_far_suite_and_low_basement_fail():
    res = by_type(fz.check_site_feasibility(
        zoned("101 Example Crescent"), municipal_water_sewer=True, path_to_suite_entrance_m=52,
        basement_ceiling_height_m=1.80, basement_clear_under_beams_m=1.9,
        egress_window_area_m2=0.30, egress_window_min_dimension_m=0.4,
    ))
    assert res["detached"]["status"] == "fail"
    int_checks = checks(res["internal"])
    assert res["internal"]["status"] == "fail"
    assert int_checks["basement ceiling height"]["status"] == "fail"
    assert int_checks["bedroom egress window area"]["status"] == "fail"
    assert int_checks["clear height under beams and ducts"]["status"] == "pass"


def test_boundary_values_pass():
    res = by_type(fz.check_site_feasibility(
        zoned("101 Example Crescent"), municipal_water_sewer=True, path_to_suite_entrance_m=45,
        basement_ceiling_height_m=1.95, basement_clear_under_beams_m=1.85,
        egress_window_area_m2=0.35, egress_window_min_dimension_m=0.38,
    ))
    assert res["detached"]["status"] == "pass"
    assert res["internal"]["status"] == "pass"


def test_septic_needs_review():
    res = by_type(fz.check_site_feasibility(
        zoned("101 Example Crescent"), municipal_water_sewer=False, path_to_suite_entrance_m=20,
        suite_location="above_grade",
    ))
    assert res["internal"]["status"] == "needs_review"
    assert "basement ceiling height" not in checks(res["internal"])


def test_suite_that_failed_zoning_is_skipped():
    res = by_type(fz.check_site_feasibility(zoned("22 Placeholder Avenue")))
    assert res["detached"]["status"] == "skipped"
    assert res["internal"]["status"] == "needs_input"


def test_legacy_bylaw_parcel_skips_everything():
    res = by_type(fz.check_site_feasibility(zoned("88 Sample Street")))
    assert {s["status"] for s in res.values()} == {"skipped"}
