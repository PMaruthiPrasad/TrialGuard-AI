"""Engineering evaluation metrics for a completed analysis.

These measure the *system*: how well grounded its output was, how many agents
succeeded, what it cost and how long it took. They are not, and must not be read as,
a claim about clinical validity.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.agents.base import AgentResult
from app.schemas.enums import AgentStatus
from app.schemas.validation import ValidationReport


class AnalysisMetrics(BaseModel):
    # Grounding - from the deterministic validator
    grounding_score: float = 0.0
    citation_coverage: float = 0.0
    evidence_validation_rate: float = 0.0
    unsupported_claim_count: int = 0
    validated_finding_count: int = 0
    downgraded_finding_count: int = 0
    total_findings: int = 0
    no_findings: bool = False

    # Execution
    agent_success_rate: float = 0.0
    agents_total: int = 0
    agents_succeeded: int = 0
    agents_failed: int = 0
    tool_call_count: int = 0
    tool_denied_count: int = 0
    retry_count: int = 0

    # Timing - measured, not modelled
    total_duration_seconds: float = 0.0
    sequential_estimate_seconds: float = 0.0
    parallel_time_saved_seconds: float = 0.0

    # Cost
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    # None means pricing is unknown for this provider/model pair, and the UI must
    # display "Cost unavailable" rather than a fabricated figure.
    estimated_cost: float | None = None
    cost_available: bool = True

    evidence_items: int = 0
    resolved_evidence_items: int = 0

    notes: list[str] = Field(default_factory=list)


def compute_metrics(
    agent_results: list[AgentResult],
    validation: ValidationReport | None,
    *,
    wall_clock_seconds: float,
    evidence_count: int = 0,
    resolved_evidence_count: int = 0,
) -> AnalysisMetrics:
    metrics = AnalysisMetrics()

    if validation is not None:
        metrics.grounding_score = validation.grounding_score
        metrics.citation_coverage = validation.citation_coverage
        metrics.evidence_validation_rate = validation.evidence_validation_rate
        metrics.unsupported_claim_count = validation.unsupported_claim_count
        metrics.validated_finding_count = validation.validated_finding_count
        metrics.downgraded_finding_count = validation.downgraded_count
        metrics.total_findings = validation.total_findings
        metrics.no_findings = validation.no_findings
        if validation.no_findings:
            metrics.notes.append(
                "No findings were produced, so the grounding score is 0.0 rather than "
                "an undefined ratio."
            )

    metrics.agents_total = len(agent_results)
    metrics.agents_succeeded = sum(
        1 for r in agent_results if r.status is AgentStatus.SUCCESS
    )
    metrics.agents_failed = metrics.agents_total - metrics.agents_succeeded
    metrics.agent_success_rate = (
        round(metrics.agents_succeeded / metrics.agents_total, 4)
        if metrics.agents_total
        else 0.0
    )
    metrics.tool_call_count = sum(len(r.tool_calls) for r in agent_results)
    metrics.tool_denied_count = sum(
        1 for r in agent_results for t in r.tool_calls if t.status == "denied"
    )
    metrics.retry_count = sum(r.retries for r in agent_results)

    # The sequential estimate is the sum of the durations actually measured for each
    # agent. The saving is the difference against the measured wall clock - both
    # numbers are observed, neither is asserted.
    sequential = round(sum(r.duration_seconds for r in agent_results), 3)
    metrics.total_duration_seconds = round(wall_clock_seconds, 3)
    metrics.sequential_estimate_seconds = sequential
    metrics.parallel_time_saved_seconds = round(max(0.0, sequential - wall_clock_seconds), 3)

    metrics.prompt_tokens = sum(r.usage.prompt_tokens for r in agent_results)
    metrics.completion_tokens = sum(r.usage.completion_tokens for r in agent_results)
    metrics.total_tokens = sum(r.usage.total_tokens for r in agent_results)

    costs = [r.estimated_cost for r in agent_results]
    if costs and all(c is not None for c in costs):
        metrics.estimated_cost = round(sum(c for c in costs if c is not None), 6)
        metrics.cost_available = True
    else:
        metrics.estimated_cost = None
        metrics.cost_available = False
        metrics.notes.append(
            "Pricing is not configured for at least one provider/model used, so the "
            "total cost is reported as unavailable rather than estimated."
        )

    metrics.evidence_items = evidence_count
    metrics.resolved_evidence_items = resolved_evidence_count
    return metrics
