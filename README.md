# Lotwise

Agentic feasibility check for Ontario secondary suites (basement, garden, laneway).
Pilot city: **Hamilton**. Built on Google Agent Development Kit (ADK) 2.17 and Gemini.

> **Information only.** Lotwise is not legal, planning, engineering or financial advice.
> Every report must be reviewed by a qualified professional and confirmed with the City.

**Status (Phase 1a):** the zoning step uses real By-law 05-200 s. 4.33 rules, each row
citing its clause and source, but no row has been signed off by a person yet
(`verified=false`). Parcel lookup (Phase 1b) can use live City of Hamilton open data for the
zone and by-law; lot dimensions still come from the homeowner. Only By-law 05-200 is in scope.
Do not show results to a real homeowner yet.

## How it works

```mermaid
flowchart LR
  U[Homeowner address] --> Z[1 zoning]
  Z -->|state.zoning| F[2 feasibility]
  F -->|state.site| M[3 money]
  M -->|state.money| R[4 report]
  Z -. tools .-> T[(hamilton_rules.py + CSV tables)]
  R -. tool .-> D[(fixed disclaimer)]
```

| Step | Agent | Tools (deterministic Python) | Writes state key | Phase 0 |
| --- | --- | --- | --- | --- |
| 1 | `zoning` | `lookup_parcel` (synthetic or Hamilton open data), `assess_hamilton_suites` | `zoning` | Working, 05-200 s. 4.33 rules (unverified) |
| 2 | `feasibility` | none yet | `site` | Placeholder, lists pending checks |
| 3 | `money` | none yet | `money` | Placeholder, no figures |
| 4 | `report` | `quote_bylaw`, `get_disclaimer` | `report` | Working; quotes the clause behind each fail or review |

The root is an ADK `Workflow` with one linear chain (`START -> zoning -> feasibility -> money -> report`).
ADK 2.17 deprecates `SequentialAgent` in favour of `Workflow`; the behaviour is the same.
Gemini picks tools and writes prose; every rule and number comes from the tools.

## Repo layout

```
lotwise/                  # the ADK app; `adk web` lists it as "lotwise"
  agent.py                # root_agent (Workflow) and the 4 LlmAgents
  config.py               # env-driven settings (model, data dir)
  gis/hamilton_open_data.py # ArcGIS client: Addresses, Zoning By-law Boundary, Buildings
  tools/parcels.py        # lookup_parcel -> session state["parcel"]
  tools/hamilton_rules.py # assess_hamilton_suites (05-200 s. 4.33)
  tools/bylaw_text.py     # quote_bylaw: verbatim s. 4.33 clause text for explanations
  tools/report.py         # fixed disclaimer
  data/hamilton/bylaw/    # stored Section 4 PDF + extracted s. 4.33 text (see SOP)
  data/hamilton/          # 05-200 rule tables, one cited clause per row
  data/synthetic/         # fake parcels for free-tier testing
  .env.example            # LOCAL settings template
  .env.prod.example       # PROD (Phase 4) settings, reference only
  tools/permits.py        # Hamilton ADU permit checklist (data/hamilton/permit_checklist.csv)
  web/                    # homeowner web front end (FastAPI + Jinja), see "Web front end"
tests/                    # pytest, no Gemini key needed
```

## Run it on Windows (PowerShell)

Needs Python 3.11+ (`py --version`) and Git.

```powershell
# 1. Clone anywhere you like
git clone https://github.com/Kriengg/Lotwise C:\dev\Lotwise
cd C:\dev\Lotwise

# 2. Virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
# If scripts are blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

# 3. Dependencies
pip install -r requirements-dev.txt

# 4. Your key (file is git-ignored; never commit it)
Copy-Item lotwise\.env.example lotwise\.env
notepad lotwise\.env      # paste your Google AI Studio key into GOOGLE_API_KEY

# 5. Tests (offline, no key used)
pytest -q

# 6. Dev UI at http://localhost:8000, pick "lotwise" top-left
adk web
```

To keep chat sessions between restarts:
`adk web --session_service_uri "sqlite+aiosqlite:///./sessions.db"`.

macOS/Linux: same steps with `python3 -m venv .venv`, `source .venv/bin/activate` and `cp`.

### Try these synthetic addresses

| Address | Expected zoning result |
| --- | --- |
| 101 Example Crescent | R1: in-house suite passes; laneway suite passes, up to 66.5 m2 footprint |
| 22 Placeholder Avenue | R1: in-house passes; garden suite fails (shallow rear yard, narrow side yard) |
| 7 Testing Road | R2: garden suite passes, but lot coverage leaves only 15 m2 of footprint |
| 40 Stub Court | Already 4 units, both fail |
| 88 Sample Street | Legacy by-law 6593, needs review |
| 15 Mockingbird Mews | Unknown zone, needs review |
| 3 Fixture Lane | Semi-detached, needs review |
| 9 Sandbox Street | Site-specific exception 999, needs review |
| 12 Mock Orange Way | R1a, garden suite passes, up to 56 m2 footprint |

These are fictional. On the free Gemini tier, prompts may be used by Google to improve
its models, so never enter a real homeowner's address or personal data.

## Web front end (Phase 3)

A simple homeowner site: an address and lot-facts form, then the feasibility report on one
printable page (zoning fit, site checks, cost and rent ranges, payback, financing programs,
the Hamilton permit checklist, the by-law text behind each fail, numbered sources and the
disclaimer). **Download PDF report** returns a branded PDF built on the server
(`lotwise/web/pdf.py`, ReportLab): a cover page with the Lotwise wordmark, address, date and
report ID, then the full report with "Page x of y", the report ID and a short disclaimer in
every footer. The report ID (`LW-<date>-<hash>`) is the same for the same answers on the same
day. ReportLab is a pure-Python wheel plus Pillow, so no GTK or other native install is needed
on Windows (WeasyPrint would need GTK). The PDF never includes the optional AI summary, so the
paid report stays deterministic. **Print this page** still uses the browser.

```powershell
pip install -r requirements-dev.txt          # adds jinja2 + reportlab; FastAPI and uvicorn come with ADK
uvicorn lotwise.web.app:app --env-file lotwise/.env --port 8080 --reload
# open http://127.0.0.1:8080  (adk web can keep running on 8000)
```

| Setting in `lotwise/.env` | Effect |
| --- | --- |
| `LOTWISE_PARCEL_SOURCE=synthetic` | Fictional test parcels (default); the address box suggests them |
| `LOTWISE_PARCEL_SOURCE=hamilton_open_data` | Live City zone lookup; the homeowner types lot sizes |
| `LOTWISE_WEB_NARRATIVE=1` | Adds an optional "AI summary" tick box that runs the 4 ADK agents on Gemini |
| `LOTWISE_ENV=prod` | Hides the test-mode banner (only for a reviewed production deployment) |

How it works: the report is built by `lotwise/web/report.py`, which calls the same pure
functions as the agents' tools (`assess_parcel`, `site_checks`, `suite_economics`,
`financing_options`, `permit_checklist`, `quote_bylaw`). No LLM decides or writes any
verdict or number, so the report is reproducible, free to run and testable offline. Gemini is
optional and only adds prose above the tables.

Privacy: the app keeps no database, cookies or logs of what is typed; pages are sent
`Cache-Control: no-store` with a strict Content-Security-Policy. The form asks for no name,
email, phone, income or mortgage figures. In test mode a banner says to use only fictional,
public or your own addresses. The permit checklist is transcribed from the City's ADU page
and ADU Requirement Checklist (`data/hamilton/permit_checklist.csv`, `verified=false`).

## By-law text and keeping it current

Pass or fail comes from `adu_rules.csv`. The report agent quotes the exact by-law wording
with `quote_bylaw("4.33.2 d)")`, which reads text extracted from the stored City PDF.
s. 4.33 is about 4 pages (about 3k tokens), so a deterministic clause lookup is used instead of
embeddings or a vector store. It returns exact text with exact citations, costs nothing and
works offline. Revisit this when we cover many sections or cities.

The update procedure (weekly GitHub Action, diff, re-verify, test, approve) is in
[docs/SOP-bylaw-updates.md](docs/SOP-bylaw-updates.md).

## Parcel data (Phase 1b)

Set `LOTWISE_PARCEL_SOURCE=hamilton_open_data` in `lotwise/.env` to look up real addresses.

| What | Source | Public? |
| --- | --- | --- |
| Address point | [Addresses](https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Addresses/FeatureServer/1) | Yes |
| Zone, parent by-law, exceptions, holdings | [Zoning By-law Boundary](https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Zoning_By_law_Boundary/FeatureServer/1) | Yes |
| House footprint estimate | [Buildings](https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Buildings/FeatureServer/8) (aerial, "best-fit" rectangles) | Yes |
| Lot area, width, yards | `Hamilton_Assessment_Parcel` (Teranet) needs a token | **No**, so the homeowner supplies these |

Flow: `lookup_parcel` saves the parcel to session state, then `assess_hamilton_suites` reads
the zone from state (not from the model) and merges only the lot facts the homeowner stated.
A missing fact gives `needs_review` with the list of what to ask, never a guess. Any
site-specific exception or holding provision on the zone gives `needs_review`.

Checked live on Dec 20 2026 (`LOTWISE_LIVE_TESTS=1 pytest tests/live`). Address fields store
full words ("Street", "West"), so the parser expands "St W". A community after a comma
("..., Dundas") narrows the match. Legacy parent by-laws come back as text such as
"3581-86 Dundas" or "6593 Former Hamilton". The footprint estimate is the building that
contains the address point, else the one with the nearest centre within 20 m.

Attribution, shown with every live result: "Contains public sector Data made available under
the City of Hamilton's Open Data Licence." The licence allows commercial use; see
[docs/data-licences.md](docs/data-licences.md) for the terms and what they require of reports.

Privacy: the live lookup sends the address to the City's ArcGIS service, and the chat goes to
Gemini. On the free tier, use only public addresses or your own, never a client's.

## Regression set (Phase 1c)

`tests/eval/cases.json` holds 20 cases with hand-worked expected results: 15 synthetic parcels
and 5 public civic addresses from the City's live data. They run two ways.

| Run | Command | Needs |
| --- | --- | --- |
| Deterministic tools only | `pytest tests/eval` (add `LOTWISE_LIVE_TESTS=1` for the 5 live cases) | Nothing; network for live |
| Full agent with Gemini | see below | Your AI Studio key |

```powershell
pip install -r requirements-eval.txt
python scripts/build_evalsets.py          # only after editing cases.json
$env:LOTWISE_PARCEL_SOURCE="synthetic"
adk eval lotwise tests/eval/hamilton_synthetic.evalset.json --config_file_path tests/eval/test_config.json
$env:LOTWISE_PARCEL_SOURCE="hamilton_open_data"
adk eval lotwise tests/eval/hamilton_live.evalset.json --config_file_path tests/eval/test_config.json
```

The agent eval checks that Gemini calls `lookup_parcel`, `assess_hamilton_suites` and
`get_disclaimer` in order, and passes the address and only the lot facts the homeowner stated.
The verdicts themselves come from the tools, so the pytest run is what checks the rules.
A full run uses about 20 to 60 Gemini calls on the free tier.

## Configuration

| Variable | LOCAL | PROD (Phase 4) |
| --- | --- | --- |
| `GOOGLE_GENAI_USE_VERTEXAI` | `FALSE` | not set |
| `GOOGLE_API_KEY` | your AI Studio key | not set (service account, ADC) |
| `GOOGLE_GENAI_USE_ENTERPRISE` | not set | `True` |
| `GOOGLE_CLOUD_PROJECT` / `_LOCATION` | not set | `lotwise-prod` / `northamerica-northeast2` |
| `LOTWISE_MODEL` | `gemini-3.8-flash` | same |
| `LOTWISE_DATA_DIR` | defaults to `lotwise/data` | mounted bucket path |
| `LOTWISE_PARCEL_SOURCE` | `synthetic` (or `hamilton_open_data`) | `hamilton_open_data` |

## Next (Phase 1)

1. Sign off each row of `data/hamilton/adu_rules.csv` against the by-law PDF.
2. Run the Gemini `adk eval` on your laptop and record the baseline score.
3. Phase 2 (feasibility and money tools) is in place; data, sources and limits are in
   [docs/money-and-site-data.md](docs/money-and-site-data.md). Sign off its rows too.
