"""Opt-in: every by-law link we cite still serves a PDF (the City renames files on each
amendment, and dead links redirect to a search page). Run with LOTWISE_LIVE_TESTS=1."""

import csv
import os
import urllib.request

import pytest

from lotwise.config import PACKAGE_DIR

pytestmark = pytest.mark.skipif(os.getenv("LOTWISE_LIVE_TESTS") != "1", reason="live network test")

with (PACKAGE_DIR / "data" / "hamilton" / "sources.csv").open(newline="", encoding="utf-8") as f:
    SOURCES = list(csv.DictReader(f))


@pytest.mark.parametrize("src", SOURCES, ids=[s["document"] for s in SOURCES])
def test_source_link_serves_pdf(src):
    req = urllib.request.Request(src["url"], method="HEAD", headers={"User-Agent": "lotwise/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            ctype = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as err:
        pytest.fail(f"{src['url']} returned HTTP {err.code}; find the current file on the City's 05-200 page")
    assert ctype.startswith("application/pdf"), f"{src['url']} served {ctype}"
