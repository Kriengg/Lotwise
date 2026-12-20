# Hamilton rule tables (By-law 05-200)

Scope (decided Dec 20 2026): **Zoning By-law 05-200 only.** Parcels under Hamilton's legacy
by-laws (e.g. former Hamilton 6593, Stoney Creek 3692-92) return `needs_review`.

05-200 calls an in-house suite an **Additional Dwelling Unit (ADU)** (s. 4.33.1) and a garden
or laneway suite an **Additional Dwelling Unit - Detached** (s. 4.33.2). These rules sit in the
General Provisions (Section 4) and apply in every zone except Rural and Open Space and Park.

| File | Key | Purpose |
| --- | --- | --- |
| `zones.csv` | `zone` | Zone name, section, category, and whether Lotwise handles it |
| `adu_rules.csv` | `key` | One numeric rule per row, with clause, amending by-laws and source URL |

Results follow the by-law only: Lotwise adds no thresholds of its own (decided Dec 20 2026).

## Verification

Values were transcribed on Dec 20 2026 from the
[Aug 2026 consolidation of Section 4](https://www.hamilton.ca/sites/default/files/2026-08/zoningby-law05-200-section4-generalprovisions-aug2026.pdf).
Every row stays `verified=false` until a person reads the clause in that PDF and signs it off.
Flip the flag in the same PR that records who checked it.

Known gaps:
- Semi-detached and townhouse rules (4.33.1 text is ambiguous in the consolidation; a
  forthcoming amendment aligns it with Planning Act s. 35.1(1)).
- Rural, agricultural (4.33.3, 4.33.4) and Open Space zones.
- Side-yard placement of a detached suite (4.0 m from side wall, 5.0 m behind front facade).
- `zones.csv` covers the low-density zones R1, R1a and R2 (names from s. 2.1 j). R1a's
  section number 15.2 is inferred from the order of 15.1 (R1) and 15.3 (R2); confirm it.
  The mid-rise zones R3, R4 and R4a are not handled yet.
- Parking (Section 5), landscaping (4.35), Building Code and servicing are not checked.
