"""Opt-in live checks against the City's ArcGIS layers. Run with:
    LOTWISE_LIVE_TESTS=1 pytest tests/live -q
Uses public civic addresses only."""

import os

import pytest

from lotwise.tools import parcels

pytestmark = pytest.mark.skipif(os.getenv("LOTWISE_LIVE_TESTS") != "1", reason="live network test")


@pytest.fixture(autouse=True)
def live_source(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "hamilton_open_data")


@pytest.mark.parametrize("typed", ["71 Main Street West, Hamilton", "71 Main St W"])
def test_city_hall_resolves_under_05_200(typed):
    out = parcels.lookup_parcel(typed)
    assert out["status"] == "found"
    assert out["parcel"]["address"] == "71 Main Street West, Hamilton"
    assert out["parcel"]["parent_bylaw"] == "05-200"


def test_same_number_and_street_in_several_communities_is_ambiguous():
    assert parcels.lookup_parcel("71 Main Street")["status"] == "ambiguous"


def test_dundas_address_is_under_a_legacy_bylaw():
    out = parcels.lookup_parcel("71 Main Street, Dundas")
    assert out["status"] == "found"
    assert out["parcel"]["parent_bylaw"] != "05-200"
