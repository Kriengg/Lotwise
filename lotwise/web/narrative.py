"""Optional plain-language summary written by the ADK agent pipeline (Gemini).

Off by default. Turn it on with LOTWISE_WEB_NARRATIVE=1 and a key in lotwise/.env. The
deterministic report is always the source of truth; this only adds the report agent's prose.
On the free Gemini tier, prompts may be used to improve Google's models, so the form says so
whenever this is on.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Optional

from lotwise.web.report import FACT_LABELS, ReportRequest

TIMEOUT_S = float(os.getenv("LOTWISE_WEB_NARRATIVE_TIMEOUT_S", "180"))
EXTRA_LABELS = {
    "municipal_water_sewer": "On City water and sewer",
    "path_to_suite_entrance_m": "Walking distance from street to garden suite door (m)",
    "suite_location": "In-house suite location",
    "basement_ceiling_height_m": "Basement ceiling height (m)",
    "basement_clear_under_beams_m": "Clearance under beams or ducts (m)",
    "egress_window_area_m2": "Smallest bedroom window openable area (m2)",
    "egress_window_min_dimension_m": "That window's narrowest openable side (m)",
    "bedrooms": "Bedrooms in the suite",
    "planned_gfa_m2": "Planned garden suite floor area (m2)",
    "owner_occupied": "Owner or relative lives in one unit rent-free",
}


def enabled() -> bool:
    key = os.getenv("GOOGLE_API_KEY", "")
    return os.getenv("LOTWISE_WEB_NARRATIVE") == "1" and bool(key) and not key.startswith("paste-")


def compose_message(req: ReportRequest) -> str:
    """The homeowner's turn as the agents expect it: the address, then only stated facts."""
    labels = {**FACT_LABELS, **EXTRA_LABELS}
    lines = [f"My address is {req.address.strip()}."]
    facts = {k: v for k, v in req.stated().items() if k != "address"}
    if facts:
        lines.append("Facts I can confirm:")
        for k, v in facts.items():
            shown = "yes" if v is True else "no" if v is False else v
            lines.append(f"- {labels.get(k, k)}: {shown}")
    lines.append("Can I add a secondary suite, and is it worth it?")
    return "\n".join(lines)


async def _run(agent: Any, message: str) -> str:
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    runner = InMemoryRunner(agent=agent, app_name="lotwise_web")
    session = await runner.session_service.create_session(app_name="lotwise_web", user_id="web")
    msg = types.Content(role="user", parts=[types.Part(text=message)])
    async for _ in runner.run_async(user_id="web", session_id=session.id, new_message=msg):
        pass
    session = await runner.session_service.get_session(
        app_name="lotwise_web", user_id="web", session_id=session.id)
    return str(session.state.get("report") or "").strip()


async def summarize(req: ReportRequest, agent: Optional[Any] = None) -> dict:
    """Run the 4-agent pipeline and return {"text": ...} or {"error": ...}. Never raises."""
    if agent is None:
        from lotwise.agent import root_agent as agent  # imported late: needs the model config
    try:
        text = await asyncio.wait_for(_run(agent, compose_message(req)), timeout=TIMEOUT_S)
    except asyncio.TimeoutError:
        return {"error": f"The AI summary took longer than {TIMEOUT_S:g} seconds and was skipped."}
    except Exception as err:  # noqa: BLE001 - shown to the tester, report still renders
        return {"error": f"The AI summary failed ({type(err).__name__}: {err})."}
    return {"text": text} if text else {"error": "The AI summary came back empty."}
