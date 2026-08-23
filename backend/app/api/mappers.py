"""ORM -> API response mapping, kept out of the route handlers."""

from __future__ import annotations

from typing import Any

from app.models.analysis import Analysis, AnalysisFinding, EvidenceItem
from app.models.document import Document
from app.models.observability import AgentEvent, AgentRun
from app.schemas.agent_outputs import FinalReportOutput, PlannerOutput
from app.schemas.api import (
    AgentRunResponse,
    AnalysisDetailResponse,
    AnalysisSummaryResponse,
    DocumentResponse,
    EventResponse,
    EvidenceResponse,
    FindingResponse,
    ToolCallResponse,
)
from app.schemas.enums import PAGE_UNAVAILABLE
from app.schemas.validation import ValidationReport


def document_to_response(document: Document) -> DocumentResponse:
    metadata: dict[str, Any] = document.doc_metadata or {}
    return DocumentResponse(
        id=document.id,
        filename=document.filename,
        document_type=document.document_type,
        page_count=document.page_count,
        chunk_count=document.chunk_count,
        status=document.status,
        file_hash=document.file_hash,
        file_size_bytes=document.file_size_bytes,
        upload_timestamp=document.upload_timestamp,
        indexed_at=document.indexed_at,
        error=document.error,
        sections=list(metadata.get("sections", []) or []),
        warnings=list(metadata.get("warnings", []) or []),
    )


def evidence_to_response(item: EvidenceItem) -> EvidenceResponse:
    return EvidenceResponse(
        id=item.id,
        chunk_id=item.chunk_id,
        document_id=item.document_id,
        document_name=item.document_name,
        page_number=item.page_number,
        # A page number is shown only when the source format actually carried one.
        page_display=(
            f"Page {item.page_number}" if item.page_number is not None else PAGE_UNAVAILABLE
        ),
        section=item.section,
        quoted_text=item.quoted_text,
        relevance_score=item.relevance_score,
        resolved=item.resolved,
    )


def finding_to_response(finding: AnalysisFinding) -> FindingResponse:
    return FindingResponse(
        id=finding.id,
        source_agent=finding.source_agent,
        category=finding.category,
        severity=finding.severity,
        finding=finding.finding,
        rationale=finding.rationale,
        evidence_ids=list(finding.evidence_ids or []),
        confidence=finding.confidence,
        classification=finding.classification,
        original_classification=finding.original_classification,
        validation_status=finding.validation_status,
        validation_notes=list(finding.validation_notes or []),
    )


def agent_run_to_response(run: AgentRun) -> AgentRunResponse:
    return AgentRunResponse(
        id=run.id,
        agent_name=run.agent_name,
        display_name=run.display_name,
        status=run.status,
        started_at=run.started_at,
        completed_at=run.completed_at,
        duration_seconds=run.duration_seconds,
        provider=run.provider,
        model=run.model,
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        total_tokens=run.total_tokens,
        estimated_cost=run.estimated_cost,
        confidence=run.confidence,
        retries=run.retries,
        error=run.error,
        tool_calls=[
            ToolCallResponse(
                tool=str(t.get("tool", "")),
                arguments=t.get("arguments") or {},
                status=str(t.get("status", "")),
                duration_seconds=float(t.get("duration_seconds", 0.0) or 0.0),
                result_summary=str(t.get("result_summary", "")),
            )
            for t in (run.tool_calls or [])
        ],
        reasoning_summary=run.reasoning_summary,
        output=run.output,
    )


def event_to_response(event: AgentEvent) -> EventResponse:
    return EventResponse(
        id=event.id,
        sequence=event.sequence,
        timestamp=event.timestamp,
        event_type=event.event_type,
        agent_name=event.agent_name,
        message=event.message,
        data=event.data or {},
    )


def _cost_available(analysis: Analysis) -> bool:
    metrics = analysis.metrics or {}
    if "cost_available" in metrics:
        return bool(metrics["cost_available"])
    return analysis.estimated_cost is not None


def analysis_to_summary(analysis: Analysis) -> AnalysisSummaryResponse:
    return AnalysisSummaryResponse(
        id=analysis.id,
        created_at=analysis.created_at,
        completed_at=analysis.completed_at,
        change_description=analysis.change_description,
        status=analysis.status,
        overall_impact=analysis.overall_impact,
        grounding_score=analysis.grounding_score,
        confidence=analysis.confidence,
        provider=analysis.provider,
        model=analysis.model,
        total_tokens=analysis.total_tokens or 0,
        estimated_cost=analysis.estimated_cost,
        cost_available=_cost_available(analysis),
        duration_seconds=analysis.duration_seconds,
        document_ids=list(analysis.document_ids or []),
        error=analysis.error,
    )


def _parse_validation(analysis: Analysis) -> ValidationReport | None:
    payload = (analysis.metrics or {}).get("validation")
    if not payload:
        return None
    try:
        return ValidationReport.model_validate(payload)
    except Exception:  # noqa: BLE001 - a malformed record must not break the response
        return None


def analysis_to_detail(
    analysis: Analysis,
    runs: list[AgentRun],
    findings: list[AnalysisFinding],
    evidence: list[EvidenceItem],
) -> AnalysisDetailResponse:
    summary = analysis_to_summary(analysis)

    plan = None
    if analysis.plan:
        try:
            plan = PlannerOutput.model_validate(analysis.plan)
        except Exception:  # noqa: BLE001
            plan = None

    report = None
    if analysis.report:
        try:
            report = FinalReportOutput.model_validate(analysis.report)
        except Exception:  # noqa: BLE001
            report = None

    metrics = dict(analysis.metrics or {})
    metrics.pop("validation", None)

    return AnalysisDetailResponse(
        **summary.model_dump(),
        prompt_tokens=analysis.prompt_tokens or 0,
        completion_tokens=analysis.completion_tokens or 0,
        sequential_estimate_seconds=analysis.sequential_estimate_seconds,
        plan=plan,
        report=report,
        metrics=metrics,
        validation=_parse_validation(analysis),
        agent_runs=[agent_run_to_response(r) for r in runs],
        findings=[finding_to_response(f) for f in findings],
        evidence=[evidence_to_response(e) for e in evidence],
    )
