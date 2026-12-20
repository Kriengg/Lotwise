"""Deterministic tests: no LLM, no API key, synthetic data only."""

import shutil

import pytest

from lotwise.config import PACKAGE_DIR
from lotwise.tools import hamilton_rules as hr
from lotwise.tools.parcels import lookup_parcel
from lotwise.tools.report import DISCLAIMER, get_disclaimer


class Ctx:
    """Stand-in for ADK's ToolContext: only .state is used."""

    def __init__(self):
        self.state = {}


def run(address: str, **facts) -> dict:
    ctx = Ctx()
    assert lookup_parcel(address, ctx)["status"] == "found"
    return hr.assess_hamilton_suites(ctx, **facts)


def by_type(result: dict) -> dict:
    return {r["suite_type"]: r for r in result["results"]}


def test_assess_without_lookup_is_an_error():
    assert hr.assess_hamilton_suites(Ctx())["status"] == "error"


def test_roomy_r1_lot_passes_both_and_is_capped_by_small_house_rule():
    out = run("101 Example Crescent")
    res = by_type(out)
    assert res["internal"]["status"] == "pass"
    det = res["detached"]
    assert det["status"] == "pass"
    assert det["label"] == "Laneway suite"
    # house ground floor 95 m2 <= 105 m2, so footprint cap is 70% of 95 = 66.5 m2
    assert det["envelope"]["max_footprint_m2"] == 66.5
    assert det["envelope"]["limited_by"] == "70% of house ground floor"
    assert det["envelope"]["max_gfa_m2"] == 75
    assert det["envelope"]["max_height_m"] == 6.0
    assert det["clause"] == "4.33.2 d); 4.33.2 f); 4.33.2 g) i); 4.33.2 h); 4.33.2 i); 4.33.2 i) i); 4.33.2 i) ii)"
    assert "05-200" in out["bylaw"]


def test_shallow_narrow_lot_fails_detached_but_allows_internal():
    res = by_type(run("22 Placeholder Avenue"))
    assert res["internal"]["status"] == "pass"
    reasons = " ".join(res["detached"]["reasons"])
    assert res["detached"]["status"] == "fail"
    assert "Rear yard is 5 m deep" in reasons
    assert "walkway" in reasons


def test_small_coverage_headroom_still_passes_with_by_law_envelope():
    det = by_type(run("7 Testing Road"))["detached"]
    # 45% of 700 = 315 m2 cap, 300 m2 already built -> 15 m2 left; no non-by-law minimum applies
    assert det["status"] == "pass"
    assert det["envelope"]["limited_by"] == "lot coverage"
    assert det["envelope"]["max_footprint_m2"] == 15.0


def test_no_coverage_left_fails(tmp_path, monkeypatch):
    shutil.copytree(PACKAGE_DIR / "data", tmp_path, dirs_exist_ok=True)
    parcels = tmp_path / "synthetic" / "parcels.csv"
    parcels.write_text(parcels.read_text().replace("700,18.0,220,140,300,", "700,18.0,220,140,320,"))
    monkeypatch.setenv("LOTWISE_DATA_DIR", str(tmp_path))
    det = by_type(run("7 Testing Road"))["detached"]
    assert det["status"] == "fail"
    assert "no room" in det["reasons"][0]


def test_lot_at_unit_cap_fails_both():
    res = by_type(run("40 Stub Court"))
    assert res["internal"]["status"] == "fail"
    assert res["detached"]["status"] == "fail"


@pytest.mark.parametrize(
    "address, fragment",
    [
        ("88 Sample Street", "Lotwise covers By-law 05-200 only"),
        ("15 Mockingbird Mews", "not handled by Lotwise yet"),
        ("3 Fixture Lane", "semi_detached"),
        ("9 Sandbox Street", "exception or holding"),
    ],
)
def test_out_of_scope_parcels_need_review(address, fragment):
    out = run(address)
    assert {r["status"] for r in out["results"]} == {"needs_review"}
    assert fragment in out["results"][0]["reasons"][0]


def test_homeowner_facts_override_parcel_record():
    # Say the homeowner reports a deeper rear yard than the record for 22 Placeholder Avenue
    res = by_type(run("22 Placeholder Avenue", rear_yard_depth_m=12.0, min_side_yard_m=1.2))
    assert res["detached"]["status"] == "pass"


def test_missing_lot_facts_need_review_not_guess():
    parcel = {"parcel_id": "X", "zone": "R1", "parent_bylaw": "05-200", "exceptions": [],
              "holdings": [], "dwelling_type": "single_detached", "existing_units": 1}
    res = by_type(hr.assess_parcel(parcel))
    assert res["internal"]["status"] == "pass"
    assert res["detached"]["status"] == "needs_review"
    assert "lot_area_m2" in res["detached"]["reasons"][0]


@pytest.mark.parametrize("raw", ["05-200", "By-law 05-200", " BY-LAW NO. 05-200 "])
def test_normalize_bylaw(raw):
    assert hr.normalize_bylaw(raw) == "05-200"


def test_every_rule_row_cites_clause_and_source():
    for row in hr._read_csv("hamilton", "adu_rules.csv"):
        assert row["clause"].startswith("4.33"), row
        assert row["source_url"].startswith("https://www.hamilton.ca/"), row
        assert row["verified"] in {"true", "false"}


def test_every_cited_url_is_a_recorded_source():
    sources = {r["url"] for r in hr._read_csv("hamilton", "sources.csv")}
    cited = {r["source_url"] for r in hr._read_csv("hamilton", "adu_rules.csv")}
    cited |= {r["source_url"] for r in hr._read_csv("hamilton", "zones.csv")}
    assert cited <= sources


def test_unverified_rules_are_flagged():
    out = run("101 Example Crescent")
    assert "not yet checked by a person" in out["caveat"]
    assert not any(r["rule_verified"] for r in out["results"])
    assert out["not_checked"]


def test_rules_come_from_data_not_code(tmp_path, monkeypatch):
    shutil.copytree(PACKAGE_DIR / "data", tmp_path, dirs_exist_ok=True)
    rules = tmp_path / "hamilton" / "adu_rules.csv"
    rules.write_text(rules.read_text().replace("detached_max_gfa_m2,75,", "detached_max_gfa_m2,60,"))
    monkeypatch.setenv("LOTWISE_DATA_DIR", str(tmp_path))
    det = by_type(run("101 Example Crescent"))["detached"]
    assert det["envelope"]["max_gfa_m2"] == 60


def test_disclaimer_is_fixed_text():
    assert get_disclaimer() == {"disclaimer": DISCLAIMER}
    assert "professional" in DISCLAIMER and "City of Hamilton" in DISCLAIMER
