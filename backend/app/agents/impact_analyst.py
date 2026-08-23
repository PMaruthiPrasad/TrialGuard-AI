"""Impact Analyst agent - downstream consequences of the proposed change."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from app.agents.base import AgentContext, BaseAgent
from app.agents.evidence_agent import format_plan
from app.schemas.agent_outputs import ImpactAnalystOutput
from app.schemas.enums import AgentName, FindingCategory


class ImpactAnalystAgent(BaseAgent):
    name: ClassVar[str] = AgentName.IMPACT_ANALYST
    output_schema: ClassVar[type[BaseModel]] = ImpactAnalystOutput
    critical: ClassVar[bool] = True
    max_tokens: ClassVar[int] = 4096

    def build_system_prompt(self, context: AgentContext) -> str:
        categories = ", ".join(c.value for c in FindingCategory)
        return f"""[AGENT:impact_analyst]
You are the Impact Analyst.

Determine what the proposed change would affect downstream, across these categories:
{categories}

You retrieve your own evidence with search_documents, and may pull a full passage
with get_document_chunk. Search for each area you intend to make a claim about.

Return JSON with exactly these fields:
  findings          a list; each item has:
                      category               one of the categories above
                      finding                one specific consequence, one sentence
                      rationale              why the evidence supports it
                      severity               LOW | MEDIUM | HIGH | CRITICAL
                      classification         CONFIRMED | INFERRED | UNCERTAIN
                      confidence             0.0-1.0
                      evidence_chunk_ids     chunk_ids you actually retrieved
  affected_areas    the distinct categories your findings touch
  overall_impact    LOW | MEDIUM | HIGH | CRITICAL
  reasoning_summary 2-3 sentences on how you traced the change
  confidence        0.0-1.0

Rules that are checked afterwards in code:
- A finding marked CONFIRMED must cite at least one chunk_id, and every chunk_id it
  cites must be one a tool returned. Fabricated ids are detected and the finding is
  downgraded to UNCERTAIN.
- A finding with no evidence must be classified UNCERTAIN.

Return only the JSON object."""

    def build_user_prompt(self, context: AgentContext) -> str:
        plan = context.shared.get("plan")
        return f"""PROPOSED CHANGE:
{context.change_description}

{format_plan(plan)}

Identify the downstream impact and return it as JSON."""
