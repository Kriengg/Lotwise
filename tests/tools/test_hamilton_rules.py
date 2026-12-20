"""Deterministic tests: no LLM, no API key, synthetic data only."""

import shutil

import pytest

from lotwise.config import PACKAGE_DIR
from lotwise.tools import hamilton_rules as hr
from lotwise.tools.report import DISCLAIMER, get_disclaimer


def by_type(result: dict) -> dict:
    return {r["suite_type"]: r for r in result["results"]}


@pytest.mark.parametrize(
    "typed",
    ["101 Example Crescent, Hamilton", "101 example crescent", "  101 Example Crescent Hamilton ON "],
)
def test_lookup_parcel_normalizes_address(typed):
    out = hr.lookup_parcel(typed)
    assert out["status"] == "found"
    assert out["parcel"]["parcel_id"] == "SYN-0001"
    assert out["data_source"] == "synthetic"


def test_lookup_parcel_not_found():
    assert hr.lookup_parcel("1 Nowhere Lane")["status"] == "not_found"


def test_unknown_parcel_id():
    assert hr.assess_hamilton_suites("NOPE")["status"] == "not_found"


def test_roomy_r1_lot_passes_both_and_is_capped_by_small_house_rule():
    out = hr.assess_hamilton_suites("SYN-0001")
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
    assert det["clause"] == "4.33.2"
    assert "05-200" in out["bylaw"]


def test_shallow_narrow_lot_fails_detached_but_allows_internal():
    res = by_type(hr.assess_hamilton_suites("SYN-0002"))
    assert res["internal"]["status"] == "pass"
    reasons = " ".join(res["detached"]["reasons"])
    assert res["detached"]["status"] == "fail"
    assert "Rear yard is 5 m deep" in reasons
    assert "walkway" in reasons


def test_small_coverage_headroom_still_passes_with_by_law_envelope():
    det = by_type(hr.assess_hamilton_suites("SYN-0003"))["detached"]
    # 45% of 700 = 315 m2 cap, 300 m2 already built -> 15 m2 left; no non-by-law minimum applies
    assert det["status"] == "pass"
    assert det["envelope"]["limited_by"] == "lot coverage"
    assert det["envelope"]["max_footprint_m2"] == 15.0


def test_no_coverage_left_fails(tmp_path, monkeypatch):
    shutil.copytree(PACKAGE_DIR / "data", tmp_path, dirs_exist_ok=True)
    parcels = tmp_path / "synthetic" / "parcels.csv"
    parcels.write_text(parcels.read_text().replace("700,18.0,220,140,300,", "700,18.0,220,140,320,"))
    monkeypatch.setenv("LOTWISE_DATA_DIR", str(tmp_path))
    det = by_type(hr.assess_hamilton_suites("SYN-0003"))["detached"]
    assert det["status"] == "fail"
    assert "no room" in det["reasons"][0]


def test_lot_at_unit_cap_fails_both():
    res = by_type(hr.assess_hamilton_suites("SYN-0007"))
    assert res["internal"]["status"] == "fail"
    assert res["detached"]["status"] == "fail"


@pytest.mark.parametrize(
    "parcel_id, fragment",
    [
        ("SYN-0004", "Lotwise covers By-law 05-200 only"),
        ("SYN-0005", "not in the Hamilton zone table"),
        ("SYN-0006", "semi_detached"),
    ],
)
def test_out_of_scope_parcels_need_review(parcel_id, fragment):
    out = hr.assess_hamilton_suites(parcel_id)
    assert {r["status"] for r in out["results"]} == {"needs_review"}
    assert fragment in out["results"][0]["reasons"][0]


def test_every_rule_row_cites_clause_and_source():
    for row in hr._read_csv("hamilton", "adu_rules.csv"):
        assert row["clause"].startswith("4.33"), row
        assert row["source_url"].startswith("https://www.hamilton.ca/"), row
        assert row["verified"] in {"true", "false"}


def test_unverified_rules_are_flagged():
    out = hr.assess_hamilton_suites("SYN-0001")
    assert "not yet checked by a person" in out["caveat"]
    assert not any(r["rule_verified"] for r in out["results"])
    assert out["not_checked"]


def test_rules_come_from_data_not_code(tmp_path, monkeypatch):
    shutil.copytree(PACKAGE_DIR / "data", tmp_path, dirs_exist_ok=True)
    rules = tmp_path / "hamilton" / "adu_rules.csv"
    rules.write_text(rules.read_text().replace("detached_max_gfa_m2,75,", "detached_max_gfa_m2,60,"))
    monkeypatch.setenv("LOTWISE_DATA_DIR", str(tmp_path))
    det = by_type(hr.assess_hamilton_suites("SYN-0001"))["detached"]
    assert det["envelope"]["max_gfa_m2"] == 60


def test_disclaimer_is_fixed_text():
    assert get_disclaimer() == {"disclaimer": DISCLAIMER}
    assert "professional" in DISCLAIMER and "City of Hamilton" in DISCLAIMER
