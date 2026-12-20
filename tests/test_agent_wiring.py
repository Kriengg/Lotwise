"""Checks the pipeline shape and state hand-off without calling Gemini."""

import asyncio
from typing import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.adk.workflow import Workflow
from google.genai import types

from lotwise import agent, root_agent


def test_root_is_workflow_with_four_steps_in_order():
    assert isinstance(root_agent, Workflow)
    assert [a.name for a in agent.PIPELINE] == ["zoning", "feasibility", "money", "report"]
    assert all(isinstance(a, LlmAgent) for a in agent.PIPELINE)


def test_each_step_hands_off_via_output_key():
    assert [a.output_key for a in agent.PIPELINE] == ["zoning", "site", "money", "report"]


def test_zoning_step_uses_deterministic_tools():
    names = {getattr(t, "__name__", str(t)) for t in agent.zoning_agent.tools}
    assert names == {"lookup_parcel", "assess_hamilton_suites"}


def test_feasibility_and_money_steps_use_deterministic_tools():
    assert {t.__name__ for t in agent.feasibility_agent.tools} == {"check_site_feasibility"}
    assert {t.__name__ for t in agent.money_agent.tools} == {
        "estimate_suite_economics", "list_financing_options",
    }


class EchoLlm(BaseLlm):
    """Offline stand-in for Gemini: replies with the first line of its instruction."""

    model: str = "echo"

    async def generate_content_async(self, llm_request, stream=False) -> AsyncGenerator[LlmResponse, None]:
        first_line = str(llm_request.config.system_instruction).splitlines()[0]
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=f"[{first_line}]")]))


def test_state_flows_through_pipeline_offline():
    fake = EchoLlm()
    steps = [a.model_copy(update={"model": fake, "tools": []}) for a in agent.PIPELINE]
    wf = Workflow(name="lotwise_offline", edges=[("START", *steps)])

    async def run() -> dict:
        runner = InMemoryRunner(agent=wf, app_name="t")
        session = await runner.session_service.create_session(app_name="t", user_id="u")
        msg = types.Content(role="user", parts=[types.Part(text="101 Example Crescent")])
        async for _ in runner.run_async(user_id="u", session_id=session.id, new_message=msg):
            pass
        session = await runner.session_service.get_session(app_name="t", user_id="u", session_id=session.id)
        return session.state

    state = asyncio.run(run())
    assert set(state) >= {"zoning", "site", "money", "report"}
    # feasibility's instruction starts with "Zoning result: {zoning?}", so zoning's output reached it.
    assert state["zoning"] in state["site"]
    assert state["site"] in state["money"]


class ScriptedLlm(BaseLlm):
    """Offline stand-in that calls the zoning tools in order, then summarises."""

    model: str = "scripted"

    async def generate_content_async(self, llm_request, stream=False) -> AsyncGenerator[LlmResponse, None]:
        responses = [
            p.function_response
            for c in llm_request.contents
            for p in (c.parts or [])
            if p.function_response
        ]
        if not responses:
            call = types.FunctionCall(name="lookup_parcel", args={"address": "101 Example Crescent"})
        elif len(responses) == 1:
            call = types.FunctionCall(name="assess_hamilton_suites", args={})
        else:
            yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="done")]))
            return
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(function_call=call)]))


def test_zoning_tools_share_parcel_through_session_state():
    step = agent.zoning_agent.model_copy(update={"model": ScriptedLlm()})
    wf = Workflow(name="zoning_only", edges=[("START", step)])

    async def run() -> dict:
        runner = InMemoryRunner(agent=wf, app_name="t")
        session = await runner.session_service.create_session(app_name="t", user_id="u")
        msg = types.Content(role="user", parts=[types.Part(text="101 Example Crescent")])
        async for _ in runner.run_async(user_id="u", session_id=session.id, new_message=msg):
            pass
        session = await runner.session_service.get_session(app_name="t", user_id="u", session_id=session.id)
        return session.state

    state = asyncio.run(run())
    assert state["parcel"]["parcel_id"] == "SYN-0001"
    assert {r["status"] for r in state["assessment"]["results"]} == {"pass"}
