# Hamilton rule tables (By-law 05-200)

Scope (decided Dec 20 2026): **Zoning By-law 05-200 only.** Parcels under Hamilton's legacy
by-laws (e.g. former Hamilton 6593, Stoney Creek 3692-92) return `needs_review`.

05-200 calls an in-house suite an **Additional Dwelling Unit (ADU)** (s. 4.33.1) and a garden
or laneway suite an **Additional Dwelling Unit - Detached** (s. 4.33.2). These rules sit in the
General Provisions (Section 4) and apply in every zone except Rural and Open Space and Park.

| File | Key | Purpose |
| --- | --- | --- |
| `sources.csv` | `document` | URL, consolidation date and SHA-256 of every cited document |
| `bylaw/` | | Stored Section 4 PDF and its s. 4.33 text/JSON extract (`quote_bylaw` reads it) |
| `zones.csv` | `zone` | Zone name, section, category, and whether Lotwise handles it |
| `adu_rules.csv` | `key` | One numeric rule per row, with clause, amending by-laws and source URL |

Results follow the by-law only: Lotwise adds no thresholds of its own (decided Dec 20 2026).

## Sources and verification

The City replaces each consolidation PDF with a new file name when the by-law is amended,
so old links go dead. The current files are listed on the City's
[Zoning By-law 05-200 page](https://www.hamilton.ca/build-invest-grow/planning-development/zoning/zoning-by-law-05-200).
`sources.csv` records the exact file each row was checked against, with its SHA-256.

On Dec 20 2026 every row of `adu_rules.csv` was compared, value and clause, with the text of
the Dec 16 2026 Section 4 consolidation (downloaded and extracted with `pdftotext`). All
values match. Rows stay `verified=false` until a person signs them off against the PDF;
flip the flag in a PR that names who checked it.

To refresh, follow [docs/SOP-bylaw-updates.md](../../../docs/SOP-bylaw-updates.md).

Known gaps:
- Semi-detached and townhouse rules. By-law 26-179 (Oct 7 2026) now allows up to two ADUs
  per semi or townhouse unit, with at most three units on a divided lot (4.33 c) i)).
- Rural, agricultural (4.33.3, 4.33.4) and Open Space zones.
- Side-yard placement of a detached suite (4.0 m from side wall, 5.0 m behind front facade).
- `zones.csv` covers the low-density zones R1 (15.1), R1a (15.2) and R2 (15.3), each
  checked against its Dec 16 2026 section PDF. Mid-rise R3, R4 and R4a are not handled yet.
- Parking (Section 5), landscaping (4.35), Building Code and servicing are not checked.
