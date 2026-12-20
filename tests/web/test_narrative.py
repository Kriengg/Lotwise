"""The optional Gemini summary, run offline with a fake model."""

import asyncio
from typing import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.workflow import Workflow
from google.genai import types

from lotwise.web import narrative
from lotwise.web.report import ReportRequest


class FixedLlm(BaseLlm):
    model: str = "fixed"

    async def generate_content_async(self, llm_request, stream=False) -> AsyncGenerator[LlmResponse, None]:
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="Summary text.")]))


class BrokenLlm(BaseLlm):
    model: str = "broken"

    async def generate_content_async(self, llm_request, stream=False) -> AsyncGenerator[LlmResponse, None]:
        raise RuntimeError("quota")
        yield  # pragma: no cover


def _agent(llm):
    step = LlmAgent(name="report", model=llm, instruction="Write.", output_key="report")
    return Workflow(name="fake", edges=[("START", step)])


def test_message_has_address_and_only_stated_facts():
    msg = narrative.compose_message(ReportRequest(address="101 Example Crescent", has_lane=True, bedrooms="2"))
    assert msg.startswith("My address is 101 Example Crescent.")
    assert "Backs onto a public lane: yes" in msg
    assert "Bedrooms in the suite: 2" in msg
    assert "Lot area" not in msg


def test_summarize_returns_report_state():
    out = asyncio.run(narrative.summarize(ReportRequest(address="x"), agent=_agent(FixedLlm())))
    assert out == {"text": "Summary text."}


def test_summarize_never_raises():
    out = asyncio.run(narrative.summarize(ReportRequest(address="x"), agent=_agent(BrokenLlm())))
    assert "error" in out and "quota" in out["error"]


def test_enabled_needs_flag_and_real_key(monkeypatch):
    monkeypatch.setenv("LOTWISE_WEB_NARRATIVE", "1")
    monkeypatch.setenv("GOOGLE_API_KEY", "paste-your-ai-studio-key-here")
    assert not narrative.enabled()
    monkeypatch.setenv("GOOGLE_API_KEY", "AIza-test")
    assert narrative.enabled()
    monkeypatch.setenv("LOTWISE_WEB_NARRATIVE", "0")
    assert not narrative.enabled()
