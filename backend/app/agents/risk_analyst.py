"""Risk & Compliance Analyst agent.

Identifies process, documentation, configuration and compliance exposure created by
the proposed change. It assesses *documentation and process* risk only - it makes no
clinical or patient-safety determination.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from app.agents.base import AgentContext, BaseAgent
from app.agents.evidence_agent import format_plan
from app.schemas.agent_outputs import RiskAnalystOutput
from app.schemas.enums import AgentName, FindingCategory


class RiskAnalystAgent(BaseAgent):
    name: ClassVar[str] = AgentName.RISK_ANALYST
    output_schema: ClassVar[type[BaseModel]] = RiskAnalystOutput
    critical: ClassVar[bool] = False
    max_tokens: ClassVar[int] = 4096

    def build_system_prompt(self, context: AgentContext) -> str:
        categories = ", ".join(c.value for c in FindingCategory)
        return f"""[AGENT:risk_analyst]
You are the Risk & Compliance Analyst.

Identify risk that the proposed change introduces to documentation, process,
system configuration and compliance activities. You assess documentation and
process risk only - never clinical or patient safety outcomes.

Categories available: {categories}

You retrieve your own evidence with search_documents, and may pull a full passage
with get_document_chunk.

Return JSON with exactly these fields:
  findings          a list; each item has:
                      category               one of the categories above
                      finding                one specific risk, one sentence
                      rationale              why the evidence supports it
                      severity               LOW | MEDIUM | HIGH | CRITICAL
                      classification         CONFIRMED | INFERRED | UNCERTAIN
                      confidence             0.0-1.0
                      evidence_chunk_ids     chunk_ids you actually retrieved
  highest_severity  the maximum severity across your findings
  reasoning_summary 2-3 sentences on how you assessed exposure
  confidence        0.0-1.0

The distinction between CONFIRMED and INFERRED is enforced in code afterwards:
a CONFIRMED risk must cite chunk_ids that all resolve to stored passages, otherwise
it is downgraded. A risk you reason about from general process knowledge, with no
supporting passage, is INFERRED at best and UNCERTAIN if you cite nothing.

Return only the JSON object."""

    def build_user_prompt(self, context: AgentContext) -> str:
        plan = context.shared.get("plan")
        return f"""PROPOSED CHANGE:
{context.change_description}

{format_plan(plan)}

Identify the risk and compliance exposure and return it as JSON."""
