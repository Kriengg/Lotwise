"""Money tools: deterministic, synthetic parcels, values from data/hamilton tables."""

from datetime import date

import pytest

from lotwise.tools import hamilton_rules as hr
from lotwise.tools import money
from lotwise.tools._data import read_csv
from lotwise.tools.parcels import lookup_parcel


class Ctx:
    def __init__(self):
        self.state = {}


def zoned(address: str) -> Ctx:
    ctx = Ctx()
    assert lookup_parcel(address, ctx)["status"] == "found"
    hr.assess_hamilton_suites(ctx)
    return ctx


# ------------------------------------------------------------------ data tables


@pytest.mark.parametrize("table", [
    "build_costs.csv", "rents.csv", "financing_programs.csv", "cmhc_refinance_premiums.csv",
    "site_rules.csv",
])
def test_every_row_cites_a_source_and_is_unverified(table):
    rows = read_csv("hamilton", table)
    assert rows
    for r in rows:
        assert r["source_url"].startswith("https://"), r
        assert r["verified"] == "false", "flip only in a PR that names who checked it"


def test_canada_secondary_suite_loan_is_never_offered():
    rows = {r["id"]: r for r in read_csv("hamilton", "financing_programs.csv")}
    assert rows["canada_secondary_suite_loan"]["status"] == "excluded"


def test_rent_zones_cover_every_rent_geography_used():
    geos = {r["geography"] for r in read_csv("hamilton", "rents.csv")}
    for r in read_csv("hamilton", "rent_zones.csv"):
        assert r["geography"] in geos


# ------------------------------------------------------------------ economics


def test_requires_zoning_first():
    assert money.estimate_suite_economics(Ctx(), "internal", "1")["status"] == "error"


def test_bedrooms_missing_asks_instead_of_guessing():
    out = money.estimate_suite_economics(zoned("101 Example Crescent"), "internal")
    assert out["status"] == "needs_input"
    assert "bedrooms" in out["reason"]


def test_internal_suite_uses_permit_quartiles_and_cmhc_rents():
    ctx = zoned("101 Example Crescent")
    out = money.estimate_suite_economics(ctx, "internal", "1")
    assert out["status"] == "estimated"
    assert (out["build_cost"]["low"], out["build_cost"]["mid"], out["build_cost"]["high"]) == (55400, 60000, 74200)
    rent = out["rent"]
    assert rent["geography"] == "Hamilton City (Zones 1-6)"
    assert (rent["monthly_low"], rent["monthly_high"], rent["vacancy_pct"]) == (1345, 1509, 5.6)
    # conservative: 74,200 / (1,345 x 12 x 0.944) = 4.9 years
    assert out["simple_payback"]["conservative"]["years"] == 4.9
    # grant: min(70% x 74,200, 40,000) = 40,000
    assert out["simple_payback"]["conservative"]["hamilton_grant_if_approved"] == 40000
    assert ctx.state["economics"]["internal"] is out


def test_detached_defaults_to_largest_one_storey_envelope():
    out = money.estimate_suite_economics(zoned("101 Example Crescent"), "detached", "1")
    # zoning envelope: footprint 66.5 m2 (70% of 95 m2 house), GFA cap 75 m2
    assert out["gfa_m2"] == 66.5
    assert out["build_cost"]["mid"] == round(66.5 * 2732, -2)
    assert out["build_cost"]["small_sample"] is True
    assert "largest one-storey" in out["notes"][0]


def test_detached_planned_size_capped_at_bylaw_gfa():
    out = money.estimate_suite_economics(zoned("101 Example Crescent"), "detached", "2", planned_gfa_m2=90)
    assert out["gfa_m2"] == 75
    assert any("exceeds the 75 m2" in n for n in out["notes"])
    assert any("two storeys" in n for n in out["notes"])


def test_failed_zoning_suite_is_skipped():
    out = money.estimate_suite_economics(zoned("22 Placeholder Avenue"), "detached", "1")
    assert out["status"] == "skipped"


def test_payback_ranges_are_ordered():
    pb = money.estimate_suite_economics(zoned("101 Example Crescent"), "internal", "2")["simple_payback"]
    assert pb["optimistic"]["years"] < pb["central"]["years"] < pb["conservative"]["years"]
    assert all(p["years_with_hamilton_grant"] < p["years"] for p in pb.values())


def test_suppressed_zone_figure_falls_back_to_cma():
    rent = money.rent_estimate("Dundas", "3")
    assert rent["geography"] == "Hamilton CMA"
    assert any("suppressed" in n for n in rent["notes"])


def test_stoney_creek_maps_to_zone_7():
    assert money.rent_estimate("Stoney Creek", "2")["geography"].startswith("Zone 7")


# ------------------------------------------------------------------ financing


def assessment(address="101 Example Crescent"):
    return zoned(address).state["assessment"]


def test_financing_lists_active_programs_and_excludes_cancelled():
    out = money.financing_options(assessment(), today=date(2026, 12, 20))
    ids = [p["id"] for p in out["programs"]]
    assert ids == ["cmhc_secondary_suite_refinance", "hamilton_adu_multiplex_grant"]
    assert any("Secondary Suite Loan" in x["name"] for x in out["not_offered"])
    cmhc = out["programs"][0]
    assert cmhc["status"] == "needs_input"


def test_cmhc_refinance_numbers():
    out = money.financing_options(
        assessment(), as_improved_value=900_000, existing_mortgage_balance=400_000,
        project_cost=60_000, owner_occupied=True, today=date(2026, 12, 20),
    )
    cmhc = out["programs"][0]
    assert cmhc["status"] == "likely_eligible"
    assert cmhc["numbers"]["max_insured_mortgage"] == 810_000
    assert cmhc["numbers"]["room_for_suite"] == 410_000
    prem = cmhc["numbers"]["premium"]
    # 460k / 900k = 51.1% LTV -> 0.60% band; min(460k x 0.6%, 60k x 0.6%) = 360
    assert prem["ltv_pct"] == 51.1
    assert prem["premium"] == 360


def test_cmhc_high_ltv_uses_increase_rate_when_cheaper():
    prem = money._premium(total_loan=800_000, increase=80_000, value=900_000)
    # 88.9% LTV -> 3.10% x 800k = 24,800 vs 6.25% x 80k = 5,000
    assert prem["premium"] == 5000


def test_cmhc_fails_over_two_million_or_not_owner_occupied():
    out = money.financing_options(assessment(), as_improved_value=2_100_000, owner_occupied=False,
                                  today=date(2026, 12, 20))
    cmhc = out["programs"][0]
    assert cmhc["status"] == "fail"
    assert len([c for c in cmhc["checks"] if c.startswith("fail")]) == 2


def test_hamilton_grant_amount_and_deadline():
    out = money.financing_options(assessment(), project_cost=50_000, today=date(2026, 12, 20))
    grant = out["programs"][1]
    assert grant["numbers"] == {"grant_up_to": 35_000, "first_advance_up_to": 7_000}
    assert grant["status"] == "check_with_city"
    late = money.financing_options(assessment(), expected_occupancy_date="2027-09-01",
                                   today=date(2026, 12, 20))["programs"][1]
    assert late["status"] == "fail"
    expired = money.financing_options(assessment(), today=date(2027, 8, 5))["programs"][1]
    assert expired["status"] == "fail"


def test_list_financing_options_writes_state():
    ctx = zoned("101 Example Crescent")
    out = money.list_financing_options(ctx, project_cost=60_000)
    assert ctx.state["financing"] is out
