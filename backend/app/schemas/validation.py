"""Result types for the deterministic validation layer."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.enums import Classification, ValidationStatus


class CheckResult(BaseModel):
    check: str
    passed: bool
    detail: str = ""


class FindingValidation(BaseModel):
    finding_id: str
    source_agent: str
    finding: str
    status: ValidationStatus
    original_classification: Classification
    final_classification: Classification
    downgraded: bool = False
    cited_evidence_ids: list[str] = Field(default_factory=list)
    resolved_evidence_ids: list[str] = Field(default_factory=list)
    unresolved_evidence_ids: list[str] = Field(default_factory=list)
    checks: list[CheckResult] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ValidationReport(BaseModel):
    """Everything the validator concluded, all of it computed in Python."""

    findings: list[FindingValidation] = Field(default_factory=list)

    total_findings: int = 0
    validated_finding_count: int = 0
    partially_validated_count: int = 0
    unsupported_claim_count: int = 0
    downgraded_count: int = 0

    total_citations: int = 0
    resolved_citations: int = 0
    unresolved_citations: int = 0

    grounding_score: float = 0.0
    citation_coverage: float = 0.0
    evidence_validation_rate: float = 0.0

    # True when there was nothing to validate. Scores are 0.0 in that case rather
    # than a flattering 1.0 from dividing zero by zero.
    no_findings: bool = False
    summary: str = ""
    key_gaps: list[str] = Field(default_factory=list)
