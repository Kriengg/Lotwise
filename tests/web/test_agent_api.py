"""Agent-facing endpoints: A2A v1.0 card + bindings, MCP (both spec generations), llms.txt.
Offline: synthetic parcels, no Gemini. Verdicts must match the deterministic report."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from lotwise.web import agent_api
from lotwise.web import app as webapp
from lotwise.web.report import ReportRequest, build_report

A2A = {"Content-Type": "application/json", "A2A-Version": "1.0"}
MCP = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
NEW_MCP_META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {}}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LOTWISE_PARCEL_SOURCE", "synthetic")
    monkeypatch.setenv("LOTWISE_PUBLIC_URL", "https://lotwise.example.run.app/")
    monkeypatch.delenv("LOTWISE_ENV", raising=False)
    with TestClient(webapp.create_app()) as c:  # context manager runs the MCP lifespan
        yield c


def _verdicts(report: dict) -> dict:
    return {s["suite_type"]: s["zoning"]["status"] for s in report["suites"]}


def test_agent_card_is_a2a_v1(client):
    r = client.get("/.well-known/agent-card.json")
    assert r.status_code == 200
    card = r.json()
    assert card["name"] == "Lotwise" and "url" not in card  # v1.0: url lives in interfaces
    ifaces = {i["protocolBinding"]: i for i in card["supportedInterfaces"]}
    assert ifaces["JSONRPC"]["url"] == "https://lotwise.example.run.app/a2a/jsonrpc"
    assert ifaces["HTTP+JSON"]["url"] == "https://lotwise.example.run.app/a2a/rest"
    assert all(i["protocolVersion"] == "1.0" for i in ifaces.values())
    assert card["skills"][0]["id"] == "assess_suite_feasibility"
    assert "not legal" in card["description"]


def test_a2a_jsonrpc_data_part_matches_deterministic_report(client):
    body = {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": {
        "role": "ROLE_USER", "messageId": "m1",
        "parts": [{"data": {"address": "22 Placeholder Avenue", "bedrooms": "2"}}]}}}
    r = client.post("/a2a/jsonrpc", headers=A2A, json=body)
    assert r.status_code == 200, r.text
    parts = r.json()["result"]["message"]["parts"]
    text, data = parts[0]["text"], parts[1]["data"]
    expected = build_report(ReportRequest(address="22 Placeholder Avenue", bedrooms="2"))
    assert _verdicts(data) == _verdicts(expected) == {"internal": "pass", "detached": "fail"}
    assert data["test_mode"] is True and "TEST MODE" in text
    assert "not legal, planning, engineering" in data["disclaimer"]


def test_a2a_rest_text_part_is_the_address(client):
    body = {"message": {"role": "ROLE_USER", "messageId": "m2",
                        "parts": [{"text": "101 Example Crescent"}]}}
    r = client.post("/a2a/rest/message:send", headers=A2A, json=body)
    assert r.status_code == 200, r.text
    data = r.json()["message"]["parts"][1]["data"]
    assert data["status"] == "ok" and data["address"] == "101 Example Crescent, Hamilton"


def test_a2a_bad_input_returns_field_errors_not_a_crash(client):
    body = {"message": {"role": "ROLE_USER", "messageId": "m3",
                        "parts": [{"data": {"address": "101 Example Crescent",
                                            "lot_area_m2": "lots", "favourite_colour": "red"}}]}}
    data = client.post("/a2a/rest/message:send", headers=A2A, json=body).json()
    data = data["message"]["parts"][1]["data"]
    assert data["status"] == "invalid_input"
    assert set(data["errors"]) == {"lot_area_m2", "favourite_colour"}


def _mcp(client, method, params, meta=None, headers=None):
    if meta:
        params = {**params, "_meta": meta}
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    r = client.post("/mcp", headers={**MCP, **(headers or {})}, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_mcp_tools_list_on_stateless_2026_spec(client):
    out = _mcp(client, "tools/list", {}, meta=NEW_MCP_META,
               headers={"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/list"})
    names = {t["name"] for t in out["result"]["tools"]}
    assert names == {"assess_suite_feasibility", "list_test_addresses", "quote_bylaw"}
    tool = next(t for t in out["result"]["tools"] if t["name"] == "assess_suite_feasibility")
    assert tool["annotations"]["readOnlyHint"] is True
    assert set(tool["inputSchema"]["properties"]) == set(agent_api.FIELD_DOCS)
    assert tool["inputSchema"]["required"] == ["address"]


def test_mcp_call_with_legacy_initialize_flow(client):
    init = _mcp(client, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                       "clientInfo": {"name": "pytest", "version": "1"}})
    assert init["result"]["serverInfo"]["name"] == "lotwise"
    out = _mcp(client, "tools/call", {"name": "assess_suite_feasibility",
                                      "arguments": {"address": "22 Placeholder Avenue"}},
               headers={"MCP-Protocol-Version": "2025-11-25"})
    data = out["result"]["structuredContent"]
    assert _verdicts(data) == {"internal": "pass", "detached": "fail"}


def test_mcp_in_process_client_quotes_bylaw():
    from mcp import Client

    async def go():
        async with Client(agent_api.build_mcp_server()) as c:
            addrs = await c.call_tool("list_test_addresses", {})
            quote = await c.call_tool("quote_bylaw", {"clause": "4.33.1 a)"})
            return addrs.structured_content, quote.structured_content

    addrs, quote = asyncio.run(go())
    assert "101 Example Crescent, Hamilton" in addrs["addresses"]
    assert json.dumps(quote)  # serialisable; text comes from the stored City PDF extract


def test_llms_txt_and_footer_link(client):
    t = client.get("/llms.txt").text
    assert "https://lotwise.example.run.app/mcp/" in t
    assert "/.well-known/agent-card.json" in t and "101 Example Crescent" in t
    assert 'href="/llms.txt"' in client.get("/").text


def test_prod_mode_drops_test_note(client, monkeypatch):
    monkeypatch.setenv("LOTWISE_ENV", "prod")
    assert agent_api.assess({"address": "101 Example Crescent"})["test_mode"] is False
    assert "TEST MODE" not in client.get("/llms.txt").text
