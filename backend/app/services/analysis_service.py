"""Analysis lifecycle: create, launch, query."""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.models.analysis import Analysis, AnalysisFinding, EvidenceItem
from app.models.base import new_id
from app.models.document import Document
from app.models.observability import AgentEvent, AgentRun
from app.orchestration.orchestrator import Orchestrator
from app.schemas.enums import AnalysisStatus, DocumentStatus

log = get_logger(__name__)

# Keeps a reference to in-flight background tasks so they are not garbage collected.
_running: set[asyncio.Task[None]] = set()


class AnalysisService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def create(
        self,
        session: AsyncSession,
        change_description: str,
        document_ids: list[str] | None = None,
    ) -> Analysis:
        analysis = Analysis(
            id=new_id(),
            change_description=change_description.strip(),
            document_ids=document_ids or None,
            status=AnalysisStatus.PENDING,
        )
        session.add(analysis)
        await session.flush()
        return analysis

    async def validate_document_scope(
        self, session: AsyncSession, document_ids: list[str] | None
    ) -> tuple[bool, str]:
        """Confirm there is something indexed to analyse."""
        stmt = select(Document).where(Document.status == DocumentStatus.INDEXED)
        if document_ids:
            stmt = stmt.where(Document.id.in_(document_ids))
        documents = list((await session.execute(stmt)).scalars().all())

        if not documents:
            if document_ids:
                return False, "None of the selected documents are indexed"
            return False, "No indexed documents are available. Upload a document first."

        if document_ids:
            found = {d.id for d in documents}
            missing = [d for d in document_ids if d not in found]
            if missing:
                return False, f"Not indexed or not found: {', '.join(missing)}"
        return True, ""

    def launch(self, analysis_id: str) -> None:
        """Start the orchestration in the background.

        The HTTP request returns immediately with the analysis id; progress is
        followed over the SSE stream or the events endpoint.
        """
        orchestrator = Orchestrator(settings=self.settings)
        task = asyncio.create_task(orchestrator.run_analysis(analysis_id))
        _running.add(task)
        task.add_done_callback(_running.discard)

    async def run_now(self, analysis_id: str) -> None:
        """Run synchronously - used by tests and by the CLI demo script."""
        await Orchestrator(settings=self.settings).run_analysis(analysis_id)

    # ------------------------------------------------------------------ queries
    async def get(self, session: AsyncSession, analysis_id: str) -> Analysis | None:
        return await session.get(Analysis, analysis_id)

    async def list_analyses(
        self, session: AsyncSession, limit: int = 50, offset: int = 0
    ) -> list[Analysis]:
        stmt = (
            select(Analysis)
            .order_by(Analysis.created_at.desc())
            .limit(min(limit, 200))
            .offset(max(offset, 0))
        )
        return list((await session.execute(stmt)).scalars().all())

    async def count(self, session: AsyncSession) -> int:
        return int((await session.execute(select(func.count(Analysis.id)))).scalar() or 0)

    async def get_agent_runs(self, session: AsyncSession, analysis_id: str) -> list[AgentRun]:
        stmt = (
            select(AgentRun)
            .where(AgentRun.analysis_id == analysis_id)
            .order_by(AgentRun.started_at)
        )
        return list((await session.execute(stmt)).scalars().all())

    async def get_events(self, session: AsyncSession, analysis_id: str) -> list[AgentEvent]:
        stmt = (
            select(AgentEvent)
            .where(AgentEvent.analysis_id == analysis_id)
            .order_by(AgentEvent.sequence)
        )
        return list((await session.execute(stmt)).scalars().all())

    async def get_evidence(self, session: AsyncSession, analysis_id: str) -> list[EvidenceItem]:
        stmt = select(EvidenceItem).where(EvidenceItem.analysis_id == analysis_id)
        return list((await session.execute(stmt)).scalars().all())

    async def get_findings(
        self, session: AsyncSession, analysis_id: str
    ) -> list[AnalysisFinding]:
        stmt = select(AnalysisFinding).where(AnalysisFinding.analysis_id == analysis_id)
        return list((await session.execute(stmt)).scalars().all())

    async def overview_stats(self, session: AsyncSession) -> dict[str, Any]:
        """Aggregates for the Overview page."""
        total_documents = int(
            (await session.execute(select(func.count(Document.id)))).scalar() or 0
        )
        indexed_documents = int(
            (
                await session.execute(
                    select(func.count(Document.id)).where(
                        Document.status == DocumentStatus.INDEXED
                    )
                )
            ).scalar()
            or 0
        )
        total_analyses = int(
            (await session.execute(select(func.count(Analysis.id)))).scalar() or 0
        )
        completed = list(
            (
                await session.execute(
                    select(Analysis).where(
                        Analysis.status.in_(
                            [AnalysisStatus.COMPLETED, AnalysisStatus.DEGRADED]
                        )
                    )
                )
            )
            .scalars()
            .all()
        )

        grounding = [a.grounding_score for a in completed if a.grounding_score is not None]
        success_rates = [
            float((a.metrics or {}).get("agent_success_rate", 0.0))
            for a in completed
            if a.metrics
        ]
        total_tokens = sum(a.total_tokens or 0 for a in completed)
        costs = [a.estimated_cost for a in completed if a.estimated_cost is not None]

        return {
            "total_documents": total_documents,
            "indexed_documents": indexed_documents,
            "total_analyses": total_analyses,
            "completed_analyses": len(completed),
            "average_grounding_score": (
                round(sum(grounding) / len(grounding), 4) if grounding else None
            ),
            "average_agent_success_rate": (
                round(sum(success_rates) / len(success_rates), 4) if success_rates else None
            ),
            "total_tokens": total_tokens,
            # None when no completed analysis had known pricing.
            "total_estimated_cost": round(sum(costs), 6) if costs else None,
        }
