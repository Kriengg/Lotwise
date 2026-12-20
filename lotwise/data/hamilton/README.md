# Hamilton rule tables

**Every number in these CSVs is a PLACEHOLDER (`verified=false`).** They exist so the
pipeline and tests run end to end in Phase 0. Phase 1 replaces each row with values
transcribed from Hamilton Zoning By-law 05-200 (as amended, incl. By-law 25-038 and
O. Reg. 462/24), fills `section` with the exact clause, and flips `verified` to `true`
only after a second person checks it.

| File | Key | Purpose |
| --- | --- | --- |
| `bylaw_map.csv` | `zone` | Which by-law governs a parcel's zone; `in_scope=false` means "not handled yet" |
| `suite_rules.csv` | `zone, suite_type` | Permission, minimum lot area, setbacks, lane requirement |

Assumption (not yet confirmed by Krishn): Phase 0/1 covers **By-law 05-200 only**.
Parcels under the five legacy Hamilton by-laws return `needs_review`.
