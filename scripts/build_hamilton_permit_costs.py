"""Summarise declared construction values of Hamilton ADU building permits.

Input: the City of Hamilton's monthly "Building Activity - Statistics Canada submission" PDFs
(https://www.hamilton.ca/sites/default/files/<yyyy-mm>/building-activity-<mon><yyyy>-statscan.pdf).
Output: quartiles per suite type, printed as CSV rows for data/hamilton/build_costs.csv.

Only permit type, GFA, value and units are read. Builder names and addresses are never
stored or printed.

    pip install pdfplumber
    python scripts/build_hamilton_permit_costs.py path/to/*.pdf
"""

from __future__ import annotations

import re
import statistics
import sys

import pdfplumber

ADU = r"(additional|secondary) dwelling unit"
DETACHED = re.compile(rf"construct\w*\b.*\bdetached {ADU}", re.I | re.S)
MAX_DETACHED_GFA_M2 = 100
INTERNAL = re.compile(rf"to contain (an |a )?{ADU}", re.I | re.S)


def rows(path: str):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for r in table:
                    if len(r) != 12 or not (r[0] or "").strip().isdigit():
                        continue
                    yield {
                        "type": (r[6] or "").replace("\n", " "),
                        "gfa": _num(r[7]),
                        "work": (r[8] or "").replace("\n", " "),
                        "desc": (r[9] or "").replace("\n", " "),
                        "value": _num(r[10]),
                        "units": int(_num(r[11]) or 0),
                    }


def _num(s) -> float | None:
    s = re.sub(r"[^\d.]", "", s or "")
    try:
        return float(s)
    except ValueError:
        return None


def classify(r: dict) -> str | None:
    """'internal', 'detached' or None. One new unit per permit only, so the value is per suite."""
    if r["units"] != 1 or not r["value"]:
        return None
    text = f"{r['type']} {r['desc']}"
    if (DETACHED.search(r["desc"]) or r["type"].strip() == "Detached ADU") and r["work"].startswith("New"):
        # Drop permits whose GFA bundles a garage or is far above the 75 m2 by-law cap: their
        # value is not the cost of a suite alone.
        if re.search(r"garage", r["desc"], re.I) or not 0 < (r["gfa"] or 0) <= MAX_DETACHED_GFA_M2:
            return None
        return "detached"
    if re.search(r"internal ADU", text, re.I) or INTERNAL.search(r["desc"]):
        if re.search(r"\b(addition|detached)\b", r["desc"], re.I):
            return None  # mixed scope: the value covers more than the suite
        return "internal"
    return None


def quartiles(xs: list[float]) -> tuple[float, float, float]:
    q = statistics.quantiles(xs, n=4, method="inclusive")
    return q[0], q[1], q[2]


def main(paths: list[str]) -> None:
    found = {"internal": [], "detached": []}
    for p in paths:
        for r in rows(p):
            kind = classify(r)
            if kind:
                found[kind].append(r)
    for kind, rs in found.items():
        vals = sorted(r["value"] for r in rs)
        lo, mid, hi = quartiles(vals)
        print(f"{kind},per_suite,n={len(vals)},p25={lo:.0f},median={mid:.0f},p75={hi:.0f}")
        if kind == "detached":
            per_m2 = sorted(r["value"] / r["gfa"] for r in rs)
            lo, mid, hi = quartiles(per_m2)
            gfa = sorted(r["gfa"] for r in rs)
            print(f"{kind},per_m2,n={len(per_m2)},p25={lo:.0f},median={mid:.0f},p75={hi:.0f},"
                  f"median_gfa={statistics.median(gfa):.1f}")


if __name__ == "__main__":
    main(sys.argv[1:])
