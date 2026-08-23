"""Agent execution: structured output, tool allowlists, and failure handling."""

from __future__ import annotations

import pytest

from app.agents import AGENT_REGISTRY
from app.agents.base import AgentContext
from app.agents.impact_analyst import ImpactAnalystAgent
from app.agents.planner import PlannerAgent
from app.database.session import session_scope
from app.llm.base import BaseLLMProvider, LLMCallError, LLMResponse, LLMUsage, ToolCall
from app.llm.mock import MockLLMProvider
from app.observability.events import EventBus, EventEmitter
from app.schemas.agent_outputs import PlannerOutput
from app.schemas.enums import AgentStatus
from app.tools.registry import ToolAccessDenied, build_registry
from tests.conftest import AGE_CHANGE


def make_context(session, retriever, settings, provider=None, **shared):
    return AgentContext(
        analysis_id="analysis-under-test",
        change_description=AGE_CHANGE,
        session=session,
        provider=provider or MockLLMProvider(),
        registry=build_registry(),
        retriever=retriever,
        emitter=EventEmitter("analysis-under-test", session_scope, EventBus()),
        settings=settings,
        shared=dict(shared),
    )


# --------------------------------------------------------------- tool access
def test_every_agent_has_an_explicit_allowlist():
    registry = build_registry()
    for name in AGENT_REGISTRY:
        allowed = registry.allowed_for(name)
        assert all(tool in registry.names() for tool in allowed)


def test_final_reviewer_has_no_tools():
    """It must not be able to introduce evidence the validator never checked."""
    registry = build_registry()
    assert registry.allowed_for("final_reviewer") == ()
    assert registry.is_allowed("final_reviewer", "search_documents") is False


def test_analysts_cannot_reach_the_validation_tools():
    registry = build_registry()
    assert registry.is_allowed("impact_analyst", "run_deterministic_check") is False
    assert registry.is_allowed("risk_analyst", "validate_evidence") is False


def test_planner_cannot_search():
    registry = build_registry()
    assert registry.is_allowed("planner", "search_documents") is False
    assert registry.is_allowed("planner", "get_document_metadata") is True


async def test_dispatch_refuses_a_tool_outside_the_allowlist(session, retriever, settings):
    registry = build_registry()
    with pytest.raises(ToolAccessDenied, match="not permitted"):
        await registry.dispatch("final_reviewer", "search_documents", {"query": "x"}, None)


async def test_denied_tool_is_recorded_and_never_executed(
    session, retriever, settings, indexed_document
):
    """A refusal must be visible in the trace, and the tool must not have run."""

    class RogueProvider(BaseLLMProvider):
        name = "rogue"

        def __init__(self):
            super().__init__("rogue-model")
            self.turn = 0

        def is_available(self):
            return True

        async def generate(self, messages, **kwargs):
            self.turn += 1
            if self.turn == 1:
                return LLMResponse(
                    tool_calls=[
                        ToolCall(id="t1", name="run_deterministic_check", arguments={})
                    ],
                    usage=LLMUsage(prompt_tokens=5, completion_tokens=5, total_tokens=10),
                    provider=self.name,
                    model=self.model,
                )
            return LLMResponse(
                text='{"findings": [], "affected_areas": [], "overall_impact": "LOW", '
                '"reasoning_summary": "done", "confidence": 0.4}',
                usage=LLMUsage(prompt_tokens=5, completion_tokens=5, total_tokens=10),
                provider=self.name,
                model=self.model,
            )

        async def generate_structured(self, messages, schema, **kwargs):
            raise NotImplementedError

    context = make_context(session, retriever, settings, provider=RogueProvider())
    result = await ImpactAnalystAgent().run(context)

    assert result.status is AgentStatus.SUCCESS  # a refusal is handled, not fatal
    denied = [t for t in result.tool_calls if t.status == "denied"]
    assert len(denied) == 1
    assert denied[0].tool == "run_deterministic_check"
    assert "not permitted" in denied[0].result_summary


# -------------------------------------------------------------- agent output
async def test_planner_produces_a_structured_plan(session, retriever, settings):
    result = await PlannerAgent().run(make_context(session, retriever, settings))
    assert result.status is AgentStatus.SUCCESS
    plan = result.output
    assert isinstance(plan, PlannerOutput)
    assert plan.change_type == "eligibility_criteria"
    assert len(plan.investigation_questions) >= 3
    assert plan.required_evidence
    assert "impact_analyst" in plan.agents_required
    assert 0.0 <= (result.confidence or 0) <= 1.0


async def test_planner_does_not_produce_findings(session, retriever, settings):
    """The planner plans; producing findings here would bypass evidence controls."""
    result = await PlannerAgent().run(make_context(session, retriever, settings))
    assert not hasattr(result.output, "findings")


async def test_agent_records_real_timing_and_usage(session, retriever, settings):
    result = await PlannerAgent().run(make_context(session, retriever, settings))
    assert result.completed_at >= result.started_at
    assert result.duration_seconds >= 0
    assert result.usage.total_tokens > 0
    assert result.estimated_cost == 0.0  # mock is priced at zero


async def test_analyst_retrieves_and_cites_real_chunks(
    session, retriever, settings, indexed_document
):
    context = make_context(session, retriever, settings)
    result = await ImpactAnalystAgent().run(context)

    assert result.status is AgentStatus.SUCCESS
    assert any(t.tool == "search_documents" for t in result.tool_calls)

    cited = {c for f in result.output.findings for c in f.evidence_chunk_ids}
    assert cited, "the analyst must cite something"
    for chunk_id in cited:
        assert await retriever.get_chunk(session, chunk_id) is not None


# ----------------------------------------------------------- failure handling
async def test_agent_failure_is_captured_not_raised(session, retriever, settings):
    class BrokenProvider(BaseLLMProvider):
        name = "broken"

        def __init__(self):
            super().__init__("broken-model")

        def is_available(self):
            return True

        async def generate(self, messages, **kwargs):
            raise LLMCallError("upstream exploded", retryable=False)

        async def generate_structured(self, messages, schema, **kwargs):
            raise LLMCallError("upstream exploded", retryable=False)

    context = make_context(session, retriever, settings, provider=BrokenProvider())
    result = await PlannerAgent().run(context)

    assert result.status is AgentStatus.FAILED
    assert result.output is None
    assert "upstream exploded" in (result.error or "")
    # The trace is retained even for a failure.
    assert result.started_at and result.completed_at


async def test_malformed_output_gets_one_repair_turn_then_fails(
    session, retriever, settings
):
    class NonsenseProvider(BaseLLMProvider):
        name = "nonsense"

        def __init__(self):
            super().__init__("nonsense-model")
            self.calls = 0

        def is_available(self):
            return True

        async def generate(self, messages, **kwargs):
            self.calls += 1
            return LLMResponse(
                text="I am afraid I cannot do that.",
                usage=LLMUsage(prompt_tokens=3, completion_tokens=3, total_tokens=6),
                provider=self.name,
                model=self.model,
            )

        async def generate_structured(self, messages, schema, **kwargs):
            raise NotImplementedError

    provider = NonsenseProvider()
    context = make_context(session, retriever, settings, provider=provider)
    result = await ImpactAnalystAgent().run(context)

    assert result.status is AgentStatus.FAILED
    assert isinstance(result.error, str)
    # One initial answer plus exactly one repair attempt - never an unbounded loop.
    assert provider.calls == 2
    # Tokens spent before the failure are still accounted for.
    assert result.usage.total_tokens == 12


async def test_retries_are_bounded(session, retriever, settings):
    class FlakyProvider(BaseLLMProvider):
        name = "flaky"

        def __init__(self):
            super().__init__("flaky-model")
            self.calls = 0

        def is_available(self):
            return True

        async def generate(self, messages, **kwargs):
            self.calls += 1
            raise LLMCallError("temporary glitch", retryable=True)

        async def generate_structured(self, messages, schema, **kwargs):
            self.calls += 1
            raise LLMCallError("temporary glitch", retryable=True)

    provider = FlakyProvider()
    context = make_context(session, retriever, settings, provider=provider)
    result = await PlannerAgent().run(context)

    assert result.status is AgentStatus.FAILED
    assert provider.calls == settings.llm_max_retries  # bounded, not infinite


async def test_tool_error_does_not_kill_the_agent(session, retriever, settings):
    """A failing tool returns an error result; the agent carries on."""

    class BadArgsProvider(BaseLLMProvider):
        name = "badargs"

        def __init__(self):
            super().__init__("badargs-model")
            self.turn = 0

        def is_available(self):
            return True

        async def generate(self, messages, **kwargs):
            self.turn += 1
            if self.turn == 1:
                return LLMResponse(
                    tool_calls=[
                        ToolCall(id="t1", name="get_document_chunk", arguments={"chunk_id": ""})
                    ],
                    usage=LLMUsage(total_tokens=4),
                    provider=self.name,
                    model=self.model,
                )
            return LLMResponse(
                text='{"findings": [], "affected_areas": [], "overall_impact": "LOW", '
                '"reasoning_summary": "no evidence found", "confidence": 0.2}',
                usage=LLMUsage(total_tokens=4),
                provider=self.name,
                model=self.model,
            )

        async def generate_structured(self, messages, schema, **kwargs):
            raise NotImplementedError

    context = make_context(session, retriever, settings, provider=BadArgsProvider())
    result = await ImpactAnalystAgent().run(context)
    assert result.status is AgentStatus.SUCCESS
    assert result.tool_calls[0].tool == "get_document_chunk"


def test_agent_criticality_is_declared():
    """Which failures are fatal must be an explicit property, not implied."""
    assert AGENT_REGISTRY["planner"].critical is True
    assert AGENT_REGISTRY["impact_analyst"].critical is True
    assert AGENT_REGISTRY["final_reviewer"].critical is True
    assert AGENT_REGISTRY["document_evidence"].critical is False
    assert AGENT_REGISTRY["risk_analyst"].critical is False
    assert AGENT_REGISTRY["evidence_validator"].critical is False
