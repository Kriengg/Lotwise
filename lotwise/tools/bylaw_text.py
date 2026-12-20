"""quote_bylaw: verbatim By-law 05-200 s. 4.33 text by clause, for explaining results.

Grounding, not deciding: pass/fail comes from adu_rules.csv. This tool lets an agent quote
the exact clause a result rests on. The text is extracted from the stored City PDF by
scripts/bylaw_sync.py (see docs/SOP-bylaw-updates.md), so it is deterministic and offline.
"""

from __future__ import annotations

import csv
import json
import re
from functools import lru_cache

from lotwise.config import data_dir

SECTION4_DOC = "05-200 Section 4 General Provisions"
_CLAUSE = re.compile(r"^\s*(4\.33(?:\.\d)?)\s*(?:([a-z])\))?")


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _source() -> dict:
    with (data_dir() / "hamilton" / "sources.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["document"] == SECTION4_DOC:
                return {"source_url": row["url"], "consolidation": row["consolidation"]}
    return {}


def quote_bylaw(clause: str) -> dict:
    """Return the exact text of a Hamilton By-law 05-200 section 4.33 clause.

    Use it to quote the by-law when explaining a pass, fail or needs_review result.
    Quote the returned text as-is; do not paraphrase it as if it were the by-law.

    Args:
        clause: A clause reference such as "4.33.2 d)", "4.33.2 g) i)" or "4.33.1".
            Sub-items like "i)" return their whole lettered clause.
    """
    clauses = _load(str(data_dir() / "hamilton" / "bylaw" / "section-4.33.json"))
    m = _CLAUSE.match(clause or "")
    if not m or m.group(1) not in clauses:
        return {"status": "not_found", "reason": f"No clause '{clause}' in s. 4.33.",
                "available": sorted(clauses)}
    sub = clauses[m.group(1)]
    letter = f"{m.group(2)})" if m.group(2) else None
    if letter and letter not in sub["items"]:
        return {"status": "not_found", "reason": f"No item {letter} in {m.group(1)}.",
                "available": [f"{m.group(1)} {k}" for k in sub["items"]]}
    text = sub["items"][letter] if letter else " ".join(sub["items"].values())
    return {
        "status": "found",
        "clause": f"{m.group(1)} {letter}" if letter else m.group(1),
        "title": sub["title"],
        "text": text,
        "amended_by": sub["amended_by"],
        "bylaw": "City of Hamilton Zoning By-law 05-200",
        **_source(),
    }
