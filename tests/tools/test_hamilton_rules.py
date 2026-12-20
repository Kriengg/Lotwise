"""Deterministic tests: no LLM, no API key, synthetic data only."""

import pytest

from lotwise.tools import hamilton_rules as hr
from lotwise.tools.report import DISCLAIMER, get_disclaimer


def by_type(result: dict) -> dict:
    return {r["suite_type"]: r for r in result["results"]}


def assess(parcel: dict) -> dict:
    return hr.assess_hamilton_suites(
        zone=parcel["zone"],
        lot_area_m2=parcel["lot_area_m2"],
        rear_yard_m=parcel["rear_yard_m"],
        side_yard_m=parcel["side_yard_m"],
        has_lane=parcel["has_lane"],
    )


@pytest.mark.parametrize(
    "typed",
    ["101 Example Crescent, Hamilton", "101 example crescent", "  101 Example Crescent Hamilton "],
)
def test_lookup_parcel_normalizes_address(typed):
    out = hr.lookup_parcel(typed)
    assert out["status"] == "found"
    assert out["parcel"]["parcel_id"] == "SYN-0001"
    assert out["data_source"] == "synthetic"


def test_lookup_parcel_not_found():
    assert hr.lookup_parcel("1 Nowhere Lane")["status"] == "not_found"


def test_large_r1_lot_with_lane_passes_all_types():
    res = by_type(assess(hr.lookup_parcel("101 Example Crescent")["parcel"]))
    assert {t: r["status"] for t, r in res.items()} == {
        "basement": "pass",
        "garden": "pass",
        "laneway": "pass",
    }
    assert all(r["bylaw"] == "05-200" for r in res.values())


def test_small_r1a_lot_fails_detached_suites_but_allows_basement():
    res = by_type(assess(hr.lookup_parcel("22 Placeholder Avenue")["parcel"]))
    assert res["basement"]["status"] == "pass"
    assert res["garden"]["status"] == "fail"
    assert any("Lot area" in r for r in res["garden"]["reasons"])
    assert res["laneway"]["status"] == "fail"
    assert any("lane" in r for r in res["laneway"]["reasons"])


def test_r2_laneway_not_permitted():
    res = by_type(assess(hr.lookup_parcel("7 Testing Road")["parcel"]))
    assert res["laneway"]["status"] == "fail"
    assert "not permitted" in res["laneway"]["reasons"][0]
    assert res["garden"]["status"] == "pass"


def test_legacy_bylaw_parcel_needs_review():
    out = assess(hr.lookup_parcel("88 Sample Street")["parcel"])
    assert out["bylaw"] == "6593"
    assert {r["status"] for r in out["results"]} == {"needs_review"}


def test_unknown_zone_needs_review():
    out = assess(hr.lookup_parcel("15 Mockingbird Mews")["parcel"])
    assert {r["status"] for r in out["results"]} == {"needs_review"}


def test_placeholder_rules_are_flagged_unverified():
    out = assess(hr.lookup_parcel("101 Example Crescent")["parcel"])
    assert "UNVERIFIED" in out["caveat"]
    assert not any(r["rule_verified"] for r in out["results"])


def test_data_dir_override(tmp_path, monkeypatch):
    (tmp_path / "hamilton").mkdir()
    (tmp_path / "hamilton" / "bylaw_map.csv").write_text(
        "zone,bylaw,in_scope,note\nR9,05-200,true,test\n"
    )
    (tmp_path / "hamilton" / "suite_rules.csv").write_text(
        "zone,suite_type,permitted,min_lot_area_m2,min_rear_setback_m,"
        "min_side_setback_m,requires_lane,bylaw,section,verified\n"
        "R9,basement,true,0,0,0,false,05-200,4.33.1,true\n"
    )
    monkeypatch.setenv("LOTWISE_DATA_DIR", str(tmp_path))
    res = by_type(hr.assess_hamilton_suites("R9", 300, 5, 1, False))
    assert res["basement"]["status"] == "pass"
    assert res["basement"]["rule_verified"] is True
    assert res["garden"]["status"] == "needs_review"


def test_disclaimer_is_fixed_text():
    assert get_disclaimer() == {"disclaimer": DISCLAIMER}
    assert "professional" in DISCLAIMER and "City of Hamilton" in DISCLAIMER
