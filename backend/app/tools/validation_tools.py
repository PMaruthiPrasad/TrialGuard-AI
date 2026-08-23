"""Validation tools.

These expose the deterministic checks to the Evidence Validator agent. The agent can
*read* the verdicts but cannot change them - the values come from
``app.validation.deterministic`` and are recomputed by the orchestrator regardless of
what the model says about them.
"""

from __future__ import annotations

from typing import Any

from app.tools.document_tools import ToolContext
from app.tools.registry import ToolSpec
from app.validation.deterministic import run_deterministic_check, validate_findings


async def validate_evidence(
    *, context: ToolContext, chunk_ids: list[str] | None = None, **_: Any
) -> dict[str, Any]:
    """Check whether cited chunk ids resolve to stored chunks."""
    if not chunk_ids:
        return {"error": "chunk_ids must be a non-empty list", "checked": 0}
    ids = [str(c) for c in chunk_ids][:50]

    records = await context.retriever.get_chunks(context.session, ids)
    resolved: list[dict[str, Any]] = []
    unresolved: list[str] = []
    for chunk_id in ids:
        record = records.get(chunk_id)
        if record is None:
            unresolved.append(chunk_id)
            continue
        resolved.append(
            {
                "chunk_id": record.chunk_id,
                "document_name": record.document_name,
                "page_number": record.page_number,
                "section": record.section,
                "excerpt": record.text[:300],
            }
        )
    return {
        "checked": len(ids),
        "resolved_count": len(resolved),
        "unresolved_count": len(unresolved),
        "resolved": resolved,
        "unresolved_chunk_ids": unresolved,
        "note": (
            "Unresolved citations cannot support a finding. Any finding relying on "
            "them will be downgraded automatically."
        ),
    }


async def run_deterministic_check_tool(
    *, context: ToolContext, finding_ids: list[str] | None = None, **_: Any
) -> dict[str, Any]:
    """Run the Python checks over this analysis's findings and return the verdicts."""
    findings = context.findings
    if finding_ids:
        wanted = {str(f) for f in finding_ids}
        findings = [f for f in findings if str(f.get("finding_id")) in wanted]

    if not findings:
        return {
            "total_findings": 0,
            "note": "No findings were available to check.",
            "results": [],
        }

    cited: list[str] = []
    for finding in findings:
        cited.extend(str(c) for c in (finding.get("evidence_chunk_ids") or []))
    records = await context.retriever.get_chunks(context.session, cited)

    report = validate_findings(findings, records)
    return {
        "total_findings": report.total_findings,
        "validated_finding_count": report.validated_finding_count,
        "partially_validated_count": report.partially_validated_count,
        "unsupported_claim_count": report.unsupported_claim_count,
        "grounding_score": report.grounding_score,
        "citation_coverage": report.citation_coverage,
        "evidence_validation_rate": report.evidence_validation_rate,
        "results": [
            {
                "finding_id": v.finding_id,
                "status": v.status.value,
                "original_classification": v.original_classification.value,
                "final_classification": v.final_classification.value,
                "downgraded": v.downgraded,
                "unresolved_evidence_ids": v.unresolved_evidence_ids,
                "checks": [
                    {"check": c.check, "passed": c.passed, "detail": c.detail} for c in v.checks
                ],
            }
            for v in report.findings
        ],
        "note": (
            "These verdicts are computed in Python and are authoritative. Summarise "
            "them; do not restate them differently."
        ),
    }


# Re-exported so tests can call the pure function directly.
__all__ = ["validate_evidence", "run_deterministic_check_tool", "run_deterministic_check"]


VALIDATION_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="validate_evidence",
        description=(
            "Verify that a list of cited chunk_ids resolve to real stored chunks. "
            "Returns which resolved (with document, page and section) and which did not."
        ),
        parameters={
            "type": "object",
            "properties": {
                "chunk_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Chunk ids to verify.",
                }
            },
            "required": ["chunk_ids"],
        },
        handler=validate_evidence,
    ),
    ToolSpec(
        name="run_deterministic_check",
        description=(
            "Run the deterministic Python validation over the findings of this "
            "analysis. Returns per-finding validation status, grounding score, "
            "citation coverage and evidence validation rate. These values are "
            "authoritative and are not negotiable."
        ),
        parameters={
            "type": "object",
            "properties": {
                "finding_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional subset of finding ids; omit to check all.",
                }
            },
        },
        handler=run_deterministic_check_tool,
    ),
)
