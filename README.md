# Lotwise

Agentic feasibility check for Ontario secondary suites (basement, garden, laneway).
Pilot city: **Hamilton**. Built on Google Agent Development Kit (ADK) 2.17 and Gemini.

> **Information only.** Lotwise is not legal, planning, engineering or financial advice.
> Every report must be reviewed by a qualified professional and confirmed with the City.

**Status (Phase 1a):** the zoning step uses real By-law 05-200 s. 4.33 rules, each row
citing its clause and source, but no row has been signed off by a person yet
(`verified=false`), and parcels are still synthetic. Only By-law 05-200 is in scope.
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
| 1 | `zoning` | `lookup_parcel`, `assess_hamilton_suites` | `zoning` | Working, 05-200 s. 4.33 rules (unverified) |
| 2 | `feasibility` | none yet | `site` | Placeholder, lists pending checks |
| 3 | `money` | none yet | `money` | Placeholder, no figures |
| 4 | `report` | `get_disclaimer` | `report` | Working |

The root is an ADK `Workflow` with one linear chain (`START -> zoning -> feasibility -> money -> report`).
ADK 2.17 deprecates `SequentialAgent` in favour of `Workflow`; the behaviour is the same.
Gemini picks tools and writes prose; every rule and number comes from the tools.

## Repo layout

```
lotwise/                  # the ADK app; `adk web` lists it as "lotwise"
  agent.py                # root_agent (Workflow) and the 4 LlmAgents
  config.py               # env-driven settings (model, data dir)
  tools/hamilton_rules.py # lookup_parcel, assess_hamilton_suites
  tools/report.py         # fixed disclaimer
  data/hamilton/          # 05-200 rule tables, one cited clause per row
  data/synthetic/         # fake parcels for free-tier testing
  .env.example            # LOCAL settings template
  .env.prod.example       # PROD (Phase 4) settings, reference only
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

These are fictional. On the free Gemini tier, prompts may be used by Google to improve
its models, so never enter a real homeowner's address or personal data.

## Configuration

| Variable | LOCAL | PROD (Phase 4) |
| --- | --- | --- |
| `GOOGLE_GENAI_USE_VERTEXAI` | `FALSE` | not set |
| `GOOGLE_API_KEY` | your AI Studio key | not set (service account, ADC) |
| `GOOGLE_GENAI_USE_ENTERPRISE` | not set | `True` |
| `GOOGLE_CLOUD_PROJECT` / `_LOCATION` | not set | `lotwise-prod` / `northamerica-northeast2` |
| `LOTWISE_MODEL` | `gemini-3.8-flash` | same |
| `LOTWISE_DATA_DIR` | defaults to `lotwise/data` | mounted bucket path |

## Next (Phase 1)

1. Sign off each row of `data/hamilton/adu_rules.csv` against the by-law PDF.
2. Replace the synthetic parcel table with a Hamilton open-data parcel and zoning lookup.
3. Build a 20-address `adk eval` set.
