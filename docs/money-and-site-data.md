# Money and site data (Phase 2)

All tables are in `lotwise/data/hamilton/`. Every row has a source URL, a retrieval date and
`verified=false`. Flip `verified` only in a PR that names who checked the row against its source.
Source files with their SHA-256 are in `money_sources.csv`; `LOTWISE_LIVE_TESTS=1 pytest
tests/live/test_money_sources_live.py` fails when CMHC or the City replaces one.

| File | Used by | What it holds |
| --- | --- | --- |
| `build_costs.csv` | `estimate_suite_economics` | Build cost quartiles per suite type |
| `rents.csv`, `rent_zones.csv` | `estimate_suite_economics` | CMHC Oct 2026 rents and vacancy; community to CMHC zone |
| `financing_programs.csv` | `list_financing_options` | Active programs, plus programs we must not offer |
| `cmhc_refinance_premiums.csv` | `list_financing_options` | CMHC premium bands for the secondary-suite refinance |
| `site_rules.csv` | `check_site_feasibility` | Fire access distance and basement OBC minimums |

## Build costs

Source: the City of Hamilton's monthly building-activity submissions to Statistics Canada
(Feb to Jun and Aug to Nov 2026; the Jan and Jul files were not found at the usual path).
`scripts/build_hamilton_permit_costs.py` reads only permit type, GFA, declared construction
value and units created. It never stores builder names or addresses.

| Suite | Basis | p25 | Median | p75 | Permits |
| --- | --- | --- | --- | --- | --- |
| In-house (internal ADU) | per suite | $55,398 | $60,000 | $74,238 | 102 |
| Garden/laneway (detached ADU, 100 m2 or less, no garage) | per m2 GFA | $2,491 | $2,732 | $3,616 | 8 |

Limits to say out loud in every report:
- These are **declared values at permit**, not final invoices. They usually leave out design
  fees, permit fees, appliances, service upgrades and contingency, so real all-in costs run higher.
- The detached sample is 8 permits. The tool marks it `small_sample` and the agent must say so.
- A detached suite is costed at the planned GFA, or by default at the largest one-storey
  footprint the zoning envelope allows (`min(max_footprint_m2, max_gfa_m2)`).

## Rents

CMHC Rental Market Survey, October 2026, Hamilton data tables (published Dec 2026). The range is
the average rent of occupied apartments (Table 1.1.9, occupied; many long-term tenants) to the
average rent of vacant apartments (Table 1.1.9, vacant; closer to a new lease). Vacancy is
Table 1.1.1. Communities map to CMHC zones: Hamilton to Zones 1-6, Stoney Creek to Zone 7,
Ancaster, Dundas, Flamborough and Glanbrook to Zone 9. When CMHC suppresses a figure, the tool
falls back to the Hamilton CMA row and says so. CMHC surveys purpose-built rentals, not suites.

## Payback

`cost / (monthly rent x 12 x (1 - vacancy))`, three scenarios (low cost and high rent, medians,
high cost and low rent), each with and without the Hamilton grant. It ignores property tax,
insurance, maintenance, owner-paid utilities, mortgage interest, the CMHC premium and income tax.

## Financing

| Program | Status | Key terms (checked Dec 20 2026) |
| --- | --- | --- |
| Insured refinance for a secondary suite (CMHC, Sagen, Canada Guaranty) | Active since Jan 15 2025 | Up to 90% of as-improved value, value under $2M, up to 30-year amortization, max 4 units, owner or relative occupies a unit rent-free, no equity take-out |
| Hamilton ADU and Multi-Plex Housing Incentive Program | Active | 70% of eligible costs up to $40,000 per ADU; permit on or after Oct 9 2025; occupancy by Aug 4 2027 or within 18 months of approval; must be in the Housing for Hamilton CIP area, not Roxborough |
| Canada Secondary Suite Loan Program | Not offered | Cancelled in Budget 2025 |
| Hamilton Housing Acceleration Incentive Program | Not offered | For 7+ unit projects; excludes ADUs |
| Ontario Renovates (Hamilton homeowner stream) | Not offered | Low-income repairs only, no suite stream listed |

## Site checks

| Check | Threshold | Source |
| --- | --- | --- |
| Street to detached suite entrance | 45 m max | OBC/Fire Code as summarised in Hamilton's 2020 SDU Discussion Paper (s. 6.5, 11.1) |
| Basement ceiling height | 1.95 m min | OBC 2024 Div. B 9.5.3. (via City of Oshawa guide) |
| Clear height under beams and ducts | 1.85 m min | OBC 2024 Div. B 9.5.3. |
| Bedroom egress window | 0.35 m2, no side under 380 mm | OBC 2024 Div. B 9.9.10.1. |

The OBC rows cite a municipal guide, not the regulation text, because e-Laws was not reachable
from the build sandbox. A person should confirm them against O. Reg. 163/24 before flipping
`verified`. Servicing capacity, grading, spatial separation, fire separation, heritage and
conservation-authority review are returned as flags for a professional, never as a pass.
