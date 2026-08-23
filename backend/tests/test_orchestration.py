"""Full workflow: orchestration, concurrency, degradation, and the end-to-end run.

Everything here runs offline against the mock provider and SQLite.
"""

from __future__ import annotations

import asyncio

import pytest

from app.agents.base import AgentResult
from app.database.session import session_scope
from app.evaluation.metrics import compute_metrics
from app.llm.base import LLMUsage
from app.models.base import utcnow
from app.orchestration.orchestrator import Orchestrator
from app.schemas.enums import AgentStatus, AnalysisStatus, EventType
from app.services.analysis_service import AnalysisService
from tests.conftest import AGE_CHANGE


@pytest.fixture
def orchestrator(settings, retriever):
    from app.llm.mock import MockLLMProvider

    return Orchestrator(
        provider=MockLLMProvider(), retriever=retriever, settings=settings
    )


async def run_analysis(settings, orchestrator, change: str = AGE_CHANGE):
    service = AnalysisService(settings=settings)
    async with session_scope() as session:
        analysis = await service.create(session, change)
        analysis_id = analysis.id
    await orchestrator.run_analysis(analysis_id)
    async with session_scope() as session:
        return {
            "analysis": await service.get(session, analysis_id),
            "runs": await service.get_agent_runs(session, analysis_id),
            "events": await service.get_events(session, analysis_id),
            "findings": await service.get_findings(session, analysis_id),
            "evidence": await service.get_evidence(session, analysis_id),
        }


# ----------------------------------------------------- complete end-to-end run
async def test_full_mock_analysis_end_to_end(settings, orchestrator, indexed_document):
    """The whole workflow, with no external API and no database server."""
    out = await run_analysis(settings, orchestrator)
    analysis = out["analysis"]

    assert analysis.status == AnalysisStatus.COMPLETED
    assert analysis.error is None

    # All six agents ran and succeeded.
    names = {r.agent_name for r in out["runs"]}
    assert names == {
        "planner",
        "document_evidence",
        "impact_analyst",
        "risk_analyst",
        "evidence_validator",
        "final_reviewer",
    }
    assert all(r.status == AgentStatus.SUCCESS for r in out["runs"])

    # A plan, findings, evidence and a report were all produced and stored.
    assert analysis.plan and analysis.plan["change_type"] == "eligibility_criteria"
    assert out["findings"]
    assert out["evidence"]
    assert analysis.report and analysis.report["executive_summary"]
    assert analysis.overall_impact in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}

    # Metrics were computed.
    metrics = analysis.metrics
    assert metrics["agent_success_rate"] == 1.0
    assert 0.0 <= metrics["grounding_score"] <= 1.0
    assert metrics["total_tokens"] > 0
    assert analysis.duration_seconds is not None and analysis.duration_seconds > 0


async def test_every_citation_resolves_to_a_real_chunk(
    settings, orchestrator, retriever, indexed_document
):
    """The offline run must produce genuinely traceable evidence, not placeholders."""
    out = await run_analysis(settings, orchestrator)

    assert out["evidence"]
    assert all(e.resolved for e in out["evidence"])

    async with session_scope() as session:
        for item in out["evidence"]:
            record = await retriever.get_chunk(session, item.chunk_id)
            assert record is not None
            assert record.document_name == item.document_name
            # Provenance must match the stored chunk exactly.
            assert record.page_number == item.page_number
            assert record.section == item.section


async def test_findings_link_to_stored_evidence_rows(settings, orchestrator, indexed_document):
    out = await run_analysis(settings, orchestrator)
    evidence_ids = {e.id for e in out["evidence"]}
    cited = [f for f in out["findings"] if f.evidence_ids]
    assert cited
    for finding in cited:
        assert set(finding.evidence_ids) <= evidence_ids


async def test_validation_verdicts_are_persisted(settings, orchestrator, indexed_document):
    out = await run_analysis(settings, orchestrator)
    assert all(f.validation_status for f in out["findings"])
    validation = out["analysis"].metrics["validation"]
    assert validation["total_findings"] == len(out["findings"])
    assert validation["grounding_score"] == out["analysis"].grounding_score


# ------------------------------------------------------------------- ordering
async def test_event_log_records_the_expected_lifecycle(
    settings, orchestrator, indexed_document
):
    out = await run_analysis(settings, orchestrator)
    types = [e.event_type for e in out["events"]]

    assert types[0] == EventType.EXECUTION_STARTED
    assert types[-1] == EventType.ANALYSIS_COMPLETED
    for expected in (
        EventType.AGENT_STARTED,
        EventType.TOOL_CALLED,
        EventType.TOOL_COMPLETED,
        EventType.AGENT_COMPLETED,
        EventType.VALIDATION_COMPLETED,
    ):
        assert expected in types

    # Sequence numbers are unique and ordered.
    sequences = [e.sequence for e in out["events"]]
    assert sequences == sorted(sequences)
    assert len(set(sequences)) == len(sequences)


async def test_planner_finishes_before_the_fanout_begins(
    settings, orchestrator, indexed_document
):
    out = await run_analysis(settings, orchestrator)
    by_name = {r.agent_name: r for r in out["runs"]}
    planner_end = by_name["planner"].completed_at
    for name in ("document_evidence", "impact_analyst", "risk_analyst"):
        assert by_name[name].started_at >= planner_end


async def test_fanout_agents_genuinely_overlap(settings, orchestrator, indexed_document):
    """Real concurrency: the three middle agents must overlap in wall-clock time."""
    out = await run_analysis(settings, orchestrator)
    by_name = {r.agent_name: r for r in out["runs"]}
    windows = [
        (by_name[n].started_at, by_name[n].completed_at)
        for n in ("document_evidence", "impact_analyst", "risk_analyst")
    ]
    latest_start = max(w[0] for w in windows)
    earliest_end = min(w[1] for w in windows)
    assert latest_start <= earliest_end, "fan-out agents did not run concurrently"


async def test_validator_and_reviewer_run_after_the_fanout(
    settings, orchestrator, indexed_document
):
    out = await run_analysis(settings, orchestrator)
    by_name = {r.agent_name: r for r in out["runs"]}
    fanout_end = max(
        by_name[n].completed_at
        for n in ("document_evidence", "impact_analyst", "risk_analyst")
    )
    assert by_name["evidence_validator"].started_at >= fanout_end
    assert by_name["final_reviewer"].started_at >= by_name["evidence_validator"].completed_at


# ---------------------------------------------------------------- degradation
async def test_non_critical_failure_degrades_rather_than_fails(
    settings, retriever, indexed_document
):
    from app.llm.mock import MockLLMProvider

    class FailsRiskAgent(MockLLMProvider):
        async def generate(self, messages, **kwargs):
            if (kwargs.get("metadata") or {}).get("agent") == "risk_analyst":
                from app.llm.base import LLMCallError

                raise LLMCallError("risk agent is down", retryable=False)
            return await super().generate(messages, **kwargs)

    orchestrator = Orchestrator(
        provider=FailsRiskAgent(), retriever=retriever, settings=settings
    )
    out = await run_analysis(settings, orchestrator)

    assert out["analysis"].status == AnalysisStatus.DEGRADED
    by_name = {r.agent_name: r for r in out["runs"]}
    assert by_name["risk_analyst"].status == AgentStatus.FAILED
    assert by_name["final_reviewer"].status == AgentStatus.SUCCESS
    # A degraded run still produces a report and keeps the full trace.
    assert out["analysis"].report is not None
    assert out["analysis"].metrics["agents_failed"] == 1


async def test_critical_failure_fails_the_analysis_but_keeps_the_trace(
    settings, retriever, indexed_document
):
    from app.llm.base import LLMCallError
    from app.llm.mock import MockLLMProvider

    class FailsPlanner(MockLLMProvider):
        async def generate(self, messages, **kwargs):
            if (kwargs.get("metadata") or {}).get("agent") == "planner":
                raise LLMCallError("planner is down", retryable=False)
            return await super().generate(messages, **kwargs)

    orchestrator = Orchestrator(provider=FailsPlanner(), retriever=retriever, settings=settings)
    out = await run_analysis(settings, orchestrator)

    assert out["analysis"].status == AnalysisStatus.FAILED
    assert "planner" in (out["analysis"].error or "").lower()
    # The execution trace survives the failure - that is what makes it auditable.
    assert any(r.agent_name == "planner" for r in out["runs"])
    assert out["events"][-1].event_type == EventType.ANALYSIS_FAILED


async def test_agent_timeout_is_recorded(settings, retriever, indexed_document):
    from app.llm.mock import MockLLMProvider

    class SlowPlanner(MockLLMProvider):
        async def generate(self, messages, **kwargs):
            if (kwargs.get("metadata") or {}).get("agent") == "planner":
                await asyncio.sleep(5)
            return await super().generate(messages, **kwargs)

    settings = settings.model_copy(update={"agent_timeout_seconds": 1})
    orchestrator = Orchestrator(provider=SlowPlanner(), retriever=retriever, settings=settings)
    out = await run_analysis(settings, orchestrator)

    assert out["analysis"].status == AnalysisStatus.FAILED
    by_name = {r.agent_name: r for r in out["runs"]}
    assert by_name["planner"].status == AgentStatus.TIMEOUT


async def test_analysis_without_indexed_documents_reports_no_evidence(
    settings, engine, orchestrator
):
    """With nothing indexed the workflow must still complete and say so honestly."""
    out = await run_analysis(settings, orchestrator)
    analysis = out["analysis"]
    assert analysis.status in (AnalysisStatus.COMPLETED, AnalysisStatus.DEGRADED)
    assert out["evidence"] == []
    assert analysis.grounding_score == 0.0
    report = analysis.report or {}
    assert "Insufficient evidence" in report.get("evidence_sufficiency", "")
    assert report.get("confirmed_points") == []


# -------------------------------------------------------------------- metrics
def test_metrics_measure_real_parallel_saving():
    now = utcnow()

    def result(name, duration):
        return AgentResult(
            agent_name=name,
            display_name=name,
            status=AgentStatus.SUCCESS,
            started_at=now,
            completed_at=now,
            duration_seconds=duration,
            provider="mock",
            model="mock-deterministic-v1",
            usage=LLMUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            estimated_cost=0.0,
        )

    results = [result("a", 2.0), result("b", 3.0), result("c", 4.0)]
    metrics = compute_metrics(results, None, wall_clock_seconds=5.0)

    assert metrics.sequential_estimate_seconds == 9.0
    assert metrics.total_duration_seconds == 5.0
    assert metrics.parallel_time_saved_seconds == 4.0
    assert metrics.total_tokens == 45
    assert metrics.agent_success_rate == 1.0


def test_saving_is_never_negative():
    now = utcnow()
    results = [
        AgentResult(
            agent_name="a",
            display_name="a",
            status=AgentStatus.SUCCESS,
            started_at=now,
            completed_at=now,
            duration_seconds=1.0,
            provider="mock",
            model="m",
            usage=LLMUsage(),
            estimated_cost=0.0,
        )
    ]
    metrics = compute_metrics(results, None, wall_clock_seconds=3.0)
    assert metrics.parallel_time_saved_seconds == 0.0


def test_unknown_pricing_makes_cost_unavailable():
    now = utcnow()
    results = [
        AgentResult(
            agent_name="a",
            display_name="a",
            status=AgentStatus.SUCCESS,
            started_at=now,
            completed_at=now,
            duration_seconds=1.0,
            provider="p",
            model="unpriced-model",
            usage=LLMUsage(total_tokens=100),
            estimated_cost=None,
        )
    ]
    metrics = compute_metrics(results, None, wall_clock_seconds=1.0)
    assert metrics.estimated_cost is None
    assert metrics.cost_available is False
    assert any("unavailable" in n for n in metrics.notes)
