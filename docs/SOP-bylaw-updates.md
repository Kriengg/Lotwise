# SOP: keeping Hamilton By-law 05-200 data current

**Why this exists.** Lotwise's pass/fail results come from `lotwise/data/hamilton/adu_rules.csv`,
and its explanations quote the stored by-law text. The City amends 05-200 several times a year.
It publishes each amended consolidation as a **new PDF file name** and deletes the old one. So a
stale rule gives a wrong answer in a paid report, and a stale link 404s.

## What is stored

| File | What | Who edits |
| --- | --- | --- |
| `data/hamilton/bylaw/*section4-generalprovisions*.pdf` | The current Section 4 PDF, exactly as downloaded | `bylaw_sync.py` only |
| `data/hamilton/bylaw/section-4.33.txt` | Cleaned s. 4.33 text (diff-friendly) | `bylaw_sync.py` only |
| `data/hamilton/bylaw/section-4.33.json` | The same text split by clause, read by `quote_bylaw` | `bylaw_sync.py` only |
| `data/hamilton/sources.csv` | URL, consolidation date, download date, SHA-256 of every cited document | Maintainer |
| `data/hamilton/adu_rules.csv` | Rule values with clause, amending by-laws, source URL, `verified` | Maintainer, then Reviewer |
| `data/hamilton/zones.csv` | Zones Lotwise handles, with section and source URL | Maintainer, then Reviewer |

**Rule of thumb:** the LLM quotes and explains. It never decides pass or fail, and it never
edits these files without a person reviewing the diff.

## Roles

| Role | Who (today) | Does |
| --- | --- | --- |
| Owner | Krishn | Approves and merges; decides whether to pause paid reports |
| Maintainer | Claude (or a developer) | Runs the update, edits CSVs, opens the PR |
| Reviewer | Krishn, later a planner or paralegal | Checks every changed row against the PDF, signs off |

## 1. Detect (weekly, automatic)

- The GitHub Action **bylaw-watch** runs every Monday at 13:00 UTC. You can also run it by hand
  from Actions, then "Run workflow".
- It runs `python scripts/bylaw_sync.py update`. If the City page links a different Section 4
  file, or any file in `sources.csv` is no longer linked, it **opens an issue** titled
  "By-law 05-200 Section 4: new consolidation published" with the s. 4.33 text diff.
- Also check by hand when: the City announces a housing or ADU by-law amendment, Ontario
  changes the ARU regulation (O. Reg. 299/19 as amended), or a user reports a mismatch.

## 2. Triage (same day as the issue)

1. Read the diff in the issue.
2. **No change inside 4.33** (other sections changed): update the link and fingerprint only.
   Go to step 3, skip step 4, and merge after the tests pass.
3. **Change inside 4.33, or to a zone in `zones.csv`**: treat it as a rule change. If the
   change makes our current answers wrong (stricter limits), the Owner decides whether to pause
   paid reports until the PR merges.

## 3. Update (Maintainer, within 2 business days)

```bash
git checkout -b bylaw/<consolidation-date>
python scripts/bylaw_sync.py update      # downloads the PDF, rewrites section-4.33.txt/.json
git rm lotwise/data/hamilton/bylaw/<old-section4>.pdf   # keep exactly one Section 4 PDF
```

Then by hand:
- `sources.csv`: new URL, consolidation date, download date, `sha256sum` of the new PDF.
  Re-download any other document flagged as replaced (the Section 15 zone PDFs).
- `adu_rules.csv`: change only values whose clause text changed. Update `clause`,
  `amending_bylaws` and `source_url`. Set `verified=false` on every row you touched.
- `zones.csv`: update links. Add or remove zones only from the PDF text.
- Add a row to the decisions log in the project hub: date, amending by-law, what changed.

## 4. Verify (Reviewer)

For every row with `verified=false`:
1. Open the new PDF itself, not our extracted text.
2. Find the clause, and check the value, unit and clause reference by eye.
3. If it is correct, set `verified=true`, and add `Verified-by: <name>, <date>, <rows>` to the
   PR description.

The tests also check that every rule value literally appears in its quoted clause. That
catches typos and mis-mapped clauses, but it does not replace a person reading the clause.

## 5. Test (Maintainer)

```bash
pytest -q                                   # includes: value-in-clause, extract-matches-PDF, fingerprint
LOTWISE_LIVE_TESTS=1 pytest tests/live -q   # every cited link serves a PDF
adk eval lotwise tests/eval/hamilton_synthetic.evalset.json --config_file_path tests/eval/test_config.json
```

If a rule changed, update the affected expectations in `tests/eval/cases.json` by hand, with
the new arithmetic in the PR. Then run `python scripts/build_evalsets.py`.

## 6. Approve and release (Owner)

- Merge only when CI is green and every changed row is `verified=true` with a named reviewer.
- Close the bylaw-watch issue with a link to the PR.
- Target: **within 5 business days** of the City publishing. Paid reports issued in between
  cite the consolidation date they used. Every report already tells the homeowner to confirm
  with the City (Zoning Verification Certificate) and a professional.

## Legal and liability notes

- Lotwise gives information, not legal or planning advice. Every report says so and names the
  consolidation date it relied on.
- The stored PDF is the City's by-law, kept for traceability in a private repository. The
  City's Open Data Licence covers its datasets, not necessarily its by-law PDFs, so check
  before redistributing the PDF publicly.
- Never let a model rewrite rule values on its own. Model-assisted extraction is fine as a
  draft, but a person verifies every value.
