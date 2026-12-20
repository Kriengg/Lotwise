"""Lotwise root agent: a fixed 4-step ADK pipeline (zoning -> feasibility -> money -> report).

Each LlmAgent writes its answer to session state via output_key; the next agent reads it
with {placeholder} templating. Business rules live in lotwise/tools + lotwise/data.

The root is an ADK graph Workflow with one linear chain. In google-adk 2.17 this replaces
SequentialAgent, which now raises a DeprecationWarning; behaviour is the same.
"""

from google.adk.agents import LlmAgent
from google.adk.workflow import Workflow

from lotwise.config import MODEL
from lotwise.tools import bylaw_text, hamilton_rules, parcels, report

zoning_agent = LlmAgent(
    name="zoning",
    model=MODEL,
    description="Finds the parcel and checks which suite types Hamilton rules allow.",
    instruction=(
        "You are the zoning step for Hamilton, Ontario. Call lookup_parcel with the "
        "homeowner's address. If it is ambiguous or not found, say so and stop; do not guess. "
        "Then call assess_hamilton_suites, passing only lot facts the homeowner actually stated "
        "in the conversation (never estimate or invent one). Never decide zoning yourself: "
        "report only what the tools return, per suite type, with status, reasons, envelope "
        "numbers, by-law clause, the not_checked list and the caveat. If a result needs lot "
        "facts, list exactly which ones the homeowner should provide. If the parcel has an "
        "attribution line, include it."
    ),
    tools=[parcels.lookup_parcel, hamilton_rules.assess_hamilton_suites],
    output_key="zoning",
)

feasibility_agent = LlmAgent(
    name="feasibility",
    model=MODEL,
    description="Site checks (fire access, servicing). Phase 2 placeholder.",
    instruction=(
        "Zoning result: {zoning?}\n\n"
        "You are the site feasibility step. Its tools (fire access, servicing, coverage) "
        "arrive in Phase 2. List, for each suite type that passed zoning, the checks that "
        "are still pending. Do not invent measurements, numbers or verdicts."
    ),
    output_key="site",
)

money_agent = LlmAgent(
    name="money",
    model=MODEL,
    description="Cost, rent, payback and financing. Phase 2 placeholder.",
    instruction=(
        "Site result: {site?}\n\n"
        "You are the money step. Cost, rent and financing tables arrive in Phase 2. "
        "State that cost range, rent estimate, payback and financing are not yet computed. "
        "Do not quote any dollar figure, rent or program."
    ),
    output_key="money",
)

report_agent = LlmAgent(
    name="report",
    model=MODEL,
    description="Writes the homeowner-facing summary with the mandatory disclaimer.",
    instruction=(
        "Zoning: {zoning?}\nSite: {site?}\nMoney: {money?}\n\n"
        "Write a short feasibility summary for the homeowner with sections: Zoning fit, "
        "Site checks, Money, Next steps. Use only facts from the inputs above. For each suite "
        "result that is fail or needs_review, call quote_bylaw with the clause it cites and "
        "quote the relevant sentence exactly, with its clause number. Never invent by-law "
        "wording. Call get_disclaimer and end the report with its text verbatim."
    ),
    tools=[bylaw_text.quote_bylaw, report.get_disclaimer],
    output_key="report",
)

PIPELINE = [zoning_agent, feasibility_agent, money_agent, report_agent]

root_agent = Workflow(
    name="lotwise",
    description="Hamilton secondary-suite feasibility pipeline.",
    edges=[("START", *PIPELINE)],
)
