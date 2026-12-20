"""Keep the stored By-law 05-200 Section 4 text in step with the City's current consolidation.

    python scripts/bylaw_sync.py check            # exit 0 = current, 10 = City has a newer file
    python scripts/bylaw_sync.py extract <pdf>    # rebuild section-4.33.txt / .json from a PDF
    python scripts/bylaw_sync.py update           # check, download if newer, extract, show diff

Needs `pdftotext` (poppler-utils) for extract/update. The GitHub Action runs this weekly.
See docs/SOP-bylaw-updates.md for the human steps that follow a change.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HAM = ROOT / "lotwise" / "data" / "hamilton"
BYLAW_DIR = HAM / "bylaw"
TEXT_FILE = BYLAW_DIR / "section-4.33.txt"
JSON_FILE = BYLAW_DIR / "section-4.33.json"
SOURCES = HAM / "sources.csv"
CITY_PAGE = "https://www.hamilton.ca/build-invest-grow/planning-development/zoning/zoning-by-law-05-200"
SECTION4_LINK = re.compile(r'href="(/sites/default/files/[^"]*section4-generalprovisions[^"]*\.pdf)"')
SECTION4_DOC = "05-200 Section 4 General Provisions"

_NOISE = [
    re.compile(r"^\s*[A-Z][a-z]+ \d{4}\s+4-\d+\s*$"),  # page footer "September 2026   4-37"
    re.compile(r"^\s*THE CITY OF HAMILTON\s*$"),
    re.compile(r"^\s*SECTION 4: GENERAL PROVISIONS\s+ZONING BY-LAW\s*$"),
]


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "lotwise-bylaw-sync/0.1"})
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 (fixed City host)
        return resp.read()


def city_page() -> str:
    return _get(CITY_PAGE).decode("utf-8", "ignore")


def stale_sources(html: str) -> list[str]:
    """Documents in sources.csv whose file is no longer linked from the City page."""
    with SOURCES.open(newline="", encoding="utf-8") as f:
        return [
            f"{r['document']}: {r['url']}"
            for r in csv.DictReader(f)
            if r["url"].removeprefix("https://www.hamilton.ca") not in html
        ]


def current_city_url(html: str) -> str:
    links = sorted(set(SECTION4_LINK.findall(html)))
    if len(links) != 1:
        raise SystemExit(f"Expected one Section 4 link on the City page, found {links}")
    return "https://www.hamilton.ca" + links[0]


def stored_url() -> str:
    with SOURCES.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["document"] == SECTION4_DOC:
                return row["url"]
    raise SystemExit(f"{SECTION4_DOC} missing from {SOURCES}")


def pdf_to_text(pdf: Path) -> str:
    out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True)
    return out.stdout.decode("utf-8")


def clean_433(full_text: str) -> str:
    """Cut s. 4.33 (up to 4.34), drop page headers/footers, normalise spacing."""
    start = re.search(r"^\s*4\.33\s+ADDITIONAL", full_text, re.M)
    end = re.search(r"^\s*4\.34\b", full_text, re.M)
    if not start or not end:
        raise SystemExit("Could not find s. 4.33 to 4.34 in the PDF text; check the layout by hand.")
    lines = []
    for line in full_text[start.start():end.start()].splitlines():
        if any(p.match(line) for p in _NOISE):
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append(" " * indent + re.sub(r"[ \t]+", " ", line.strip()) if line.strip() else "")
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    return text + "\n"


_SUBSECTION = re.compile(r"^(4\.33(?:\.\d)?)\s+([A-Z].*)$")
_ITEM = re.compile(r"^([a-z])\)\s+(.*)$")
_AMEND = re.compile(r"^\(By-law No\. ?([\w-]+),")


def parse_clauses(text: str) -> dict:
    """{"4.33.2": {"title": ..., "amended_by": [...], "items": {"d)": "..."}}}.

    Items are the top-level lettered clauses, each with its sub-items included verbatim.
    A line like "i)" is a new top-level item only if it is the next letter in sequence and
    is indented no deeper than the current top-level item; otherwise it is a sub-item
    (roman numeral), e.g. 4.33.2 h) i) versus 4.33.2 i).
    """
    out: dict = {}
    sub = item = None
    top_indent = None
    for raw in text.splitlines():
        line = raw.strip()
        indent = len(raw) - len(raw.lstrip(" "))
        if m := _SUBSECTION.match(line):
            sub, item, top_indent = m.group(1), None, None
            out[sub] = {"title": m.group(2), "amended_by": [], "items": {}}
            continue
        if sub is None or not line:
            continue
        if m := _AMEND.match(line):
            out[sub]["amended_by"].append(m.group(1))
            continue
        m = _ITEM.match(line)
        expected = "a" if item is None else chr(ord(item[0]) + 1)
        if m and m.group(1) == expected and (top_indent is None or indent <= top_indent + 2):
            item, top_indent = f"{m.group(1)})", indent
            out[sub]["items"][item] = line
        elif item:
            out[sub]["items"][item] += " " + line
        elif not out[sub]["items"]:
            out[sub]["title"] += " " + line  # wrapped heading
    for s in out.values():
        s["title"] = re.sub(r"\s+", " ", s["title"]).strip()
        s["items"] = {k: re.sub(r"\s+", " ", v).strip() for k, v in s["items"].items()}
    return out


def extract(pdf: Path) -> tuple[str, str]:
    old = TEXT_FILE.read_text(encoding="utf-8") if TEXT_FILE.exists() else ""
    new = clean_433(pdf_to_text(pdf))
    TEXT_FILE.write_text(new, encoding="utf-8")
    JSON_FILE.write_text(json.dumps(parse_clauses(new), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return old, new


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "check"
    if cmd == "extract":
        old, new = extract(Path(argv[2]))
        sys.stdout.writelines(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "stored", "new"))
        return 0
    html = city_page()
    city, ours = current_city_url(html), stored_url()
    stale = stale_sources(html)
    if city == ours and not stale:
        print(f"Current: every source in sources.csv is still the City's linked file.")
        return 0
    if stale:
        print("REPLACED ON CITY PAGE (re-check these documents):")
        print("\n".join(f"  {s}" for s in stale))
    if city == ours:
        return 10
    print(f"NEW CONSOLIDATION\n  stored: {ours}\n  city:   {city}")
    if cmd == "update":
        pdf_bytes = _get(city)
        pdf = BYLAW_DIR / city.rsplit("/", 1)[1]
        pdf.write_bytes(pdf_bytes)
        print(f"  saved {pdf.relative_to(ROOT)} sha256={hashlib.sha256(pdf_bytes).hexdigest()}")
        old, new = extract(pdf)
        diff = list(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "stored 4.33", "new 4.33"))
        print("".join(diff) if diff else "  s. 4.33 text unchanged (other sections changed).")
    return 10


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
