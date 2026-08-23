"""Document Evidence agent.

Retrieves the passages relevant to the proposed change and returns *references*,
not conclusions. It is the only agent whose product is purely evidence, which keeps
the shared evidence pool traceable to one place.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from app.agents.base import AgentContext, BaseAgent
from app.schemas.agent_outputs import EvidenceAgentOutput, PlannerOutput
from app.schemas.enums import AgentName


def format_plan(plan: PlannerOutput | None) -> str:
    if plan is None:
        return "No investigation plan is available; work directly from the change text."
    questions = "\n".join(f"  - {q}" for q in plan.investigation_questions) or "  - (none)"
    evidence = "\n".join(f"  - {e}" for e in plan.required_evidence) or "  - (none)"
    return f"""INVESTIGATION PLAN
Change type: {plan.change_type}
Summary: {plan.change_summary}
Questions to answer:
{questions}
Evidence required:
{evidence}"""


class DocumentEvidenceAgent(BaseAgent):
    name: ClassVar[str] = AgentName.DOCUMENT_EVIDENCE
    output_schema: ClassVar[type[BaseModel]] = EvidenceAgentOutput
    # Losing evidence degrades the analysis but the other agents retrieve their own,
    # so the workflow can still produce a (weaker) grounded report.
    critical: ClassVar[bool] = False
    max_tokens: ClassVar[int] = 3072

    def build_system_prompt(self, context: AgentContext) -> str:
        return """[AGENT:document_evidence]
You are the Document Evidence agent.

Your only job is to find passages in the uploaded documents that bear on the
proposed change, and to return references to them. You do not assess impact or
risk, and you do not draw conclusions.

Use search_documents to find candidate passages. Use get_document_chunk when a
snippet is truncated and you need the full text. Search more than once if the first
query misses an area the plan asks about.

Return JSON with exactly these fields:
  evidence_chunk_ids   chunk_id values, copied exactly as the tool returned them
  evidence_notes       one short note per chunk saying why it is relevant
  coverage_assessment  one or two sentences on what the evidence does and does not cover
  reasoning_summary    2-3 sentences on how you searched
  confidence           0.0-1.0

Never list a chunk_id that no tool returned. If nothing relevant was found, return
an empty list and say so in coverage_assessment.

Return only the JSON object."""

    def build_user_prompt(self, context: AgentContext) -> str:
        plan = context.shared.get("plan")
        return f"""PROPOSED CHANGE:
{context.change_description}

{format_plan(plan)}

Find and return the supporting evidence as JSON."""
