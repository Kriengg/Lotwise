"""lookup_parcel: synthetic source, and the live Hamilton source against canned ArcGIS
responses (fictional values shaped like the real layers; no network)."""

import pytest

from lotwise.gis import hamilton_open_data as hod
from lotwise.tools import parcels


class Ctx:
    def __init__(self):
        self.state = {}


@pytest.mark.parametrize(
    "typed",
    ["101 Example Crescent, Hamilton", "101 example crescent", "  101 Example Crescent Hamilton ON "],
)
def test_synthetic_lookup_normalizes_address(typed):
    ctx = Ctx()
    out = parcels.lookup_parcel(typed, ctx)
    assert out["status"] == "found"
    assert out["parcel"]["parcel_id"] == "SYN-0001"
    assert ctx.state["parcel"]["zone"] == "R1"


def test_synthetic_not_found_leaves_state_empty():
    ctx = Ctx()
    assert parcels.lookup_parcel("1 Nowhere Lane", ctx)["status"] == "not_found"
    assert "parcel" not in ctx.state


def test_unknown_source(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "bogus")
    assert parcels.lookup_parcel("101 Example Crescent")["status"] == "error"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("101 Main Street East, Hamilton", ("101", "MAIN", "Street", "East", "Hamilton")),
        ("12 King St W", ("12", "KING", "Street", "West", None)),
        ("7 Oak Avenue, Dundas ON", ("7", "OAK", "Avenue", None, "Dundas")),
        ("5 East 31st Street", ("5", "EAST 31ST", "Street", None, None)),
        ("5 St. Clair Blvd, Stoney Creek", ("5", "ST CLAIR", "Boulevard", None, "Stoney Creek")),
        ("1 O'Neil Crescent", ("1", "O''NEIL", "Crescent", None, None)),  # quote escaped for SQL
    ],
)
def test_parse_address(text, expected):
    p = hod.parse_address(text)
    assert (p["number"], p["street"], p["suffix"], p["direction"], p["community"]) == expected


def test_parse_address_rejects_no_number():
    assert hod.parse_address("Main Street") is None


class FakeArcGIS:
    """Routes queries by URL and records them. `addresses` may be a list of lists to answer
    successive address queries differently."""

    def __init__(self, addresses, zones, buildings):
        self.addresses = addresses if addresses and isinstance(addresses[0], list) else [addresses]
        self.responses = {hod.ZONING: zones, hod.BUILDINGS: buildings}
        self.calls = []

    def __call__(self, url, params):
        self.calls.append((url, params))
        if url == hod.ADDRESSES:
            n = sum(1 for u, _ in self.calls if u == hod.ADDRESSES) - 1
            return {"features": self.addresses[min(n, len(self.addresses) - 1)]}
        return {"features": self.responses[url]}


def bldg(area, cx, cy, half=5.0):
    ring = [[cx - half, cy - half], [cx + half, cy - half], [cx + half, cy + half], [cx - half, cy + half]]
    return {"attributes": {"Shape__Area": area}, "geometry": {"rings": [ring]}}


def addr(number="101", street="Example Crescent", community="Hamilton"):
    return {
        "attributes": {"NUMBER_COMPLETE": number, "FULL_STREET_NAME": street, "COMMUNITY": community,
                       "UNIT_NUMBER_COMPLETE": None, "POSTAL_CODE": None},
        "geometry": {"x": 592000.0, "y": 4789000.0},
    }


def zone(code="R1", parent="05-200", **extra):
    return {"attributes": {"ZONING_CODE": code, "ZONING_DESC": "Low Density Residential",
                           "PARENT_BY_LAW_NUMBER": parent, "URBAN_RURAL_SETTLE": "Urban", **extra}}


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "hamilton_open_data")

    def install(fake):
        monkeypatch.setattr(hod, "http_get_json", fake)
        return fake

    return install


def test_live_lookup_builds_parcel_and_asks_for_lot_facts(live):
    fake = live(FakeArcGIS([addr()], [zone()], [
        bldg(300.0, 592030.0, 4789000.0),  # bigger neighbour, 30 m away
        bldg(96.44, 592000.0, 4789002.0),  # contains the address point
    ]))
    ctx = Ctx()
    out = parcels.lookup_parcel("101 Example Crescent", ctx)
    assert out["status"] == "found"
    p = ctx.state["parcel"]
    assert (p["zone"], p["parent_bylaw"], p["source"]) == ("R1", "05-200", "hamilton_open_data")
    assert p["building_footprint_estimate_m2"] == 96.4  # building containing the point
    assert p["lot_area_m2"] is None and p["principal_ground_floor_m2"] is None  # never guessed
    assert "Open Data Licence" in p["attribution"]
    assert any("96.4" in a for a in out["ask_homeowner"])
    where = fake.calls[0][1]["where"]
    assert "NUMBER_COMPLETE = '101'" in where and "STREET_SUFFIX_TYPE = 'Crescent'" in where
    assert fake.calls[1][1]["geometry"] == "592000.0,4789000.0"


def test_live_lookup_carries_exceptions_and_holdings(live):
    live(FakeArcGIS([addr()], [zone(EXCEPTION1="123", HOLDING1="H5")], []))
    p = parcels.lookup_parcel("101 Example Crescent", Ctx())["parcel"]
    assert p["exceptions"] == ["123"] and p["holdings"] == ["H5"]
    assert p["building_footprint_estimate_m2"] is None


def test_building_nearest_centre_when_none_contains_point(live):
    live(FakeArcGIS([addr()], [zone()], [bldg(300.0, 592018.0, 4789000.0), bldg(90.0, 592012.0, 4789000.0)]))
    p = parcels.lookup_parcel("101 Example Crescent", Ctx())["parcel"]
    assert p["building_footprint_estimate_m2"] == 90.0


def test_community_filter_falls_back_when_empty(live):
    fake = live(FakeArcGIS([[], [addr(community="Stoney Creek")]], [zone()], []))
    out = parcels.lookup_parcel("101 Example Crescent, Hamilton", Ctx())
    assert out["status"] == "found"
    address_wheres = [p["where"] for u, p in fake.calls if u == hod.ADDRESSES]
    assert "COMMUNITY = 'Hamilton'" in address_wheres[0] and "COMMUNITY" not in address_wheres[1]


def test_live_legacy_parent_bylaw_text(live):
    from lotwise.tools.hamilton_rules import assess_hamilton_suites

    live(FakeArcGIS([addr()], [zone("RM3/S-129", parent="3581-86 Dundas")], []))
    ctx = Ctx()
    parcels.lookup_parcel("101 Example Crescent", ctx)
    out = assess_hamilton_suites(ctx)
    assert {r["status"] for r in out["results"]} == {"needs_review"}


def test_live_lookup_not_found(live):
    live(FakeArcGIS([], [], []))
    assert parcels.lookup_parcel("101 Example Crescent")["status"] == "not_found"


def test_live_lookup_ambiguous_address(live):
    live(FakeArcGIS([addr(community="Hamilton"), addr(community="Stoney Creek")], [zone()], []))
    out = parcels.lookup_parcel("101 Example Crescent")
    assert out["status"] == "ambiguous" and len(out["candidates"]) == 2


def test_live_lookup_on_zone_boundary(live):
    live(FakeArcGIS([addr()], [zone("R1"), zone("C5")], []))
    assert parcels.lookup_parcel("101 Example Crescent")["status"] == "ambiguous"


def test_live_then_assess_uses_homeowner_facts(live):
    from lotwise.tools.hamilton_rules import assess_hamilton_suites

    live(FakeArcGIS([addr()], [zone()], [bldg(95.0, 592000.0, 4789000.0)]))
    ctx = Ctx()
    parcels.lookup_parcel("101 Example Crescent", ctx)
    partial = assess_hamilton_suites(ctx, dwelling_type="single_detached", existing_units=1)
    statuses = {r["suite_type"]: r["status"] for r in partial["results"]}
    assert statuses == {"internal": "pass", "detached": "needs_review"}

    full = assess_hamilton_suites(
        ctx, dwelling_type="single_detached", existing_units=1, lot_area_m2=520, lot_width_m=15,
        principal_gfa_m2=160, principal_ground_floor_m2=95, existing_coverage_m2=95,
        rear_yard_depth_m=18, min_side_yard_m=1.5, has_lane=False,
    )
    assert {r["suite_type"]: r["status"] for r in full["results"]} == {"internal": "pass", "detached": "pass"}


def test_live_legacy_bylaw_needs_review(live):
    from lotwise.tools.hamilton_rules import assess_hamilton_suites

    live(FakeArcGIS([addr()], [zone("D", parent="6593")], []))
    ctx = Ctx()
    parcels.lookup_parcel("101 Example Crescent", ctx)
    out = assess_hamilton_suites(ctx)
    assert {r["status"] for r in out["results"]} == {"needs_review"}
    assert out["bylaw"] == "6593"
