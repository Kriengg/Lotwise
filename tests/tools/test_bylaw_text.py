"""By-law text grounding: clause lookup, agreement with the rule table, and freshness of the
stored extract against the stored PDF."""

import csv
import importlib.util
import shutil
from pathlib import Path

import pytest

from lotwise.config import PACKAGE_DIR
from lotwise.tools.bylaw_text import quote_bylaw

ROOT = Path(__file__).resolve().parents[2]
HAM = PACKAGE_DIR / "data" / "hamilton"


def test_quote_exact_clause():
    out = quote_bylaw("4.33.2 d)")
    assert out["status"] == "found"
    assert "minimum 1.2 metre setback" in out["text"]
    assert out["source_url"].endswith("dec16-2026.pdf")
    assert "25-033" in out["amended_by"]


def test_sub_item_returns_whole_lettered_clause():
    out = quote_bylaw("4.33.2 g) i)")
    assert out["clause"] == "4.33.2 g)"
    assert "4.0 metres" in out["text"] and "5.0 metres from the front façade" in out["text"]


def test_roman_i_under_h_is_not_mistaken_for_letter_i():
    h = quote_bylaw("4.33.2 h)")["text"]
    i = quote_bylaw("4.33.2 i)")["text"]
    assert "balconies" in h and "gross floor area" not in h
    assert i.startswith("i) The maximum gross floor area") and "45%" in i


def test_unknown_clause():
    assert quote_bylaw("4.99 a)")["status"] == "not_found"
    out = quote_bylaw("4.33.2 z)")
    assert out["status"] == "not_found" and "4.33.2 d)" in out["available"]


WORDS = {"1": "one", "2": "two", "4": "four"}


def rule_rows():
    with (HAM / "adu_rules.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("row", rule_rows(), ids=lambda r: r["key"])
def test_every_rule_value_appears_in_its_clause_text(row):
    text = quote_bylaw(row["clause"])["text"]
    v = row["value"]
    candidates = {f"{v} metre", f"{v} square metres", f"{v}%"}
    if v in WORDS:
        candidates.add(f"{WORDS[v]} ")
        candidates.add(f"up to {WORDS[v]}")
    assert any(c in text for c in candidates), f"{row['key']}={v} not found in {row['clause']}"


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="needs poppler pdftotext")
def test_stored_extract_matches_stored_pdf(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("bylaw_sync", ROOT / "scripts" / "bylaw_sync.py")
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    pdfs = sorted((HAM / "bylaw").glob("*section4-generalprovisions*.pdf"))
    assert len(pdfs) == 1, "keep exactly one Section 4 PDF in data/hamilton/bylaw"
    assert sync.clean_433(sync.pdf_to_text(pdfs[0])) == (HAM / "bylaw" / "section-4.33.txt").read_text(encoding="utf-8")


def test_stored_pdf_matches_recorded_fingerprint():
    import hashlib

    with (HAM / "sources.csv").open(newline="", encoding="utf-8") as f:
        row = next(r for r in csv.DictReader(f) if r["document"] == "05-200 Section 4 General Provisions")
    pdf = HAM / "bylaw" / row["url"].rsplit("/", 1)[1]
    assert pdf.exists(), f"stored PDF {pdf.name} missing; it must match the cited URL"
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == row["sha256"]
