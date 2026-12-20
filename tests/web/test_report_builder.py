"""The web report is built from the deterministic tools only (synthetic parcels, offline)."""

from datetime import date

import pytest

from lotwise.web.report import ReportRequest, Sources, build_report

TODAY = date(2026, 12, 20)


@pytest.fixture(autouse=True)
def synthetic(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "synthetic")


def _suite(r, t):
    return next(s for s in r["suites"] if s["suite_type"] == t)


def test_blank_address_is_an_error():
    assert build_report(ReportRequest(address="  "))["status"] == "error"


def test_unknown_address_is_not_found():
    r = build_report(ReportRequest(address="1 Nowhere Road"))
    assert r["status"] == "not_found"


def test_both_suites_pass_and_are_costed():
    r = build_report(ReportRequest(address="101 Example Crescent", bedrooms="2"), today=TODAY)
    assert r["status"] == "ok"
    internal, detached = _suite(r, "internal"), _suite(r, "detached")
    assert internal["zoning"]["status"] == detached["zoning"]["status"] == "pass"
    assert internal["economics"]["status"] == detached["economics"]["status"] == "estimated"
    assert detached["name"] == "Laneway suite"
    assert detached["zoning"]["envelope"]["max_footprint_m2"] == 66.5
    assert internal["permits"] and detached["permits"]
    # site questions left blank -> needs_input, not a guess
    assert internal["headline"]["tone"] == "input"


def test_failed_suite_quotes_bylaw_and_skips_money_and_permits():
    r = build_report(ReportRequest(address="22 Placeholder Avenue", bedrooms="1"), today=TODAY)
    d = _suite(r, "detached")
    assert d["zoning"]["status"] == "fail"
    assert d["headline"]["tone"] == "fail"
    assert d["economics"]["status"] == "skipped"
    assert d["permits"] is None
    clauses = {q["clause"] for q in d["quotes"]}
    assert "4.33.2 d)" in clauses and "4.33.2 f)" in clauses
    assert all(q["text"] for q in d["quotes"])


def test_homeowner_fact_overrides_test_record_and_is_labelled():
    r = build_report(ReportRequest(address="22 Placeholder Avenue", rear_yard_depth_m=12.0,
                                   min_side_yard_m=1.2), today=TODAY)
    facts = {f["label"]: f for f in r["parcel"]["facts"]}
    assert facts["Rear yard depth (m)"]["value"] == 12.0
    assert facts["Rear yard depth (m)"]["from"] == "you"
    assert facts["Lot area (m2)"]["from"] == "test record"
    assert _suite(r, "detached")["zoning"]["status"] == "pass"


def test_legacy_bylaw_needs_review():
    r = build_report(ReportRequest(address="88 Sample Street"), today=TODAY)
    assert {s["headline"]["tone"] for s in r["suites"]} == {"review"}


def test_no_bedrooms_means_money_needs_input():
    r = build_report(ReportRequest(address="101 Example Crescent"), today=TODAY)
    assert _suite(r, "internal")["economics"]["status"] == "needs_input"


def test_site_facts_flow_through_to_checks():
    r = build_report(ReportRequest(address="101 Example Crescent", municipal_water_sewer=True,
                                   basement_ceiling_height_m=1.8), today=TODAY)
    checks = {c["check"]: c["status"] for c in _suite(r, "internal")["site"]["checks"]}
    assert checks["municipal servicing"] == "pass"
    assert checks["basement ceiling height"] == "fail"
    assert _suite(r, "internal")["headline"]["tone"] == "fail"


def test_report_carries_disclaimer_sources_and_numbered_citations():
    r = build_report(ReportRequest(address="101 Example Crescent", bedrooms="1"), today=TODAY)
    assert "not legal, planning, engineering" in r["disclaimer"]
    urls = [s["url"] for s in r["sources"]]
    assert len(urls) == len(set(urls)), "each source listed once"
    assert all(u.startswith("https://") for u in urls)
    assert [s["n"] for s in r["sources"]] == list(range(1, len(urls) + 1))
    assert _suite(r, "internal")["zoning"]["cite"] == [1]
    assert r["bylaw_consolidation"].startswith("Dec 16 2026")


def test_sources_split_multiple_urls_and_skip_non_https():
    s = Sources()
    assert s.cite("https://a.example/x; https://b.example/y", "two") == [1, 2]
    assert s.cite("https://a.example/x", "again") == [1]
    assert s.cite("javascript:alert(1)", "bad") == []
    assert s.cite(None, "none") == []


def test_missing_lot_facts_ask_the_homeowner_not_a_planner():
    from lotwise.web.report import _headline
    z = {"status": "needs_review", "reasons": ["Need these lot facts from the homeowner: lot_area_m2, has_lane."]}
    assert _headline(z, None)["tone"] == "input"
    z = {"status": "needs_review", "reasons": ["Zone 'ZZ9' is not handled by Lotwise yet."]}
    assert _headline(z, None)["tone"] == "review"
