"""Opt-in: the cost and rent source files we cite still download and are unchanged.
A changed hash means CMHC or the City replaced the file: re-run the build script and
re-check the tables. Run with LOTWISE_LIVE_TESTS=1."""

import csv
import hashlib
import os
import urllib.request

import pytest

from lotwise.config import PACKAGE_DIR

pytestmark = pytest.mark.skipif(os.getenv("LOTWISE_LIVE_TESTS") != "1", reason="live network test")

with (PACKAGE_DIR / "data" / "hamilton" / "money_sources.csv").open(newline="", encoding="utf-8") as f:
    SOURCES = list(csv.DictReader(f))


@pytest.mark.parametrize("src", SOURCES, ids=[s["document"] for s in SOURCES])
def test_money_source_unchanged(src):
    req = urllib.request.Request(src["url"], headers={"User-Agent": "lotwise/0.1"})
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
        body = resp.read()
    assert hashlib.sha256(body).hexdigest() == src["sha256"], f"{src['url']} changed since {src['downloaded']}"
