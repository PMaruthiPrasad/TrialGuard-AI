"""Run a complete analysis from the command line, without the HTTP layer.

Useful as a smoke test and as a way to demonstrate the whole workflow offline:

    python scripts/demo_analysis.py
    LLM_PROVIDER=vertex_ai python scripts/demo_analysis.py

It ingests the sample corpus, runs the six agents, and prints the execution
timeline, validation verdicts and the resulting report.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

DEFAULT_CHANGE = (
    "Change the study inclusion age range from 18-65 years to 18-75 years."
)


async def main() -> int:
    from app.config import get_settings
    from app.database.init_db import init_db
    from app.database.session import dispose_engine, session_scope
    from app.logging_config import configure_logging
    from app.services.analysis_service import AnalysisService
    from app.services.document_service import DocumentService, UploadRejected

    configure_logging(os.environ.get("LOG_LEVEL", "WARNING"), json_output=False)
    settings = get_settings()
    await init_db()

    print("=" * 78)
    print("TrialGuard AI - demo analysis")
    print("=" * 78)
    print(f"provider : {settings.effective_provider}")
    print(f"database : {'sqlite' if settings.is_sqlite else 'postgresql'}")
    print(f"embedder : {settings.resolved_embedding_provider()} (dim {settings.embedding_dim})")
    print()

    # -- ingest ---------------------------------------------------------------
    doc_service = DocumentService()
    sample_dir = ROOT / "data" / "sample"
    files = sorted(
        p
        for p in sample_dir.iterdir()
        if p.suffix.lower() in {".md", ".txt", ".pdf", ".docx"}
    )

    print(f"Ingesting {len(files)} sample document(s):")
    async with session_scope() as session:
        existing = {d.file_hash for d in await doc_service.list_documents(session)}

    for path in files:
        data = path.read_bytes()
        import hashlib

        if hashlib.sha256(data).hexdigest() in existing:
            print(f"  - {path.name:28} already indexed, skipping")
            continue
        try:
            async with session_scope() as session:
                result = await doc_service.ingest(session, path.name, data)
                pages = result.page_count if result.page_count is not None else "n/a"
                print(
                    f"  - {path.name:28} {result.chunk_count:3} chunks, pages: {pages}"
                )
        except UploadRejected as exc:
            print(f"  - {path.name:28} REJECTED: {exc}")

    # -- analyse --------------------------------------------------------------
    change = os.environ.get("CHANGE_DESCRIPTION", DEFAULT_CHANGE)
    print(f"\nProposed change:\n  {change}\n")

    service = AnalysisService()
    async with session_scope() as session:
        ok, reason = await service.validate_document_scope(session, None)
        if not ok:
            print(f"cannot run: {reason}")
            return 1
        analysis = await service.create(session, change)
        analysis_id = analysis.id

    print("Running agents...\n")
    await service.run_now(analysis_id)

    # -- report ---------------------------------------------------------------
    async with session_scope() as session:
        analysis = await service.get(session, analysis_id)
        runs = await service.get_agent_runs(session, analysis_id)
        events = await service.get_events(session, analysis_id)
        findings = await service.get_findings(session, analysis_id)
        evidence = await service.get_evidence(session, analysis_id)

    assert analysis is not None
    print("-" * 78)
    print("EXECUTION TIMELINE")
    print("-" * 78)
    for event in events:
        agent = f"[{event.agent_name}]" if event.agent_name else ""
        print(f"  {event.timestamp.strftime('%H:%M:%S.%f')[:-3]}  {agent:22} {event.message}")

    print()
    print("-" * 78)
    print("AGENTS")
    print("-" * 78)
    print(f"  {'agent':22} {'status':9} {'dur(s)':>8} {'tokens':>8} {'conf':>6}  tools")
    for run in runs:
        tools = ", ".join(t.get("tool", "") for t in (run.tool_calls or [])) or "-"
        conf = f"{run.confidence:.2f}" if run.confidence is not None else "-"
        print(
            f"  {run.display_name:22} {run.status:9} {run.duration_seconds or 0:8.2f} "
            f"{run.total_tokens:8} {conf:>6}  {tools}"
        )

    metrics = analysis.metrics or {}
    validation = metrics.get("validation", {})
    print()
    print("-" * 78)
    print("VALIDATION AND METRICS  (computed in Python, not by a model)")
    print("-" * 78)
    print(f"  grounding score          : {metrics.get('grounding_score')}")
    print(f"  citation coverage        : {metrics.get('citation_coverage')}")
    print(f"  evidence validation rate : {metrics.get('evidence_validation_rate')}")
    print(f"  validated findings       : {metrics.get('validated_finding_count')}")
    print(f"  unsupported claims       : {metrics.get('unsupported_claim_count')}")
    print(f"  downgraded by validator  : {metrics.get('downgraded_finding_count')}")
    print(f"  agent success rate       : {metrics.get('agent_success_rate')}")
    print(f"  wall clock               : {metrics.get('total_duration_seconds')}s")
    print(f"  sequential estimate      : {metrics.get('sequential_estimate_seconds')}s")
    print(f"  parallel time saved      : {metrics.get('parallel_time_saved_seconds')}s")
    print(f"  total tokens             : {metrics.get('total_tokens')}")
    cost = metrics.get("estimated_cost")
    print(f"  estimated cost           : {'Cost unavailable' if cost is None else f'${cost}'}")

    print()
    print("-" * 78)
    print(f"FINDINGS ({len(findings)})")
    print("-" * 78)
    for finding in findings:
        print(
            f"  [{finding.validation_status:20}] {finding.classification:9} "
            f"{finding.severity or '-':8} {finding.category}"
        )
        print(f"      {finding.finding[:100]}")
        if finding.original_classification != finding.classification:
            print(
                f"      ^ downgraded from {finding.original_classification} "
                f"by deterministic validation"
            )

    print()
    print("-" * 78)
    print(f"EVIDENCE ({len(evidence)} cited, {sum(1 for e in evidence if e.resolved)} resolved)")
    print("-" * 78)
    for item in evidence[:8]:
        page = f"Page {item.page_number}" if item.page_number is not None else "Page unavailable"
        print(f"  {item.document_name} | {page} | {item.section or 'no section'}")
        print(f"      \"{item.quoted_text[:110].strip()}...\"")

    report = analysis.report or {}
    print()
    print("-" * 78)
    print("FINAL REPORT")
    print("-" * 78)
    print(f"  status         : {analysis.status}")
    print(f"  overall impact : {analysis.overall_impact}")
    print(f"  confidence     : {analysis.confidence}")
    print(f"\n  Executive summary:\n    {str(report.get('executive_summary', ''))[:600]}")
    print(f"\n  Evidence sufficiency: {report.get('evidence_sufficiency')}")
    print(f"  Confirmed points: {len(report.get('confirmed_points') or [])}")
    print(f"  Inferred points : {len(report.get('inferred_points') or [])}")
    print(f"  Uncertain points: {len(report.get('uncertain_points') or [])}")

    await dispose_engine()
    return 0 if analysis.status in ("COMPLETED", "DEGRADED") else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
