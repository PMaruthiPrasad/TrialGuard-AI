"""Analysis endpoints, including the live SSE event stream."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.api.mappers import (
    agent_run_to_response,
    analysis_to_detail,
    analysis_to_summary,
    event_to_response,
    evidence_to_response,
)
from app.database.session import get_session, session_scope
from app.logging_config import get_logger
from app.observability.events import event_bus
from app.schemas.api import (
    AgentRunListResponse,
    AnalysisDetailResponse,
    AnalysisListResponse,
    AnalysisSummaryResponse,
    CreateAnalysisRequest,
    EventListResponse,
    EvidenceListResponse,
    OverviewResponse,
    ReportResponse,
)
from app.schemas.enums import AnalysisStatus
from app.services.analysis_service import AnalysisService

log = get_logger(__name__)

# Starlette renamed this constant between versions; the numeric code is stable.
HTTP_422_UNPROCESSABLE_CONTENT = 422

router = APIRouter(prefix="/api", tags=["analyses"])


def get_analysis_service() -> AnalysisService:
    return AnalysisService()


@router.get("/overview", response_model=OverviewResponse, summary="Dashboard aggregates")
async def get_overview(
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> OverviewResponse:
    return OverviewResponse(**await service.overview_stats(session))


@router.post(
    "/analyses",
    response_model=AnalysisSummaryResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create an analysis and start the agent workflow",
)
async def create_analysis(
    payload: CreateAnalysisRequest,
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisSummaryResponse:
    ok, reason = await service.validate_document_scope(session, payload.document_ids)
    if not ok:
        raise HTTPException(HTTP_422_UNPROCESSABLE_CONTENT, reason)

    analysis = await service.create(session, payload.change_description, payload.document_ids)
    await session.commit()

    # Returns 202 immediately; follow progress on /analyses/{id}/stream.
    service.launch(analysis.id)
    return analysis_to_summary(analysis)


@router.get("/analyses", response_model=AnalysisListResponse, summary="List analyses")
async def list_analyses(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisListResponse:
    analyses = await service.list_analyses(session, limit=limit, offset=offset)
    return AnalysisListResponse(
        analyses=[analysis_to_summary(a) for a in analyses],
        count=await service.count(session),
    )


@router.get(
    "/analyses/{analysis_id}",
    response_model=AnalysisDetailResponse,
    summary="Full analysis detail",
)
async def get_analysis(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisDetailResponse:
    analysis = await service.get(session, analysis_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No analysis with id {analysis_id}")
    return analysis_to_detail(
        analysis,
        await service.get_agent_runs(session, analysis_id),
        await service.get_findings(session, analysis_id),
        await service.get_evidence(session, analysis_id),
    )


@router.get(
    "/analyses/{analysis_id}/events",
    response_model=EventListResponse,
    summary="Event log for an analysis",
)
async def get_analysis_events(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> EventListResponse:
    analysis = await service.get(session, analysis_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No analysis with id {analysis_id}")
    events = await service.get_events(session, analysis_id)
    return EventListResponse(
        events=[event_to_response(e) for e in events],
        count=len(events),
        analysis_status=analysis.status,
    )


@router.get(
    "/analyses/{analysis_id}/agents",
    response_model=AgentRunListResponse,
    summary="Per-agent execution records",
)
async def get_analysis_agents(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> AgentRunListResponse:
    analysis = await service.get(session, analysis_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No analysis with id {analysis_id}")
    runs = await service.get_agent_runs(session, analysis_id)
    return AgentRunListResponse(
        agents=[agent_run_to_response(r) for r in runs], count=len(runs)
    )


@router.get(
    "/analyses/{analysis_id}/evidence",
    response_model=EvidenceListResponse,
    summary="Evidence cited by an analysis",
)
async def get_analysis_evidence(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> EvidenceListResponse:
    analysis = await service.get(session, analysis_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No analysis with id {analysis_id}")
    items = await service.get_evidence(session, analysis_id)
    return EvidenceListResponse(
        evidence=[evidence_to_response(e) for e in items],
        count=len(items),
        resolved_count=sum(1 for e in items if e.resolved),
    )


@router.get(
    "/analyses/{analysis_id}/report",
    response_model=ReportResponse,
    summary="The final audit-style report",
)
async def get_analysis_report(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
    service: AnalysisService = Depends(get_analysis_service),
) -> ReportResponse:
    analysis = await service.get(session, analysis_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No analysis with id {analysis_id}")
    if analysis.status in (AnalysisStatus.PENDING, AnalysisStatus.RUNNING):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Analysis is {analysis.status.lower()}; the report is not ready yet",
        )

    detail = analysis_to_detail(
        analysis,
        await service.get_agent_runs(session, analysis_id),
        await service.get_findings(session, analysis_id),
        await service.get_evidence(session, analysis_id),
    )
    return ReportResponse(
        analysis_id=analysis.id,
        status=analysis.status,
        change_description=analysis.change_description,
        generated_at=analysis.completed_at,
        overall_impact=analysis.overall_impact,
        grounding_score=analysis.grounding_score,
        confidence=analysis.confidence,
        report=detail.report,
        findings=detail.findings,
        evidence=detail.evidence,
        validation=detail.validation,
        metrics=detail.metrics,
    )


@router.get(
    "/analyses/{analysis_id}/stream",
    summary="Live server-sent event stream of agent execution",
)
async def stream_analysis(analysis_id: str) -> EventSourceResponse:
    """Real orchestration events, pushed as they are emitted.

    Events already recorded are replayed first so a client that connects late does
    not miss the start, then the connection stays open on the live bus.
    """
    async with session_scope() as session:
        service = AnalysisService()
        analysis = await service.get(session, analysis_id)
        if analysis is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"No analysis with id {analysis_id}")
        backlog = [
            event_to_response(e).model_dump(mode="json")
            for e in await service.get_events(session, analysis_id)
        ]
        already_finished = analysis.status in (
            AnalysisStatus.COMPLETED,
            AnalysisStatus.DEGRADED,
            AnalysisStatus.FAILED,
        )

    queue = event_bus.subscribe(analysis_id)
    if queue is None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many live subscribers for this analysis"
        )

    seen = {e["sequence"] for e in backlog}

    async def generator() -> AsyncIterator[dict[str, str]]:
        try:
            for event in backlog:
                yield {"event": event["event_type"], "data": json.dumps(event)}
            if already_finished:
                yield {"event": "stream_closed", "data": json.dumps({"reason": "finished"})}
                return

            terminal = {"analysis_completed", "analysis_failed"}
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20.0)
                except TimeoutError:
                    # A comment frame keeps proxies from closing an idle connection.
                    yield {"event": "heartbeat", "data": json.dumps({"analysis_id": analysis_id})}
                    if event_bus.is_finished(analysis_id):
                        yield {
                            "event": "stream_closed",
                            "data": json.dumps({"reason": "finished"}),
                        }
                        return
                    continue

                if event["sequence"] in seen:
                    continue
                seen.add(event["sequence"])
                yield {"event": event["event_type"], "data": json.dumps(event)}
                if event["event_type"] in terminal:
                    yield {"event": "stream_closed", "data": json.dumps({"reason": "finished"})}
                    return
        finally:
            event_bus.unsubscribe(analysis_id, queue)

    return EventSourceResponse(generator())
