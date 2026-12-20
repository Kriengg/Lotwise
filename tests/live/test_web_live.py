"""Opt-in: the web report against live City of Hamilton data, and the permit checklist links.
Run with LOTWISE_LIVE_TESTS=1."""

import csv
import os
import urllib.request

import pytest

from lotwise.config import PACKAGE_DIR
from lotwise.web.report import ReportRequest, build_report

pytestmark = pytest.mark.skipif(os.getenv("LOTWISE_LIVE_TESTS") != "1", reason="live network test")

with (PACKAGE_DIR / "data" / "hamilton" / "permit_checklist.csv").open(newline="", encoding="utf-8") as f:
    URLS = sorted({r["source_url"] for r in csv.DictReader(f)})


def test_live_report_has_attribution_and_asks_for_lot_facts(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "hamilton_open_data")
    r = build_report(ReportRequest(address="9 East 31st Street", dwelling_type="single_detached",
                                   existing_units=1))
    assert r["status"] == "ok"
    assert "Open Data Licence" in r["parcel"]["attribution"]
    detached = next(s for s in r["suites"] if s["suite_type"] == "detached")
    assert detached["headline"]["tone"] == "input"
    assert "Lot area (m2)" in detached["missing_facts"]


@pytest.mark.parametrize("url", URLS)
def test_permit_checklist_link_is_live(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (lotwise link check)"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        assert resp.status == 200
        assert "search" not in resp.geturl(), f"{url} redirected to {resp.geturl()}"
