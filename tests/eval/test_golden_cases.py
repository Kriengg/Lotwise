"""Runs the 20 eval cases through the deterministic tools (no LLM). Live cases need
LOTWISE_LIVE_TESTS=1 and network access to services.arcgis.com."""

import json
import os
from pathlib import Path

import pytest

from lotwise.tools.hamilton_rules import assess_hamilton_suites
from lotwise.tools.parcels import lookup_parcel

CASES = json.loads((Path(__file__).parent / "cases.json").read_text())["cases"]


class Ctx:
    def __init__(self):
        self.state = {}


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case(case, monkeypatch):
    if case["source"] != "synthetic" and os.getenv("LOTWISE_LIVE_TESTS") != "1":
        pytest.skip("live network case")
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", case["source"])
    exp = case["expect"]
    ctx = Ctx()
    found = lookup_parcel(case["address"], ctx)
    assert found["status"] == exp["lookup"]
    if exp["lookup"] != "found":
        return
    for key in ("zone", "parent_bylaw"):
        if key in exp:
            assert found["parcel"][key] == exp[key]
    out = assess_hamilton_suites(ctx, **case["facts"])
    res = {r["suite_type"]: r for r in out["results"]}
    assert res["internal"]["status"] == exp["internal"]
    assert res["detached"]["status"] == exp["detached"]
    det = res["detached"]
    if "detached_label" in exp:
        assert det["label"] == exp["detached_label"]
    for key in ("max_footprint_m2", "limited_by", "max_gfa_m2"):
        if key in exp:
            assert det["envelope"][key] == exp[key], key


def test_twenty_cases_with_unique_ids():
    assert len(CASES) == 20
    assert len({c["id"] for c in CASES}) == 20
