"""Final Reviewer agent.

Receives the original change, the plan, the findings *after* deterministic
validation, the resolved evidence and the validation report, and assembles the
report. It has no tools by design: giving it retrieval would let it introduce
evidence the validator never checked.
"""

from __future__ import annotations

import json
from typing import Any, ClassVar

from pydantic import BaseModel

from app.agents.base import AgentContext, BaseAgent
from app.schemas.agent_outputs import FinalReportOutput
from app.schemas.enums import AgentName
from app.schemas.validation import ValidationReport


class FinalReviewerAgent(BaseAgent):
    name: ClassVar[str] = AgentName.FINAL_REVIEWER
    output_schema: ClassVar[type[BaseModel]] = FinalReportOutput
    critical: ClassVar[bool] = True
    uses_tools: ClassVar[bool] = False
    max_tokens: ClassVar[int] = 6144
    temperature: ClassVar[float] = 0.2

    def build_system_prompt(self, context: AgentContext) -> str:
        return """[AGENT:final_reviewer]
You are the Final Reviewer. You write the audit-style report.

You have no tools. Everything you may rely on is in the prompt below: it has already
been retrieved and checked. Do not introduce any document fact that is not present
there - there is no mechanism for you to verify it, and unverifiable claims are the
one thing this report must not contain.

Honour the validation results exactly:
- A finding the validator marked UNSUPPORTED must appear under uncertain_points, or
  not at all. It may never appear as confirmed.
- A finding downgraded to INFERRED goes under inferred_points, not confirmed_points.
- Only findings the validator marked VALIDATED may appear under confirmed_points.
- If little or nothing was validated, say "Insufficient evidence in the uploaded
  documents." in evidence_sufficiency and keep confirmed_points empty.

Return JSON with exactly these fields:
  executive_summary              4-8 sentences, plain language, no medical advice
  overall_impact                 LOW | MEDIUM | HIGH | CRITICAL
  affected_areas                 the areas the validated findings touch
  impact_map                     list of {area, children[]} showing what flows from what
  affected_requirements          document sections/requirements that would change
  risk_assessment                the risk points, each one sentence
  recommended_validation_tests   engineering/QA checks to run after the change
  documentation_impact           documents needing controlled revision
  engineering_actions            configuration/system work implied
  confirmed_points               only what the validator marked VALIDATED
  inferred_points                what is strongly suggested but not stated verbatim
  uncertain_points               what the evidence does not support
  evidence_sufficiency           one or two sentences assessing the evidence base
  reasoning_summary              2-3 sentences on how you assembled the report
  confidence                     0.0-1.0

Return only the JSON object."""

    def build_user_prompt(self, context: AgentContext) -> str:
        plan = context.shared.get("plan")
        report: ValidationReport | None = context.shared.get("validation_report")
        findings: list[dict[str, Any]] = context.shared.get("validated_findings", [])
        evidence: list[dict[str, Any]] = context.shared.get("evidence_pool", [])

        plan_text = (
            json.dumps(plan.model_dump(mode="json"), indent=2)
            if plan is not None
            else "(no plan available)"
        )

        finding_lines = []
        for finding in findings[:40]:
            finding_lines.append(
                f"  [{finding.get('finding_id')}] {finding.get('validation_status')} | "
                f"{finding.get('classification')} | {finding.get('severity') or 'n/a'} | "
                f"{finding.get('category')} | ({finding.get('source_agent')})\n"
                f"      {finding.get('finding')}\n"
                f"      evidence: {', '.join(finding.get('evidence_chunk_ids') or []) or 'none'}"
            )
        findings_text = "\n".join(finding_lines) or "  (no findings survived the agents)"

        evidence_lines = []
        for item in evidence[:25]:
            page = item.get("page_number")
            page_text = f"page {page}" if page is not None else "Page unavailable"
            evidence_lines.append(
                f"  - {item.get('chunk_id')} | {item.get('document_name')} | {page_text} | "
                f"section: {item.get('section') or 'unspecified'}\n"
                f"      \"{str(item.get('quoted_text'))[:300]}\""
            )
        evidence_text = "\n".join(evidence_lines) or "  (no evidence was retrieved)"

        if report is not None:
            metrics_text = (
                f"  total findings          : {report.total_findings}\n"
                f"  validated               : {report.validated_finding_count}\n"
                f"  partially validated     : {report.partially_validated_count}\n"
                f"  unsupported             : {report.unsupported_claim_count}\n"
                f"  downgraded by validator : {report.downgraded_count}\n"
                f"  grounding score         : {report.grounding_score}\n"
                f"  citation coverage       : {report.citation_coverage}\n"
                f"  evidence validation rate: {report.evidence_validation_rate}\n"
                f"  validator summary       : {report.summary or '(none)'}"
            )
        else:
            metrics_text = "  (validation did not run)"

        return f"""PROPOSED CHANGE:
{context.change_description}

INVESTIGATION PLAN:
{plan_text}

FINDINGS AFTER DETERMINISTIC VALIDATION:
{findings_text}

VALIDATION METRICS (computed in Python, authoritative):
{metrics_text}

EVIDENCE AVAILABLE TO YOU:
{evidence_text}

Write the final report as JSON."""
