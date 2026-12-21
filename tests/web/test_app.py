"""HTTP-level checks of the web front end. Offline: synthetic parcels, no Gemini."""

import pytest
from fastapi.testclient import TestClient

from lotwise.web import app as webapp


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "synthetic")
    monkeypatch.delenv("LOTWISE_WEB_NARRATIVE", raising=False)
    monkeypatch.delenv("LOTWISE_ENV", raising=False)
    return TestClient(webapp.create_app())


def test_form_shows_test_mode_and_no_personal_fields(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Test mode." in r.text
    assert 'list="synthetic-addresses"' in r.text
    import re
    names = set(re.findall(r'<(?:input|select)[^>]* name="([a-z_0-9]+)"', r.text))
    assert names == set(webapp.ReportRequest.field_names())
    assert 'type="email"' not in r.text and 'type="tel"' not in r.text


def test_prod_env_hides_test_banner(client, monkeypatch):
    monkeypatch.setenv("LOTWISE_ENV", "prod")
    assert "Test mode." not in client.get("/").text


def test_report_renders_verdicts_checklist_citations_and_disclaimer(client):
    r = client.post("/report", data={"address": "101 Example Crescent", "bedrooms": "2"})
    assert r.status_code == 200
    t = r.text
    assert "101 Example Crescent, Hamilton" in t
    assert "Permit checklist" in t and "Water pipe sizing form" in t
    assert 'id="src-1"' in t and 'href="#src-1"' in t
    assert "not legal, planning, engineering" in t
    assert "professional review is required" in t
    assert "Download PDF report" in t and "Print this page" in t
    assert r.headers["Cache-Control"] == "no-store"
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]


def test_failed_suite_shows_bylaw_quote(client):
    t = client.post("/report", data={"address": "22 Placeholder Avenue"}).text
    assert "What the by-law says" in t
    assert "s. 4.33.2 d)" in t


def test_unknown_address_returns_form_with_message(client):
    r = client.post("/report", data={"address": "1 Nowhere Road"})
    assert r.status_code == 422
    assert "We couldn't use that address" in r.text
    assert 'value="1 Nowhere Road"' in r.text


def test_bad_number_is_reported_and_input_kept(client):
    r = client.post("/report", data={"address": "101 Example Crescent", "lot_area_m2": "big"})
    assert r.status_code == 422
    assert "Enter a number" in r.text
    assert 'value="big"' in r.text


def test_missing_address_is_reported(client):
    r = client.post("/report", data={})
    assert r.status_code == 422
    assert "Enter a street address" in r.text


def test_user_text_is_escaped(client):
    r = client.post("/report", data={"address": "<script>alert(1)</script>"})
    assert "<script>alert(1)</script>" not in r.text
    assert "&lt;script&gt;" in r.text


def test_change_answers_prefills_form(client):
    r = client.post("/edit", data={"address": "7 Testing Road", "bedrooms": "3", "has_lane": "no"})
    assert 'value="7 Testing Road"' in r.text
    assert '<option value="3" selected>' in r.text


def test_ai_summary_ignored_unless_enabled(client):
    r = client.post("/report", data={"address": "101 Example Crescent", "ai_summary": "yes"})
    assert r.status_code == 200
    assert "Plain-language summary" not in r.text


def test_healthz(client):
    assert client.get("/health").text == "ok"
    assert client.get("/healthz").text == "ok"  # local alias; Cloud Run reserves /healthz


@pytest.mark.parametrize("raw,expected", [
    ({"address": "x", "existing_units": "2"}, {"existing_units": 2}),
    ({"address": "x", "has_lane": "yes"}, {"has_lane": True}),
    ({"address": "x", "owner_occupied": "no"}, {"owner_occupied": False}),
    ({"address": "x", "lot_area_m2": "450.5"}, {"lot_area_m2": 450.5}),
    ({"address": "x", "lot_area_m2": ""}, {}),
])
def test_parse_form_types(raw, expected):
    req, errors = webapp.parse_form(raw)
    assert not errors
    stated = req.stated()
    stated.pop("address")
    assert stated == expected


@pytest.mark.parametrize("field,value", [
    ("existing_units", "0"), ("lot_area_m2", "-3"), ("has_lane", "maybe"),
    ("bedrooms", "5"), ("dwelling_type", "castle"), ("address", "x" * 200),
])
def test_parse_form_rejects(field, value):
    _, errors = webapp.parse_form({"address": "1 Main", field: value})
    assert field in errors
