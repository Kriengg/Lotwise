"""Branded PDF report: renders offline from synthetic parcels and carries the required parts."""

import io
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from lotwise.web import app as webapp
from lotwise.web.pdf import _clean, render_pdf, report_id
from lotwise.web.report import ReportRequest, build_report

TODAY = date(2026, 12, 20)


@pytest.fixture(autouse=True)
def synthetic(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "synthetic")
    monkeypatch.delenv("LOTWISE_ENV", raising=False)


def _report(address="101 Example Crescent", **kw):
    return build_report(ReportRequest(address=address, bedrooms="2", **kw), today=TODAY)


def _pages(pdf: bytes) -> list[str]:
    return [re.sub(r"\s+", " ", p.extract_text()) for p in PdfReader(io.BytesIO(pdf)).pages]


def test_cover_has_brand_address_date_and_report_id():
    r = _report()
    pages = _pages(render_pdf(r))
    cover = pages[0]
    rid = report_id(r)
    assert "Lotwise" in cover and "Secondary suite feasibility report" in cover
    assert "101 Example Crescent, Hamilton" in cover
    assert "2026-12-20" in cover and rid in cover
    assert "Information only." in cover


def test_every_page_has_numbering_report_id_and_disclaimer_footer():
    r = _report()
    pages = _pages(render_pdf(r))
    assert len(pages) >= 4
    for n, text in enumerate(pages, 1):
        assert f"Page {n} of {len(pages)}" in text
        assert report_id(r) in text
        assert "Professional review required" in text


def test_body_has_checklist_sources_and_final_disclaimer():
    text = " ".join(_pages(render_pdf(_report())))
    assert "Permit checklist" in text and "Water pipe sizing form" in text
    assert "Sources" in text and "hamilton.ca" in text
    assert "not legal, planning, engineering or financial advice" in text
    assert "A professional review is required" in text


def test_failed_suite_quotes_bylaw_in_pdf():
    text = " ".join(_pages(render_pdf(_report("22 Placeholder Avenue"))))
    assert "What the by-law says" in text
    assert "4.33.2 d)" in text


def test_test_mode_stamp_only_outside_prod():
    r = _report()
    assert "TEST MODE" in _pages(render_pdf(r, test_mode=True))[1]
    assert "TEST MODE" not in " ".join(_pages(render_pdf(r, test_mode=False)))


def test_report_id_is_stable_and_changes_with_answers():
    a, b = _report(), _report()
    assert report_id(a) == report_id(b)
    assert re.fullmatch(r"LW-20261220-[0-9A-F]{8}", report_id(a))
    assert report_id(_report(municipal_water_sewer=True)) != report_id(a)


def test_needs_review_parcel_renders():
    assert render_pdf(_report("88 Sample Street")).startswith(b"%PDF")


def test_render_refuses_failed_lookup():
    with pytest.raises(ValueError):
        render_pdf(build_report(ReportRequest(address="1 Nowhere Road")))


def test_clean_escapes_markup_and_unsupported_characters():
    assert _clean("<b>&") == "&lt;b&gt;&amp;"
    assert _clean("\u2264 5 m") == "&lt;= 5 m"
    assert _clean("\u4e2d") == "?"


def test_pdf_endpoint_returns_attachment():
    client = TestClient(webapp.create_app())
    resp = client.post("/report.pdf", data={"address": "101 Example Crescent", "bedrooms": "1"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert re.search(r'attachment; filename="lotwise-report-LW-\d{8}-[0-9A-F]{8}\.pdf"',
                     resp.headers["content-disposition"])
    assert resp.headers["cache-control"] == "no-store"
    assert resp.content.startswith(b"%PDF")


def test_pdf_endpoint_bad_input_returns_form():
    client = TestClient(webapp.create_app())
    resp = client.post("/report.pdf", data={"address": "1 Nowhere Road"})
    assert resp.status_code == 422
    assert "text/html" in resp.headers["content-type"]
