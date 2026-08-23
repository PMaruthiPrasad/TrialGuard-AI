"""Shared vocabulary used by the ORM, the agents and the API."""

from __future__ import annotations

from enum import StrEnum


class DocumentStatus(StrEnum):
    UPLOADED = "UPLOADED"
    EXTRACTING = "EXTRACTING"
    INDEXING = "INDEXING"
    INDEXED = "INDEXED"
    FAILED = "FAILED"


class AnalysisStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    DEGRADED = "DEGRADED"   # finished, but a non-critical agent failed
    FAILED = "FAILED"


class AgentStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    SKIPPED = "SKIPPED"


class ImpactLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Classification(StrEnum):
    """How well a finding is backed by retrieved document evidence."""

    CONFIRMED = "CONFIRMED"    # directly supported by a resolvable quoted chunk
    INFERRED = "INFERRED"      # strongly suggested, not explicitly stated
    UNCERTAIN = "UNCERTAIN"    # evidence insufficient


class ValidationStatus(StrEnum):
    VALIDATED = "VALIDATED"
    PARTIALLY_VALIDATED = "PARTIALLY_VALIDATED"
    UNSUPPORTED = "UNSUPPORTED"


class FindingCategory(StrEnum):
    ELIGIBILITY = "eligibility"
    STUDY_PROCEDURES = "study_procedures"
    ENDPOINTS = "endpoints"
    DATA_COLLECTION = "data_collection"
    ANALYSIS = "analysis"
    OPERATIONAL_WORKFLOW = "operational_workflow"
    DOCUMENTATION = "documentation"
    SYSTEM_CONFIGURATION = "system_configuration"
    REGULATORY_COMPLIANCE = "regulatory_compliance"
    SAFETY_MONITORING = "safety_monitoring"
    OTHER = "other"


class EventType(StrEnum):
    EXECUTION_STARTED = "execution_started"
    AGENT_STARTED = "agent_started"
    TOOL_CALLED = "tool_called"
    TOOL_COMPLETED = "tool_completed"
    TOOL_DENIED = "tool_denied"
    AGENT_RETRY = "agent_retry"
    AGENT_COMPLETED = "agent_completed"
    AGENT_FAILED = "agent_failed"
    VALIDATION_COMPLETED = "validation_completed"
    ANALYSIS_COMPLETED = "analysis_completed"
    ANALYSIS_FAILED = "analysis_failed"


class AgentName(StrEnum):
    PLANNER = "planner"
    DOCUMENT_EVIDENCE = "document_evidence"
    IMPACT_ANALYST = "impact_analyst"
    RISK_ANALYST = "risk_analyst"
    EVIDENCE_VALIDATOR = "evidence_validator"
    FINAL_REVIEWER = "final_reviewer"


AGENT_DISPLAY_NAMES: dict[str, str] = {
    AgentName.PLANNER: "Planner",
    AgentName.DOCUMENT_EVIDENCE: "Evidence Agent",
    AgentName.IMPACT_ANALYST: "Impact Analyst",
    AgentName.RISK_ANALYST: "Risk Analyst",
    AgentName.EVIDENCE_VALIDATOR: "Evidence Validator",
    AgentName.FINAL_REVIEWER: "Final Reviewer",
}

PAGE_UNAVAILABLE = "Page unavailable"
