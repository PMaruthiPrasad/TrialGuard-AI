"""Structured output contracts for each agent.

Every agent must return JSON that validates against its schema. Validation failure
is treated as an agent error - a free-text answer is never accepted in its place.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.schemas.enums import Classification, ImpactLevel, Severity


def _flatten_to_text(value: Any) -> str:
    """Render a model-supplied object as one readable line.

    Used only for ``list[str]`` fields. It preserves the content rather than
    discarding it, which matters because these strings are shown in the report.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        parts = [f"{k}: {_flatten_to_text(v)}" for k, v in value.items() if v not in (None, "")]
        return " - ".join(parts)
    if isinstance(value, list):
        return "; ".join(_flatten_to_text(v) for v in value)
    return str(value)


class LenientListModel(BaseModel):
    """Base that normalises the shapes real models actually return.

    Two things are tolerated, both observed from Gemini during testing on this
    project:

    * a bare scalar where a list was specified (``required_evidence`` came back as
      one sentence instead of a one-item list),
    * a list of objects where a list of strings was specified (the repair turn
      returned ``[{"section": ..., "reason": ...}, ...]``).

    Both are faithful readings of the intent, so they are normalised rather than
    rejected. The content is preserved, not dropped. Anything more seriously
    malformed still fails validation and the agent gets its repair turn.
    """

    @model_validator(mode="before")
    @classmethod
    def _normalise_lists(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        coerced = dict(data)
        for name, field in cls.model_fields.items():
            if name not in coerced:
                continue
            value = coerced[name]
            annotation = str(field.annotation)
            if not annotation.startswith("list["):
                continue
            if isinstance(value, (str, int, float)):
                value = [value]
            # Only flatten where plain strings were asked for; list[FindingDraft]
            # and similar nested models must keep their structure.
            if annotation.startswith("list[str]") and isinstance(value, list):
                value = [_flatten_to_text(v) for v in value if v not in (None, "")]
            coerced[name] = value
        return coerced


class FindingDraft(LenientListModel):
    """A single evidence-linked finding as produced by an analyst agent."""

    category: str = Field(description="One of the FindingCategory values")
    finding: str
    rationale: str = ""
    severity: Severity | None = None
    classification: Classification = Classification.UNCERTAIN
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    # Chunk ids exactly as returned by the search_documents tool. These are what
    # the deterministic validator resolves against the database.
    evidence_chunk_ids: list[str] = Field(default_factory=list)


class PlannerOutput(LenientListModel):
    change_type: str
    change_summary: str = ""
    investigation_questions: list[str] = Field(default_factory=list)
    required_evidence: list[str] = Field(default_factory=list)
    likely_affected_areas: list[str] = Field(default_factory=list)
    agents_required: list[str] = Field(default_factory=list)
    reasoning_summary: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class EvidenceAgentOutput(LenientListModel):
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    evidence_notes: list[str] = Field(default_factory=list)
    coverage_assessment: str = ""
    reasoning_summary: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class ImpactAnalystOutput(LenientListModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    affected_areas: list[str] = Field(default_factory=list)
    overall_impact: ImpactLevel = ImpactLevel.LOW
    reasoning_summary: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class RiskAnalystOutput(LenientListModel):
    findings: list[FindingDraft] = Field(default_factory=list)
    highest_severity: Severity = Severity.LOW
    reasoning_summary: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class ValidatorSummaryOutput(LenientListModel):
    """The validator's *verdicts* are computed in Python. The model only narrates."""

    summary: str = ""
    key_gaps: list[str] = Field(default_factory=list)


class ImpactMapNode(LenientListModel):
    area: str
    children: list[str] = Field(default_factory=list)


class FinalReportOutput(LenientListModel):
    executive_summary: str = ""
    overall_impact: ImpactLevel = ImpactLevel.LOW
    affected_areas: list[str] = Field(default_factory=list)
    impact_map: list[ImpactMapNode] = Field(default_factory=list)
    affected_requirements: list[str] = Field(default_factory=list)
    risk_assessment: list[str] = Field(default_factory=list)
    recommended_validation_tests: list[str] = Field(default_factory=list)
    documentation_impact: list[str] = Field(default_factory=list)
    engineering_actions: list[str] = Field(default_factory=list)
    confirmed_points: list[str] = Field(default_factory=list)
    inferred_points: list[str] = Field(default_factory=list)
    uncertain_points: list[str] = Field(default_factory=list)
    evidence_sufficiency: str = ""
    reasoning_summary: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


AGENT_OUTPUT_SCHEMAS: dict[str, type[BaseModel]] = {
    "planner": PlannerOutput,
    "document_evidence": EvidenceAgentOutput,
    "impact_analyst": ImpactAnalystOutput,
    "risk_analyst": RiskAnalystOutput,
    "evidence_validator": ValidatorSummaryOutput,
    "final_reviewer": FinalReportOutput,
}
