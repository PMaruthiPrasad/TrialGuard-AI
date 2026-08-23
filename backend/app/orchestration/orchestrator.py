"""Multi-agent orchestration.

    Planner
       |
       +-------------------+-------------------+
       |                   |                   |
       v                   v                   v
  Evidence Agent      Impact Analyst      Risk Analyst      <- concurrent
       |                   |                   |
       +-------------------+-------------------+
                           |
                           v
                 Deterministic validation      <- pure Python, authoritative
                           |
                           v
                  Evidence Validator           <- narrates the verdicts
                           |
                           v
                    Final Reviewer

The three middle agents run concurrently under ``asyncio.gather``. That is real
concurrency, not a presentational device: each one issues its own retrieval calls
and none consumes another's output. Every agent gets its own database session,
because an AsyncSession cannot be shared across concurrent tasks.

Timings come from the wall clock. The "sequential estimate" is the measured sum of
the individual agent durations and the "time saved" is its difference against the
measured total - both observed, neither asserted.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from app.agents.base import AgentContext, AgentResult, BaseAgent, build_agent_run_row
from app.agents.evidence_agent import DocumentEvidenceAgent
from app.agents.evidence_validator import EvidenceValidatorAgent
from app.agents.final_reviewer import FinalReviewerAgent
from app.agents.impact_analyst import ImpactAnalystAgent
from app.agents.planner import PlannerAgent
from app.agents.risk_analyst import RiskAnalystAgent
from app.config import Settings, get_settings
from app.database.session import session_scope
from app.evaluation.metrics import compute_metrics
from app.llm.base import BaseLLMProvider
from app.llm.factory import get_llm_provider
from app.logging_config import get_logger
from app.models.analysis import Analysis, AnalysisFinding, EvidenceItem
from app.models.base import new_id, utcnow
from app.models.observability import AgentRun
from app.observability.events import EventEmitter, event_bus
from app.rag.retriever import Retriever
from app.schemas.agent_outputs import PlannerOutput
from app.schemas.enums import AgentStatus, AnalysisStatus, EventType
from app.schemas.validation import ValidationReport
from app.tools.registry import ToolRegistry, build_registry
from app.validation.deterministic import validate_findings

log = get_logger(__name__)


class Orchestrator:
    """Runs one analysis from plan to report."""

    def __init__(
        self,
        provider: BaseLLMProvider | None = None,
        retriever: Retriever | None = None,
        registry: ToolRegistry | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.provider = provider or get_llm_provider(self.settings)
        self.retriever = retriever or Retriever(settings=self.settings)
        self.registry = registry or build_registry()

    # ------------------------------------------------------------------ public
    async def run_analysis(self, analysis_id: str) -> None:
        """Execute the full workflow, persisting everything as it goes."""
        emitter = EventEmitter(analysis_id, session_scope)
        wall_start = time.perf_counter()
        agent_results: list[AgentResult] = []
        validation: ValidationReport | None = None
        shared: dict[str, Any] = {}
        status = AnalysisStatus.COMPLETED
        failure: str | None = None

        async with session_scope() as session:
            analysis = await session.get(Analysis, analysis_id)
            if analysis is None:
                log.error("analysis_not_found", analysis_id=analysis_id)
                return
            analysis.status = AnalysisStatus.RUNNING
            analysis.provider = self.provider.name
            analysis.model = self.provider.model
            change_description = analysis.change_description
            document_ids = list(analysis.document_ids or []) or None

        await emitter.emit(
            EventType.EXECUTION_STARTED,
            "Analysis execution started",
            data={
                "provider": self.provider.name,
                "model": self.provider.model,
                "document_scope": document_ids or "all indexed documents",
            },
        )

        try:
            # -- stage 1: plan -------------------------------------------------
            planner_result = await self._run_agent(
                PlannerAgent(), analysis_id, change_description, document_ids, emitter, shared
            )
            agent_results.append(planner_result)
            if planner_result.status is not AgentStatus.SUCCESS:
                raise OrchestrationFailure(
                    f"Planner is critical and failed: {planner_result.error}"
                )
            plan: PlannerOutput = planner_result.output  # type: ignore[assignment]
            shared["plan"] = plan

            # -- stage 2: concurrent investigation -----------------------------
            fanout = [DocumentEvidenceAgent(), ImpactAnalystAgent(), RiskAnalystAgent()]
            gathered = await asyncio.gather(
                *(
                    self._run_agent(
                        agent, analysis_id, change_description, document_ids, emitter, shared
                    )
                    for agent in fanout
                ),
                return_exceptions=True,
            )
            for agent, outcome in zip(fanout, gathered, strict=True):
                if isinstance(outcome, BaseException):
                    # _run_agent already converts failures into results; reaching here
                    # means something escaped it entirely.
                    log.error("agent_task_crashed", agent=agent.name, error=str(outcome))
                    status = AnalysisStatus.DEGRADED
                    if agent.critical:
                        raise OrchestrationFailure(
                            f"{agent.display_name} is critical and crashed: {outcome}"
                        )
                    continue
                agent_results.append(outcome)
                if outcome.status is not AgentStatus.SUCCESS:
                    if agent.critical:
                        raise OrchestrationFailure(
                            f"{agent.display_name} is critical and failed: {outcome.error}"
                        )
                    status = AnalysisStatus.DEGRADED

            # -- stage 3: collect, resolve, validate ---------------------------
            findings = self._collect_findings(agent_results)
            evidence_pool = await self._resolve_evidence(findings, agent_results)
            shared["findings_for_validation"] = findings
            shared["evidence_pool"] = evidence_pool

            chunk_index = {item["chunk_id"]: item for item in evidence_pool if item["resolved"]}
            validation = validate_findings(findings, chunk_index)

            validator_result = await self._run_agent(
                EvidenceValidatorAgent(),
                analysis_id,
                change_description,
                document_ids,
                emitter,
                shared,
            )
            agent_results.append(validator_result)
            if validator_result.status is AgentStatus.SUCCESS and validator_result.output:
                validation.summary = getattr(validator_result.output, "summary", "")
                validation.key_gaps = list(getattr(validator_result.output, "key_gaps", []))
            else:
                status = AnalysisStatus.DEGRADED
                validation.summary = (
                    "Validation verdicts were computed deterministically; the narrative "
                    "summary agent did not complete."
                )

            validated_findings = self._apply_validation(findings, validation)
            shared["validation_report"] = validation
            shared["validated_findings"] = validated_findings

            await emitter.emit(
                EventType.VALIDATION_COMPLETED,
                (
                    f"Validation complete: {validation.validated_finding_count} validated, "
                    f"{validation.unsupported_claim_count} unsupported, "
                    f"grounding score {validation.grounding_score:.0%}"
                ),
                agent_name=EvidenceValidatorAgent.name,
                data={
                    "grounding_score": validation.grounding_score,
                    "citation_coverage": validation.citation_coverage,
                    "unsupported_claim_count": validation.unsupported_claim_count,
                    "downgraded_count": validation.downgraded_count,
                },
            )

            # -- stage 4: synthesise -------------------------------------------
            reviewer_result = await self._run_agent(
                FinalReviewerAgent(),
                analysis_id,
                change_description,
                document_ids,
                emitter,
                shared,
            )
            agent_results.append(reviewer_result)
            if reviewer_result.status is not AgentStatus.SUCCESS:
                raise OrchestrationFailure(
                    f"Final Reviewer is critical and failed: {reviewer_result.error}"
                )
            report = reviewer_result.output

        except OrchestrationFailure as exc:
            status = AnalysisStatus.FAILED
            failure = str(exc)
            report = None
            validated_findings = []
            evidence_pool = shared.get("evidence_pool", [])
        except Exception as exc:  # noqa: BLE001
            status = AnalysisStatus.FAILED
            failure = f"{type(exc).__name__}: {exc}"
            report = None
            validated_findings = []
            evidence_pool = shared.get("evidence_pool", [])
            log.exception("orchestration_error", analysis_id=analysis_id)
        else:
            validated_findings = shared.get("validated_findings", [])
            evidence_pool = shared.get("evidence_pool", [])

        wall_clock = time.perf_counter() - wall_start
        metrics = compute_metrics(
            agent_results,
            validation,
            wall_clock_seconds=wall_clock,
            evidence_count=len(evidence_pool),
            resolved_evidence_count=sum(1 for e in evidence_pool if e.get("resolved")),
        )

        await self._persist(
            analysis_id=analysis_id,
            status=status,
            failure=failure,
            agent_results=agent_results,
            validated_findings=validated_findings,
            evidence_pool=evidence_pool,
            validation=validation,
            metrics=metrics,
            report=report,
            plan=shared.get("plan"),
        )

        if status is AnalysisStatus.FAILED:
            await emitter.emit(
                EventType.ANALYSIS_FAILED,
                f"Analysis failed: {failure}",
                data={"error": failure, "duration_seconds": metrics.total_duration_seconds},
            )
        else:
            await emitter.emit(
                EventType.ANALYSIS_COMPLETED,
                (
                    f"Analysis {status.value.lower()} in {metrics.total_duration_seconds:.2f}s "
                    f"({metrics.agents_succeeded}/{metrics.agents_total} agents succeeded)"
                ),
                data={
                    "status": status.value,
                    "grounding_score": metrics.grounding_score,
                    "duration_seconds": metrics.total_duration_seconds,
                    "total_tokens": metrics.total_tokens,
                },
            )
        event_bus.mark_finished(analysis_id)

    # ----------------------------------------------------------------- private
    async def _run_agent(
        self,
        agent: BaseAgent,
        analysis_id: str,
        change_description: str,
        document_ids: list[str] | None,
        emitter: EventEmitter,
        shared: dict[str, Any],
    ) -> AgentResult:
        """Run one agent with its own session and a hard timeout."""
        async with session_scope() as session:
            context = AgentContext(
                analysis_id=analysis_id,
                change_description=change_description,
                session=session,
                provider=self.provider,
                registry=self.registry,
                retriever=self.retriever,
                emitter=emitter,
                settings=self.settings,
                document_ids=document_ids,
                shared=shared,
            )
            try:
                return await asyncio.wait_for(
                    agent.run(context), timeout=self.settings.agent_timeout_seconds
                )
            except TimeoutError:
                now = utcnow()
                await emitter.emit(
                    EventType.AGENT_FAILED,
                    f"{agent.display_name} timed out after "
                    f"{self.settings.agent_timeout_seconds}s",
                    agent_name=agent.name,
                    data={"timeout_seconds": self.settings.agent_timeout_seconds},
                )
                from app.llm.base import LLMUsage

                return AgentResult(
                    agent_name=agent.name,
                    display_name=agent.display_name,
                    status=AgentStatus.TIMEOUT,
                    started_at=now,
                    completed_at=now,
                    duration_seconds=float(self.settings.agent_timeout_seconds),
                    provider=self.provider.name,
                    model=self.provider.model,
                    usage=LLMUsage(),
                    estimated_cost=None,
                    error=f"timed out after {self.settings.agent_timeout_seconds}s",
                )

    @staticmethod
    def _collect_findings(results: list[AgentResult]) -> list[dict[str, Any]]:
        """Flatten findings from the analyst agents, tagging their source."""
        findings: list[dict[str, Any]] = []
        for result in results:
            if result.output is None:
                continue
            raw = getattr(result.output, "findings", None)
            if not raw:
                continue
            for index, finding in enumerate(raw):
                data = finding.model_dump(mode="json")
                data["finding_id"] = f"{result.agent_name}-{index}"
                data["source_agent"] = result.agent_name
                findings.append(data)
        return findings

    async def _resolve_evidence(
        self, findings: list[dict[str, Any]], results: list[AgentResult]
    ) -> list[dict[str, Any]]:
        """Turn every cited chunk id into a concrete evidence record.

        Ids that do not resolve are kept, marked ``resolved=False``, so the audit
        trail shows exactly what was cited and could not be found.
        """
        cited: list[str] = []
        for finding in findings:
            cited.extend(str(c) for c in (finding.get("evidence_chunk_ids") or []))
        for result in results:
            extra = getattr(result.output, "evidence_chunk_ids", None) if result.output else None
            if extra:
                cited.extend(str(c) for c in extra)

        unique = list(dict.fromkeys(cited))
        if not unique:
            return []

        async with session_scope() as session:
            records = await self.retriever.get_chunks(session, unique)

        pool: list[dict[str, Any]] = []
        for chunk_id in unique:
            record = records.get(chunk_id)
            if record is None:
                pool.append(
                    {
                        "chunk_id": chunk_id,
                        "document_id": None,
                        "document_name": "(unresolved citation)",
                        "page_number": None,
                        "section": None,
                        "quoted_text": "",
                        "relevance_score": None,
                        "resolved": False,
                    }
                )
                continue
            pool.append(
                {
                    "chunk_id": record.chunk_id,
                    "document_id": record.document_id,
                    "document_name": record.document_name,
                    "page_number": record.page_number,
                    "section": record.section,
                    "quoted_text": record.text,
                    "relevance_score": None,
                    "resolved": True,
                }
            )
        return pool

    @staticmethod
    def _apply_validation(
        findings: list[dict[str, Any]], validation: ValidationReport
    ) -> list[dict[str, Any]]:
        """Overwrite each finding's classification with the validator's verdict."""
        by_id = {v.finding_id: v for v in validation.findings}
        out: list[dict[str, Any]] = []
        for finding in findings:
            verdict = by_id.get(str(finding.get("finding_id")))
            merged = dict(finding)
            if verdict is not None:
                merged["original_classification"] = verdict.original_classification.value
                merged["classification"] = verdict.final_classification.value
                merged["validation_status"] = verdict.status.value
                merged["validation_notes"] = verdict.notes
                merged["evidence_chunk_ids"] = verdict.resolved_evidence_ids
            out.append(merged)
        return out

    async def _persist(
        self,
        *,
        analysis_id: str,
        status: AnalysisStatus,
        failure: str | None,
        agent_results: list[AgentResult],
        validated_findings: list[dict[str, Any]],
        evidence_pool: list[dict[str, Any]],
        validation: ValidationReport | None,
        metrics: Any,
        report: Any,
        plan: Any,
    ) -> None:
        async with session_scope() as session:
            analysis = await session.get(Analysis, analysis_id)
            if analysis is None:
                return

            for result in agent_results:
                session.add(AgentRun(**build_agent_run_row(analysis_id, result)))

            evidence_row_ids: dict[str, str] = {}
            for item in evidence_pool:
                row_id = new_id()
                evidence_row_ids[item["chunk_id"]] = row_id
                session.add(
                    EvidenceItem(
                        id=row_id,
                        analysis_id=analysis_id,
                        document_id=item.get("document_id"),
                        chunk_id=item.get("chunk_id"),
                        document_name=item.get("document_name") or "(unknown)",
                        page_number=item.get("page_number"),
                        section=item.get("section"),
                        quoted_text=item.get("quoted_text") or "",
                        relevance_score=item.get("relevance_score"),
                        resolved=bool(item.get("resolved")),
                    )
                )

            for finding in validated_findings:
                session.add(
                    AnalysisFinding(
                        id=new_id(),
                        analysis_id=analysis_id,
                        source_agent=finding.get("source_agent", "unknown"),
                        category=finding.get("category", "other"),
                        severity=finding.get("severity"),
                        finding=finding.get("finding", ""),
                        rationale=finding.get("rationale"),
                        evidence_ids=[
                            evidence_row_ids[c]
                            for c in (finding.get("evidence_chunk_ids") or [])
                            if c in evidence_row_ids
                        ],
                        confidence=finding.get("confidence"),
                        classification=finding.get("classification", "UNCERTAIN"),
                        validation_status=finding.get("validation_status"),
                        validation_notes=finding.get("validation_notes"),
                        original_classification=finding.get("original_classification"),
                    )
                )

            analysis.status = status
            analysis.completed_at = utcnow()
            analysis.error = failure
            analysis.grounding_score = metrics.grounding_score
            analysis.prompt_tokens = metrics.prompt_tokens
            analysis.completion_tokens = metrics.completion_tokens
            analysis.total_tokens = metrics.total_tokens
            analysis.estimated_cost = metrics.estimated_cost
            analysis.duration_seconds = metrics.total_duration_seconds
            analysis.sequential_estimate_seconds = metrics.sequential_estimate_seconds
            analysis.metrics = metrics.model_dump(mode="json")
            analysis.plan = plan.model_dump(mode="json") if plan is not None else None

            if report is not None:
                analysis.report = report.model_dump(mode="json")
                analysis.overall_impact = str(getattr(report, "overall_impact", "") or "") or None
                analysis.confidence = getattr(report, "confidence", None)

            if validation is not None:
                validation_payload = validation.model_dump(mode="json")
                merged = dict(analysis.metrics or {})
                merged["validation"] = validation_payload
                analysis.metrics = merged


class OrchestrationFailure(RuntimeError):
    """A critical agent failed; the analysis cannot produce a trustworthy report."""
