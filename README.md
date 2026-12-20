# Lotwise

Lotwise tells an Ontario homeowner whether they can add a secondary suite (basement, garden or
laneway), what it may cost and earn, how to finance it and how to get the permit.
Pilot city: **Hamilton** (Zoning By-law 05-200). Built on Google Agent Development Kit (ADK)
2.17.1, Gemini and Python 3.11.

> **Information only.** Lotwise is not legal, planning, engineering or financial advice.
> Every report must be reviewed by a qualified professional and confirmed with the City.

![Sample Lotwise web report for a fictional address](docs/images/web-report-summary.png)

*Sample report for **101 Example Crescent**, a fictional test parcel. No real home is shown.*

## Status (Dec 20 2026)

| Phase | What | State |
| --- | --- | --- |
| 0 | ADK scaffold, 4-step agent pipeline | Done |
| 1 | Zoning: real By-law 05-200 s. 4.33 rules, live City parcel lookup, R1/R1a/R2, 20-case regression set | Done (PRs 1-5) |
| 2 | Site feasibility, costs, rents, payback, financing programs; branded PDF report | Done (PRs 6, 8) |
| 3 | Homeowner web front end; test with 10 homeowners; sign 3 designer or builder partners | Code done (PR 7). Homeowner tests and partners not started |
| 4 | Deploy to Cloud Run (Toronto), plus agent endpoints: A2A v1.0 card, MCP server, llms.txt | Demo deploy ready ([docs/deploy-cloud-run.md](docs/deploy-cloud-run.md)). Firestore, Cloud Storage, Secret Manager later |

**Not ready for real homeowners yet.** No data row has been signed off by a person
(`verified=false` everywhere), so every page and PDF shows a test-mode stamp. See
[Open sign-offs](#open-sign-offs).

## Two apps, one codebase

| | `adk web` | `uvicorn lotwise.web.app:app` |
| --- | --- | --- |
| What it is | Google's developer console for the agents | The homeowner-facing product |
| Who it's for | You, for debugging agent behaviour and evals | Homeowners and testers |
| Shows | Chat, traces, tool calls, the agent graph | Form, report, PDF download |
| Uses Gemini | Yes, every step | No. The report calls the deterministic tools directly. Optional AI summary only |
| URL | http://localhost:8000 | http://127.0.0.1:8080 |

Both are FastAPI apps served by uvicorn; `adk web` wraps its own dev UI around the agents.
In Spring terms, `adk web` is Actuator plus a test console and `lotwise/web` is the controller layer.
They can run side by side.

```mermaid
flowchart LR
  subgraph Product["lotwise/web (homeowner app)"]
    W[Form] --> B[report.build_report]
    B --> H[HTML report]
    B --> P[pdf.render_pdf]
  end
  subgraph Agents["lotwise/agent.py (adk web, adk eval)"]
    Z[1 zoning] --> F[2 feasibility] --> M[3 money] --> R[4 report]
  end
  B --> T[(Deterministic tools + CSV tables)]
  Z & F & M & R -. tool calls .-> T
  W -. optional AI summary .-> Agents
```

Business rules, numbers and verdicts live in code and data tables (`lotwise/tools`,
`lotwise/data`). Gemini only picks tools and writes prose.

| Step | Agent | Tools (deterministic Python) | Writes state key |
| --- | --- | --- | --- |
| 1 | `zoning` | `lookup_parcel`, `assess_hamilton_suites` | `zoning` |
| 2 | `feasibility` | `check_site_feasibility` | `site` |
| 3 | `money` | `estimate_suite_economics`, `list_financing_options` | `money` |
| 4 | `report` | `quote_bylaw`, `get_disclaimer` | `report` |

The root is an ADK `Workflow` with one linear chain (`START -> zoning -> feasibility -> money -> report`).
ADK 2.17 deprecates `SequentialAgent` in favour of `Workflow`; the behaviour is the same.

## Run it on Windows

Needs Python 3.11 (`py -3.11 --version`) and Git. Commands are for **cmd**; PowerShell
differences are noted.

```bat
:: 1. Clone (the repo folder ends up at C:\dev\Lotwise\Lotwise)
mkdir C:\dev\Lotwise
cd C:\dev\Lotwise
git clone https://github.com/Kriengg/Lotwise
cd Lotwise

:: 2. Virtual environment
py -3.11 -m venv .venv
.venv\Scripts\activate.bat
::    PowerShell instead: .\.venv\Scripts\Activate.ps1
::    (if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned)

:: 3. Dependencies (ADK, jinja2, reportlab, pytest, pypdf; all pip wheels, nothing native)
pip install -r requirements-dev.txt

:: 4. Settings and your key (lotwise\.env is git-ignored; never commit it)
copy lotwise\.env.example lotwise\.env
notepad lotwise\.env

:: 5. Tests (offline, no key used)
pytest -q

:: 6a. Homeowner app at http://127.0.0.1:8080
uvicorn lotwise.web.app:app --env-file lotwise\.env --port 8080 --reload

:: 6b. Agent dev console at http://localhost:8000 (pick "lotwise" top-left), in a second window
adk web
```

To keep `adk web` chat sessions between restarts:
`adk web --session_service_uri "sqlite+aiosqlite:///./sessions.db"`.
macOS/Linux: `python3.11 -m venv .venv`, `source .venv/bin/activate`, `cp` and `/` paths.

### Gotchas we hit

| Symptom | Cause | Fix |
| --- | --- | --- |
| `Activate.ps1` does nothing or errors in cmd | `.ps1` is PowerShell only | In cmd use `.venv\Scripts\activate.bat` |
| Gemini says the key is invalid although `.env` is right | An old `GOOGLE_API_KEY` set in Windows environment variables. `adk web` lets `.env` win, but `uvicorn --env-file` does **not** override variables already set | Check with `echo %GOOGLE_API_KEY%`. Clear it for the window with `set GOOGLE_API_KEY=`, or delete it under *System Properties > Environment Variables* and open a new window |
| Unsure the key format is right | New Google AI Studio keys can start with `AQ.`; older ones start with `AIza` | Paste the key exactly as shown, no quotes |
| Real addresses come back "No parcel matches" | Default parcel source is the fictional test set | Set `LOTWISE_PARCEL_SOURCE=hamilton_open_data` in `lotwise\.env`, then restart |
| Port 8000 already in use | `adk web` and the homeowner app both default to 8000 | Run the homeowner app with `--port 8080` as above |

### Try these fictional addresses

With `LOTWISE_PARCEL_SOURCE=synthetic` (the default), the address box suggests these. Their
lot facts are filled in; anything typed in the form replaces them.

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

On the free Gemini tier, prompts may be used by Google to improve its models, so never enter
a client's or homeowner's real address or personal data. Use fictional, public or your own.

## Homeowner web app

![Form filled in for a fictional address](docs/images/web-form.png)

The form asks for an address and, optionally, lot, site and money facts. Blank means "not
stated": the report lists what to find out instead of guessing. The report shows, per suite
type, the zoning verdict and envelope, the exact by-law text behind each fail, site checks,
cost and rent ranges with payback scenarios, financing programs and the Hamilton permit
checklist, then numbered sources and the disclaimer.

![Report detail: zoning envelope, site checks and money](docs/images/web-report-detail.png)

**Download PDF report** returns a branded PDF built on the server (`lotwise/web/pdf.py`,
ReportLab): a cover page with the Lotwise wordmark (placeholder), address, date and a report
ID, then the full report with "Page x of y", the report ID and a short disclaimer in every
footer. The report ID (`LW-<date>-<hash>`) is the same for the same answers on the same day.
The PDF never includes the optional AI summary, so the paid report stays deterministic.

<img src="docs/images/pdf-cover.png" alt="PDF report cover page for a fictional address" width="420">

| Setting in `lotwise\.env` | Effect |
| --- | --- |
| `LOTWISE_PARCEL_SOURCE=synthetic` | Fictional test parcels (default) |
| `LOTWISE_PARCEL_SOURCE=hamilton_open_data` | Live City zone lookup; the homeowner types lot sizes |
| `LOTWISE_WEB_NARRATIVE=1` | Adds an "AI summary" tick box that runs the 4 ADK agents on Gemini (needs a key) |
| `LOTWISE_ENV=prod` | Hides the test-mode banner and PDF stamp (only once data is signed off) |

Design notes: `lotwise/web/report.py` calls the same pure functions as the agents' tools
(`assess_parcel`, `site_checks`, `suite_economics`, `financing_options`, `permit_checklist`,
`quote_bylaw`), so the report is reproducible, free to run and tested offline. FastAPI,
uvicorn and python-multipart come with ADK; the only extra runtime packages are `jinja2` and
`reportlab` (a pure-Python wheel, so no GTK as WeasyPrint would need).

Privacy: no database, cookies or logs of what is typed; pages are sent `Cache-Control: no-store`
with a strict Content-Security-Policy. The form asks for no name, email, phone, income or
mortgage figures.

## For AI agents (A2A and MCP)

The web app also serves other agents, from the same deterministic report (no LLM in the path):

| Endpoint | Protocol |
| --- | --- |
| `/.well-known/agent-card.json` | A2A v1.0 agent card; calls go to `/a2a/jsonrpc` (`SendMessage`) or `/a2a/rest/message:send` |
| `/mcp` | MCP Streamable HTTP, stateless; tools `assess_suite_feasibility`, `list_test_addresses`, `quote_bylaw` |
| `/llms.txt` | Plain-language map with an example call |

Code: `lotwise/web/agent_api.py`. Tests: `tests/web/test_agent_api.py`. Deploy to Cloud Run:
[docs/deploy-cloud-run.md](docs/deploy-cloud-run.md) (`deploy\cloudrun-deploy.cmd YOUR_PROJECT_ID`).

## By-law text and keeping it current

Pass or fail comes from `adu_rules.csv`. The report agent quotes the exact by-law wording
with `quote_bylaw("4.33.2 d)")`, which reads text extracted from the stored City PDF.
s. 4.33 is about 4 pages (about 3k tokens), so a deterministic clause lookup is used instead of
embeddings or a vector store. It returns exact text with exact citations, costs nothing and
works offline. Revisit this when we cover many sections or cities.

The update procedure (weekly GitHub Action, diff, re-verify, test, approve) is in
[docs/SOP-bylaw-updates.md](docs/SOP-bylaw-updates.md).

## Parcel data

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

## Regression set and agent eval

`tests/eval/cases.json` holds 20 cases with hand-worked expected results: 15 synthetic parcels
and 5 public civic addresses from the City's live data. They run two ways.

| Run | Command | Needs |
| --- | --- | --- |
| Deterministic tools only | `pytest tests/eval` (add `LOTWISE_LIVE_TESTS=1` for the 5 live cases) | Nothing; network for live |
| Full agent with Gemini | see below | Your AI Studio key |

```bat
:: Windows cmd (in PowerShell use $env:LOTWISE_PARCEL_SOURCE="synthetic" instead of set)
pip install -r requirements-eval.txt
:: rebuild the evalsets only after editing cases.json:
python scripts\build_evalsets.py
set LOTWISE_PARCEL_SOURCE=synthetic
adk eval lotwise tests\eval\hamilton_synthetic.evalset.json --config_file_path tests\eval\test_config.json
set LOTWISE_PARCEL_SOURCE=hamilton_open_data
adk eval lotwise tests\eval\hamilton_live.evalset.json --config_file_path tests\eval\test_config.json
```

The agent eval checks that Gemini calls `lookup_parcel`, `assess_hamilton_suites` and
`get_disclaimer` in order, and passes the address and only the lot facts the homeowner stated.
The verdicts themselves come from the tools, so the pytest run is what checks the rules.
A full run uses about 20 to 60 Gemini calls on the free tier.

## Repo layout

```
lotwise/                    # the ADK app; `adk web` lists it as "lotwise"
  agent.py                  # root_agent (Workflow) and the 4 LlmAgents
  config.py                 # env-driven settings (model, data dir, parcel source)
  gis/hamilton_open_data.py # ArcGIS client: Addresses, Zoning By-law Boundary, Buildings
  tools/parcels.py          # lookup_parcel -> session state["parcel"]
  tools/hamilton_rules.py   # assess_hamilton_suites (05-200 s. 4.33)
  tools/feasibility.py      # check_site_feasibility (servicing, fire access, basement minimums)
  tools/money.py            # build cost, CMHC rents, payback, financing programs
  tools/permits.py          # Hamilton ADU permit checklist
  tools/bylaw_text.py       # quote_bylaw: verbatim s. 4.33 clause text
  tools/report.py           # fixed disclaimer
  web/app.py                # homeowner app: routes, form parsing, security headers
  web/report.py             # builds the report dict from the tools (no LLM)
  web/pdf.py                # branded PDF (ReportLab)
  web/narrative.py          # optional Gemini summary via the ADK pipeline
  web/templates, web/static # Jinja pages and CSS
  data/hamilton/            # rule, cost, rent, program and permit tables, one cited source per row
  data/hamilton/bylaw/      # stored Section 4 PDF + extracted s. 4.33 text (see SOP)
  data/synthetic/           # fictional parcels for free-tier testing
  .env.example              # LOCAL settings template
  .env.prod.example         # PROD (Phase 4) settings, reference only
scripts/                    # by-law sync, permit-cost builder, evalset builder
tests/                      # pytest; tests/live needs LOTWISE_LIVE_TESTS=1 and network
docs/                       # SOP, data licences, money and site data notes, README images
```

## Configuration

| Variable | LOCAL | PROD (Phase 4) |
| --- | --- | --- |
| `GOOGLE_GENAI_USE_VERTEXAI` | `FALSE` | not set |
| `GOOGLE_API_KEY` | your AI Studio key | not set (service account, ADC) |
| `GOOGLE_GENAI_USE_ENTERPRISE` | not set | `True` |
| `GOOGLE_CLOUD_PROJECT` / `_LOCATION` | not set | `lotwise-prod` / `northamerica-northeast2` |
| `LOTWISE_MODEL` | `gemini-3.8-flash` | same |
| `LOTWISE_ENV` | `local` | `prod` |
| `LOTWISE_DATA_DIR` | defaults to `lotwise/data` | mounted bucket path |
| `LOTWISE_PARCEL_SOURCE` | `synthetic` (or `hamilton_open_data`) | `hamilton_open_data` |
| `LOTWISE_WEB_NARRATIVE` | `1` to offer the AI summary | off until reviewed |

## Tests

| Command | What it covers | Needs |
| --- | --- | --- |
| `pytest -q` | Rules, tools, agent wiring, web app, PDF, 20 golden cases | Nothing (offline) |
| `set LOTWISE_LIVE_TESTS=1` then `pytest tests\live` | City ArcGIS lookups, every cited link still live | Network |
| `adk eval ...` (above) | Gemini picks the right tools with the right arguments | AI Studio key |

GitHub Actions runs `pytest -q` on every push. A weekly `bylaw-watch` Action checks whether the
City has published a new 05-200 consolidation (see the SOP).

## Open sign-offs

Every data row starts as `verified=false` until a person checks it against its source.

| What | File | Rows | Owner |
| --- | --- | --- | --- |
| By-law 05-200 s. 4.33 rule values | `data/hamilton/adu_rules.csv` | 12 | Krishn (then a planner) |
| Site and Building Code minimums | `data/hamilton/site_rules.csv` | 5 | Krishn / designer |
| Build-cost quartiles | `data/hamilton/build_costs.csv` | 2 | Krishn |
| CMHC rents | `data/hamilton/rents.csv` | 16 | Krishn |
| Financing programs and CMHC premiums | `financing_programs.csv`, `cmhc_refinance_premiums.csv` | 5 + 5 | Krishn |
| Permit checklist | `data/hamilton/permit_checklist.csv` | 20 | Krishn |

Also open:

1. Run the Gemini `adk eval` baseline on your laptop and record the score.
2. Read the City's open-data Acceptable Use Agreement (see `docs/data-licences.md`).
3. Confirm that zone R1a maps to 05-200 section 15.2.
4. Run the `bylaw-watch` Action once by hand and check its output.
5. Phase 3: test with 10 homeowners (fictional or own addresses until sign-off) and sign 3
   designer or builder partners.
6. Replace the placeholder wordmark and add a footer contact line when the brand is ready.
