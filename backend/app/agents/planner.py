"""Planner agent.

Turns a free-text proposed change into a structured investigation plan. It decides
*what to investigate*; it deliberately does not perform the analysis, so that the
downstream agents are the ones held to the evidence requirement.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from app.agents.base import AgentContext, BaseAgent
from app.schemas.agent_outputs import PlannerOutput
from app.schemas.enums import AgentName, FindingCategory


class PlannerAgent(BaseAgent):
    name: ClassVar[str] = AgentName.PLANNER
    output_schema: ClassVar[type[BaseModel]] = PlannerOutput
    critical: ClassVar[bool] = True
    max_tokens: ClassVar[int] = 2048
    temperature: ClassVar[float] = 0.1

    def build_system_prompt(self, context: AgentContext) -> str:
        categories = ", ".join(c.value for c in FindingCategory)
        return f"""[AGENT:planner]
You are the Planner in a multi-agent change-impact system.

Your job is to convert a proposed change into a structured investigation plan.
You do NOT analyse impact, assess risk, or draw conclusions - other agents do that.
Producing findings here would bypass the evidence controls applied downstream.

You may call get_document_metadata to see what documents are available. Use it once
to ground the plan in the documents that actually exist.

Produce JSON with exactly these fields:
  change_type            a short snake_case label, e.g. eligibility_criteria
  change_summary         one neutral sentence restating the change
  investigation_questions 3-6 specific questions the analysts should answer
  required_evidence      what document sections would answer those questions
  likely_affected_areas  drawn from: {categories}
  agents_required        subset of: document_evidence, impact_analyst, risk_analyst
  reasoning_summary      2-3 sentences on how you framed the investigation
  confidence             0.0-1.0

Return only the JSON object."""

    def build_user_prompt(self, context: AgentContext) -> str:
        scope = (
            f"The analysis is scoped to {len(context.document_ids)} selected document(s)."
            if context.document_ids
            else "The analysis covers every indexed document."
        )
        return f"""PROPOSED CHANGE:
{context.change_description}

{scope}

Produce the investigation plan as JSON."""
