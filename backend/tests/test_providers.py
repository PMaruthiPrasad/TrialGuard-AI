"""Provider selection, the availability fallback, the mock provider, and pricing."""

from __future__ import annotations

import json

import pytest

from app.config import Settings
from app.llm.base import LLMMessage, ToolResult, ToolSchema
from app.llm.factory import build_provider, get_llm_provider, provider_status
from app.llm.mock import MockLLMProvider
from app.llm.pricing import estimate_cost
from app.schemas.agent_outputs import ImpactAnalystOutput, PlannerOutput

SEARCH_TOOL = ToolSchema(
    name="search_documents", description="search", parameters={"type": "object"}
)


# ------------------------------------------------------------- provider selection
@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"llm_provider": "mock"}, "mock"),
        ({"llm_provider": "vertex_ai", "google_cloud_project": "proj"}, "vertex_ai"),
        ({"llm_provider": "anthropic", "anthropic_api_key": "sk-ant-test"}, "anthropic"),
        ({"llm_provider": "openai", "openai_api_key": "sk-test"}, "openai"),
    ],
)
def test_configured_provider_is_selected(kwargs, expected):
    # The suite forces MOCK_LLM_MODE on globally so no test can reach a real API by
    # accident; selection itself is exercised by turning that override off here.
    assert get_llm_provider(Settings(mock_llm_mode=False, **kwargs)).name == expected


@pytest.mark.parametrize(
    "kwargs",
    [
        {"llm_provider": "vertex_ai", "google_cloud_project": ""},
        {"llm_provider": "anthropic", "anthropic_api_key": ""},
        {"llm_provider": "openai", "openai_api_key": ""},
    ],
)
def test_unconfigured_provider_falls_back_to_mock(kwargs):
    """An unconfigured provider must degrade to mock, never raise at selection time."""
    assert get_llm_provider(Settings(mock_llm_mode=False, **kwargs)).name == "mock"


def test_mock_llm_mode_overrides_provider_choice():
    settings = Settings(
        llm_provider="vertex_ai", google_cloud_project="proj", mock_llm_mode=True
    )
    assert settings.effective_provider == "mock"
    assert get_llm_provider(settings).name == "mock"


def test_default_provider_is_vertex_ai(monkeypatch):
    """With nothing configured at all, the default provider is Vertex AI."""
    for name in ("LLM_PROVIDER", "MOCK_LLM_MODE", "EMBEDDING_PROVIDER", "EMBEDDING_DIM"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert settings.llm_provider == "vertex_ai"
    assert settings.mock_llm_mode is False
    assert settings.vertex_model == "gemini-2.5-flash"


def test_build_provider_rejects_unknown_name():
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        build_provider("gpt-9000", Settings())  # type: ignore[arg-type]


def test_provider_status_never_leaks_secrets():
    settings = Settings(
        llm_provider="anthropic",
        mock_llm_mode=False,
        anthropic_api_key="sk-ant-super-secret-value",
        openai_api_key="sk-openai-secret",
    )
    payload = json.dumps(provider_status(settings))
    assert "super-secret" not in payload
    assert "sk-openai-secret" not in payload
    assert payload.count("availability") == 1


def test_settings_respect_environment(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "7")
    settings = Settings(_env_file=None)
    assert settings.llm_provider == "openai"
    assert settings.openai_model == "gpt-4o"
    assert settings.max_upload_bytes == 7 * 1024 * 1024


# --------------------------------------------------------------- mock provider
async def test_mock_requests_the_search_tool_before_answering():
    provider = MockLLMProvider()
    response = await provider.generate(
        [LLMMessage(role="user", content="PROPOSED CHANGE:\nWiden the age range.")],
        tools=[SEARCH_TOOL],
        metadata={"agent": "impact_analyst"},
    )
    assert response.wants_tools
    assert response.tool_calls[0].name == "search_documents"
    assert response.tool_calls[0].arguments["query"]


async def test_mock_cites_the_chunk_ids_the_tool_returned():
    """The offline path must produce citations that can actually be resolved."""
    provider = MockLLMProvider()
    tool_payload = json.dumps(
        {
            "results": [
                {"chunk_id": "real-chunk-1", "document_name": "P.md", "section": "4.1"},
                {"chunk_id": "real-chunk-2", "document_name": "P.md", "section": "5.1"},
            ]
        }
    )
    messages = [
        LLMMessage(role="user", content="PROPOSED CHANGE:\nWiden the age range."),
        LLMMessage(role="assistant", content=""),
        LLMMessage(
            role="tool",
            tool_results=[
                ToolResult(
                    tool_call_id="c1", name="search_documents", content=tool_payload
                )
            ],
        ),
    ]
    response = await provider.generate(
        messages, tools=[SEARCH_TOOL], metadata={"agent": "impact_analyst"}
    )
    output = ImpactAnalystOutput.model_validate_json(response.text)
    cited = {c for f in output.findings for c in f.evidence_chunk_ids}
    assert cited <= {"real-chunk-1", "real-chunk-2"}
    assert cited, "the mock must cite the chunks it was given"


async def test_mock_marks_uncited_findings_uncertain():
    provider = MockLLMProvider()
    messages = [
        LLMMessage(role="user", content="PROPOSED CHANGE:\nWiden the age range."),
        LLMMessage(
            role="tool",
            tool_results=[
                ToolResult(tool_call_id="c1", name="search_documents", content='{"results": []}')
            ],
        ),
    ]
    response = await provider.generate(
        messages, tools=[SEARCH_TOOL], metadata={"agent": "risk_analyst"}
    )
    from app.schemas.agent_outputs import RiskAnalystOutput

    output = RiskAnalystOutput.model_validate_json(response.text)
    assert output.findings
    assert all(f.classification == "UNCERTAIN" for f in output.findings)


async def test_mock_is_deterministic():
    provider = MockLLMProvider()
    messages = [LLMMessage(role="user", content="PROPOSED CHANGE:\nWiden the age range.")]
    first = await provider.generate(messages, metadata={"agent": "planner"})
    second = await provider.generate(messages, metadata={"agent": "planner"})
    assert first.text == second.text


async def test_mock_differs_per_agent_role():
    """Different agents must not receive the same canned answer."""
    provider = MockLLMProvider()
    messages = [LLMMessage(role="user", content="PROPOSED CHANGE:\nWiden the age range.")]
    responses = {}
    for role in ("planner", "impact_analyst", "risk_analyst", "final_reviewer"):
        responses[role] = (await provider.generate(messages, metadata={"agent": role})).text
    assert len(set(responses.values())) == len(responses)


async def test_mock_structured_output_validates():
    provider = MockLLMProvider()
    plan, response = await provider.generate_structured(
        [LLMMessage(role="user", content="PROPOSED CHANGE:\nWiden the age range 18-65 to 18-75.")],
        PlannerOutput,
        metadata={"agent": "planner"},
    )
    assert isinstance(plan, PlannerOutput)
    assert plan.change_type == "eligibility_criteria"
    assert response.usage.total_tokens > 0


async def test_mock_streaming_yields_chunks():
    provider = MockLLMProvider()
    chunks = [
        c
        async for c in provider.stream(
            [LLMMessage(role="user", content="PROPOSED CHANGE:\nWiden the range.")]
        )
    ]
    assert len(chunks) > 1


def test_mock_is_always_available():
    assert MockLLMProvider().is_available() is True


# ---------------------------------------------------------------------- pricing
def test_known_model_produces_a_cost():
    cost = estimate_cost("vertex_ai", "gemini-2.5-flash", 1_000_000, 1_000_000)
    assert cost == pytest.approx(0.30 + 2.50)


def test_mock_costs_nothing():
    assert estimate_cost("mock", "mock-deterministic-v1", 999_999, 999_999) == 0.0


def test_unknown_model_returns_none_not_a_guess():
    """Unknown pricing must surface as None so the UI can say 'Cost unavailable'."""
    assert estimate_cost("openai", "gpt-does-not-exist", 1000, 1000) is None
    assert estimate_cost("nonexistent_provider", "any", 1000, 1000) is None
