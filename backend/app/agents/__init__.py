"""Specialised agents and their registry."""

from app.agents.base import AgentContext, AgentResult, BaseAgent
from app.agents.evidence_agent import DocumentEvidenceAgent
from app.agents.evidence_validator import EvidenceValidatorAgent
from app.agents.final_reviewer import FinalReviewerAgent
from app.agents.impact_analyst import ImpactAnalystAgent
from app.agents.planner import PlannerAgent
from app.agents.risk_analyst import RiskAnalystAgent
from app.schemas.enums import AgentName

AGENT_REGISTRY: dict[str, type[BaseAgent]] = {
    AgentName.PLANNER: PlannerAgent,
    AgentName.DOCUMENT_EVIDENCE: DocumentEvidenceAgent,
    AgentName.IMPACT_ANALYST: ImpactAnalystAgent,
    AgentName.RISK_ANALYST: RiskAnalystAgent,
    AgentName.EVIDENCE_VALIDATOR: EvidenceValidatorAgent,
    AgentName.FINAL_REVIEWER: FinalReviewerAgent,
}

__all__ = [
    "AGENT_REGISTRY",
    "AgentContext",
    "AgentResult",
    "BaseAgent",
    "PlannerAgent",
    "DocumentEvidenceAgent",
    "ImpactAnalystAgent",
    "RiskAnalystAgent",
    "EvidenceValidatorAgent",
    "FinalReviewerAgent",
]
