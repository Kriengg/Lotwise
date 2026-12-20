"""Agent-facing endpoints: other AI agents discover and call Lotwise over open protocols.

Two doors to the same deterministic report the homeowner web form builds (no LLM in the path):

* MCP (Model Context Protocol), Streamable HTTP at ``/mcp``. Stateless and JSON-only, so any
  Cloud Run instance can answer any request. Tools: ``assess_suite_feasibility``,
  ``list_test_addresses``, ``quote_bylaw``.
* A2A (Agent2Agent protocol v1.0). Agent card at ``/.well-known/agent-card.json``, JSON-RPC
  binding at ``/a2a/jsonrpc`` and HTTP+JSON binding at ``/a2a/rest``. Send a data part with the
  same fields as the MCP tool, or a text part whose text is the address.

Plus ``/llms.txt``: a plain-language map of these endpoints for crawlers and agents.

Every verdict, number and citation comes from ``lotwise.web.report.build_report``. Inputs are
validated by the same ``parse_form`` the HTML form uses. Nothing a caller sends is stored or logged.
"""

from __future__ import annotations

import contextlib
import json
import os
from typing import Any, Optional

from lotwise.config import parcel_source
from lotwise.tools.bylaw_text import quote_bylaw as _quote_bylaw
from lotwise.tools._data import read_csv
from lotwise.web.report import ReportRequest, build_report

AGENT_NAME = "Lotwise"
AGENT_VERSION = "0.1.0"
AGENT_DESCRIPTION = (
    "Checks whether a Hamilton, Ontario residential lot can add a secondary suite (basement, "
    "garden or laneway) under Zoning By-law 05-200 s. 4.33, then estimates build cost, rent, "
    "payback, financing programs and the permit checklist. Verdicts come from deterministic "
    "rule tables, not an LLM. Information only, not legal, planning or engineering advice; "
    "a qualified professional and the City must confirm every result."
)
TEST_MODE_NOTE = (
    "TEST MODE: data rows are not yet signed off by a person and the deployment answers only "
    "for fictional test parcels. Do not use the result for a real decision."
)

# JSON field -> (JSON-schema type, description). Mirrors ReportRequest; validation is parse_form's.
FIELD_DOCS: dict[str, tuple[str, str]] = {
    "address": ("string", "Street address in Hamilton, Ontario. Required."),
    "dwelling_type": ("string", "single_detached | semi_detached | townhouse | duplex | triplex"),
    "existing_units": ("integer", "Dwelling units on the lot today (1-10)."),
    "lot_area_m2": ("number", "Lot area in square metres."),
    "lot_width_m": ("number", "Lot frontage in metres."),
    "principal_gfa_m2": ("number", "House gross floor area, all storeys, m2."),
    "principal_ground_floor_m2": ("number", "House ground-floor footprint, m2."),
    "existing_coverage_m2": ("number", "Footprint of all buildings on the lot today, m2."),
    "rear_yard_depth_m": ("number", "Rear yard depth, metres."),
    "min_side_yard_m": ("number", "Narrower side yard, metres."),
    "has_lane": ("boolean", "Lot backs onto a public lane."),
    "municipal_water_sewer": ("boolean", "On City water and sewer."),
    "path_to_suite_entrance_m": ("number", "Walking distance from street to garden-suite door, m."),
    "suite_location": ("string", "basement | above_grade (in-house suite)"),
    "basement_ceiling_height_m": ("number", "Basement ceiling height, m."),
    "basement_clear_under_beams_m": ("number", "Clearance under beams or ducts, m."),
    "egress_window_area_m2": ("number", "Smallest bedroom window openable area, m2."),
    "egress_window_min_dimension_m": ("number", "That window's narrowest openable side, m."),
    "bedrooms": ("string", "studio | 1 | 2 | 3"),
    "planned_gfa_m2": ("number", "Planned garden-suite floor area, m2."),
    "owner_occupied": ("boolean", "Owner or a relative lives in one unit."),
}


def public_base_url() -> str:
    """Absolute base URL for the agent card. Set LOTWISE_PUBLIC_URL on Cloud Run."""
    return os.getenv("LOTWISE_PUBLIC_URL", "http://127.0.0.1:8080").rstrip("/")


def _is_test_mode() -> bool:
    return os.getenv("LOTWISE_ENV", "local").lower() != "prod"


def _as_form(args: dict[str, Any]) -> dict[str, str]:
    """JSON values -> the strings the HTML form would post, so parse_form validates both doors."""
    form: dict[str, str] = {}
    for key, value in (args or {}).items():
        if key not in FIELD_DOCS or value is None:
            continue
        if isinstance(value, bool):
            form[key] = "yes" if value else "no"
        elif isinstance(value, float) and value.is_integer() and key == "existing_units":
            form[key] = str(int(value))
        else:
            form[key] = str(value)
    return form


def assess(args: dict[str, Any]) -> dict[str, Any]:
    """Validate the caller's facts and build the full deterministic report.

    Returns the report dict (``status`` "ok"), or ``status`` "invalid_input" with per-field
    errors, or the lookup result (``status`` "not_found" / "ambiguous") with candidates.
    """
    from lotwise.web.app import parse_form  # local import: app imports this module

    unknown = sorted(set(args or {}) - set(FIELD_DOCS))
    req, errors = parse_form(_as_form(args))
    if unknown:
        errors.update({k: "Unknown field." for k in unknown})
    if errors:
        return {"status": "invalid_input", "errors": errors, "fields": list(FIELD_DOCS)}
    result = build_report(req)
    result["test_mode"] = _is_test_mode()
    if result["test_mode"]:
        result["test_mode_note"] = TEST_MODE_NOTE
    return result


def summarize(result: dict[str, Any]) -> str:
    """One short plain-text summary of a report for chat-style callers."""
    if result.get("status") == "invalid_input":
        return "Invalid input: " + "; ".join(f"{k}: {v}" for k, v in result["errors"].items())
    if result.get("status") != "ok":
        msg = result.get("message") or f"Lookup status: {result.get('status')}"
        cands = result.get("candidates") or []
        return msg + (" Candidates: " + "; ".join(map(str, cands)) if cands else "")
    lines = [f"{result['address']} ({result['parcel']['zone']}, By-law {result['parcel']['bylaw']})"]
    for s in result["suites"]:
        lines.append(f"- {s['name']}: zoning {s['zoning']['status']}. {s['headline']['text']}.")
    if result.get("test_mode"):
        lines.append(TEST_MODE_NOTE)
    lines.append(result["disclaimer"])
    return "\n".join(lines)


def test_addresses() -> list[str]:
    if parcel_source() != "synthetic":
        return []
    return [r["address"] for r in read_csv("synthetic", "parcels.csv")]


# --------------------------------------------------------------------------------------- MCP

def build_mcp_server():
    """MCP server (official Python SDK, mcp 2.x). Tools are thin wrappers over assess()."""
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    server = MCPServer(
        name="lotwise",
        title="Lotwise secondary-suite feasibility (Hamilton, Ontario)",
        description=AGENT_DESCRIPTION,
        instructions=(
            "Call list_test_addresses first while the deployment is in test mode. Then call "
            "assess_suite_feasibility with an address and any lot facts you know; fields you "
            "omit come back as missing_facts to ask the homeowner. Quote by-law text only via "
            "quote_bylaw. Always pass on the disclaimer."
        ),
        website_url=public_base_url(),
        version=AGENT_VERSION,
    )
    read_only = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

    @server.tool(annotations=read_only, structured_output=True)
    def assess_suite_feasibility(
        address: str,
        dwelling_type: Optional[str] = None,
        existing_units: Optional[int] = None,
        lot_area_m2: Optional[float] = None,
        lot_width_m: Optional[float] = None,
        principal_gfa_m2: Optional[float] = None,
        principal_ground_floor_m2: Optional[float] = None,
        existing_coverage_m2: Optional[float] = None,
        rear_yard_depth_m: Optional[float] = None,
        min_side_yard_m: Optional[float] = None,
        has_lane: Optional[bool] = None,
        municipal_water_sewer: Optional[bool] = None,
        path_to_suite_entrance_m: Optional[float] = None,
        suite_location: Optional[str] = None,
        basement_ceiling_height_m: Optional[float] = None,
        basement_clear_under_beams_m: Optional[float] = None,
        egress_window_area_m2: Optional[float] = None,
        egress_window_min_dimension_m: Optional[float] = None,
        bedrooms: Optional[str] = None,
        planned_gfa_m2: Optional[float] = None,
        owner_occupied: Optional[bool] = None,
    ) -> dict:
        """Can this Hamilton, Ontario lot add a secondary suite, and is it worth it?

        Returns, for a basement/in-house suite and a garden/laneway suite: zoning verdict
        (pass, fail, needs_input, needs_review) with the By-law 05-200 clause, site checks,
        build-cost range, rent estimate, payback, financing programs, permit checklist,
        numbered sources and a disclaimer. Pass/fail is computed by deterministic rules.
        Units: metres and square metres. Omitted facts are reported as missing_facts.
        """
        return assess({k: v for k, v in locals().items() if v is not None})

    @server.tool(annotations=read_only, structured_output=True)
    def list_test_addresses() -> dict:
        """Fictional test parcels this deployment can answer for (test mode)."""
        return {"parcel_source": parcel_source(), "addresses": test_addresses(),
                "test_mode": _is_test_mode()}

    @server.tool(annotations=read_only, structured_output=True)
    def quote_bylaw(clause: str) -> dict:
        """Exact text of a Hamilton By-law 05-200 s. 4.33 clause, e.g. "4.33.1 a)"."""
        return _quote_bylaw(clause)

    return server


def mcp_asgi_app(server):
    """Stateless, JSON-response Streamable HTTP app. Mount it at /mcp."""
    from mcp.server.transport_security import TransportSecuritySettings

    return server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        # Public read-only service behind Cloud Run's own host routing; no cookies or auth to
        # protect, so DNS-rebinding host checks (which default to localhost only) are off.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


# --------------------------------------------------------------------------------------- A2A

def build_agent_card():
    from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentProvider, AgentSkill

    base = public_base_url()
    return AgentCard(
        name=AGENT_NAME,
        description=AGENT_DESCRIPTION,
        version=AGENT_VERSION,
        provider=AgentProvider(organization="Lotwise", url=base),
        documentation_url=f"{base}/llms.txt",
        supported_interfaces=[
            AgentInterface(protocol_binding="JSONRPC", protocol_version="1.0",
                           url=f"{base}/a2a/jsonrpc"),
            AgentInterface(protocol_binding="HTTP+JSON", protocol_version="1.0",
                           url=f"{base}/a2a/rest"),
        ],
        capabilities=AgentCapabilities(streaming=False, push_notifications=False),
        default_input_modes=["application/json", "text/plain"],
        default_output_modes=["application/json", "text/plain"],
        skills=[AgentSkill(
            id="assess_suite_feasibility",
            name="Secondary-suite feasibility report",
            description=(
                "Zoning verdict, site checks, cost, rent, payback, financing and permit "
                "checklist for adding a basement, garden or laneway suite to a Hamilton, "
                "Ontario lot. Send a data part with fields: " + ", ".join(FIELD_DOCS)
                + ". Or send a text part that is just the address."
            ),
            tags=["housing", "zoning", "secondary suite", "ADU", "Hamilton", "Ontario"],
            examples=["101 Example Crescent, Hamilton",
                      json.dumps({"address": "101 Example Crescent", "bedrooms": "2"})],
            input_modes=["application/json", "text/plain"],
            output_modes=["application/json", "text/plain"],
        )],
    )


def _a2a_args(context) -> dict[str, Any]:
    """A2A message -> assess() args: first data part wins, else the text is the address."""
    from google.protobuf.json_format import MessageToDict
    from a2a.helpers import get_message_text

    msg = context.message
    for part in getattr(msg, "parts", []):
        if part.HasField("data"):
            data = MessageToDict(part.data)
            return data if isinstance(data, dict) else {}
    text = get_message_text(msg).strip() if msg else ""
    return {"address": text.splitlines()[0][:200]} if text else {}


class LotwiseExecutor:
    """A2A executor: one deterministic report per message, returned as a single Message."""

    async def execute(self, context, event_queue) -> None:
        from google.protobuf.struct_pb2 import Value
        from google.protobuf.json_format import ParseDict
        from a2a.types import Message, Part, Role

        result = assess(_a2a_args(context))
        data = ParseDict(json.loads(json.dumps(result, default=str)), Value())
        await event_queue.enqueue_event(Message(
            role=Role.ROLE_AGENT,
            message_id=os.urandom(8).hex(),
            context_id=context.context_id or "",
            parts=[Part(text=summarize(result)), Part(data=data, media_type="application/json")],
        ))

    async def cancel(self, context, event_queue) -> None:  # nothing long-running to cancel
        return None


def add_a2a_routes(app) -> None:
    from a2a.server.agent_execution import AgentExecutor
    from a2a.server.request_handlers import DefaultRequestHandler
    from a2a.server.routes import (create_agent_card_routes, create_jsonrpc_routes,
                                   create_rest_routes)
    from a2a.server.tasks import InMemoryTaskStore

    AgentExecutor.register(LotwiseExecutor)
    card = build_agent_card()
    handler = DefaultRequestHandler(agent_executor=LotwiseExecutor(),
                                    task_store=InMemoryTaskStore(), agent_card=card)
    from starlette.routing import Mount

    routes = (create_agent_card_routes(card, cache_control="public, max-age=300")
              + create_jsonrpc_routes(handler, rpc_url="/a2a/jsonrpc")
              + create_rest_routes(handler, path_prefix="/a2a/rest"))
    # The REST helper also adds a catch-all "/{tenant}" mount for multi-tenant servers. Lotwise
    # has no tenants, and that mount would swallow /mcp/ and other paths, so leave it out.
    app.router.routes.extend(r for r in routes if not isinstance(r, Mount))


# ----------------------------------------------------------------------------------- llms.txt

def llms_txt() -> str:
    base = public_base_url()
    fields = "\n".join(f"  - `{k}` ({t}): {d}" for k, (t, d) in FIELD_DOCS.items())
    tests = "\n".join(f"  - {a}" for a in test_addresses()) or "  - (live City data)"
    mode = f"\n> {TEST_MODE_NOTE}\n" if _is_test_mode() else ""
    return f"""# Lotwise

> {AGENT_DESCRIPTION}
{mode}
## For people
- [Web form]({base}/): enter an address, get the report as HTML or a branded PDF.

## For agents
- MCP (Streamable HTTP, stateless, JSON): `{base}/mcp/`
  Tools: `assess_suite_feasibility`, `list_test_addresses`, `quote_bylaw`.
- A2A v1.0 agent card: `{base}/.well-known/agent-card.json`
  JSON-RPC: `{base}/a2a/jsonrpc` (method `SendMessage`, header `A2A-Version: 1.0`)
  HTTP+JSON: `{base}/a2a/rest/message:send`

## Input fields (all optional except address; metres and square metres)
{fields}

## Test addresses
{tests}

## Example (A2A JSON-RPC)
```
curl -s {base}/a2a/jsonrpc -H "Content-Type: application/json" -H "A2A-Version: 1.0" -d '{{"jsonrpc":"2.0","id":1,"method":"SendMessage","params":{{"message":{{"role":"ROLE_USER","messageId":"m1","parts":[{{"data":{{"address":"101 Example Crescent","bedrooms":"2"}}}}]}}}}}}'
```

## Rules
- Verdicts are computed from City of Hamilton By-law 05-200 rule tables, not by a language model.
- Information only. Not legal, planning, engineering or financial advice. A qualified
  professional and the City must confirm every result.
- Contains information licensed under the Open Government Licence - Hamilton.
"""


@contextlib.asynccontextmanager
async def mcp_lifespan(server):
    async with server.session_manager.run():
        yield
