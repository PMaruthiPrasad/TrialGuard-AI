"""Request and response models for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.agent_outputs import FinalReportOutput, PlannerOutput
from app.schemas.enums import PAGE_UNAVAILABLE
from app.schemas.validation import ValidationReport

# --------------------------------------------------------------------- health


class HealthResponse(BaseModel):
    status: str
    app_env: str
    database: str
    database_reachable: bool
    provider: dict[str, Any]
    version: str = "0.1.0"


class ConfigResponse(BaseModel):
    """Non-secret runtime configuration. No key or credential is ever returned."""

    requested_provider: str
    active_provider: str
    active_model: str
    fell_back_to_mock: bool
    availability: dict[str, bool]
    embedding_provider: str
    embedding_dim: int
    max_upload_size_mb: int
    supported_file_types: list[str]


# ------------------------------------------------------------------ documents


class DocumentResponse(BaseModel):
    id: str
    filename: str
    document_type: str
    page_count: int | None
    chunk_count: int
    status: str
    file_hash: str
    file_size_bytes: int
    upload_timestamp: datetime
    indexed_at: datetime | None
    error: str | None = None
    sections: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def page_display(self) -> str:
        return str(self.page_count) if self.page_count is not None else PAGE_UNAVAILABLE


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
    count: int


class UploadResponse(BaseModel):
    document: DocumentResponse
    chunk_count: int
    warnings: list[str] = Field(default_factory=list)
    duplicate_of: str | None = None


# ------------------------------------------------------------------- analyses


class CreateAnalysisRequest(BaseModel):
    change_description: str = Field(
        min_length=10,
        max_length=4000,
        description="The proposed clinical trial document or process change.",
    )
    document_ids: list[str] | None = Field(
        default=None,
        description="Optional subset of documents to analyse. Omit to use all indexed documents.",
    )

    @field_validator("change_description")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 10:
            raise ValueError("change_description must be at least 10 characters of real text")
        return cleaned

    @field_validator("document_ids")
    @classmethod
    def _dedupe(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        unique = list(dict.fromkeys(v.strip() for v in value if v and v.strip()))
        if len(unique) > 50:
            raise ValueError("At most 50 documents can be analysed at once")
        return unique or None


class EvidenceResponse(BaseModel):
    id: str
    chunk_id: str | None
    document_id: str | None
    document_name: str
    page_number: int | None
    page_display: str
    section: str | None
    quoted_text: str
    relevance_score: float | None
    resolved: bool


class FindingResponse(BaseModel):
    id: str
    source_agent: str
    category: str
    severity: str | None
    finding: str
    rationale: str | None
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float | None
    classification: str
    original_classification: str | None
    validation_status: str | None
    validation_notes: list[str] = Field(default_factory=list)


class ToolCallResponse(BaseModel):
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: str
    duration_seconds: float
    result_summary: str = ""


class AgentRunResponse(BaseModel):
    id: str
    agent_name: str
    display_name: str
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None
    provider: str | None
    model: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost: float | None
    confidence: float | None
    retries: int
    error: str | None
    tool_calls: list[ToolCallResponse] = Field(default_factory=list)
    reasoning_summary: str | None = None
    output: dict[str, Any] | None = None


class EventResponse(BaseModel):
    id: str
    sequence: int
    timestamp: datetime
    event_type: str
    agent_name: str | None
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class AnalysisSummaryResponse(BaseModel):
    id: str
    created_at: datetime
    completed_at: datetime | None
    change_description: str
    status: str
    overall_impact: str | None
    grounding_score: float | None
    confidence: float | None
    provider: str | None
    model: str | None
    total_tokens: int
    estimated_cost: float | None
    cost_available: bool = True
    duration_seconds: float | None
    document_ids: list[str] = Field(default_factory=list)
    error: str | None = None


class AnalysisDetailResponse(AnalysisSummaryResponse):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    sequential_estimate_seconds: float | None = None
    plan: PlannerOutput | None = None
    report: FinalReportOutput | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    validation: ValidationReport | None = None
    agent_runs: list[AgentRunResponse] = Field(default_factory=list)
    findings: list[FindingResponse] = Field(default_factory=list)
    evidence: list[EvidenceResponse] = Field(default_factory=list)


class AnalysisListResponse(BaseModel):
    analyses: list[AnalysisSummaryResponse]
    count: int


class EventListResponse(BaseModel):
    events: list[EventResponse]
    count: int
    analysis_status: str


class AgentRunListResponse(BaseModel):
    agents: list[AgentRunResponse]
    count: int


class EvidenceListResponse(BaseModel):
    evidence: list[EvidenceResponse]
    count: int
    resolved_count: int


class ReportResponse(BaseModel):
    analysis_id: str
    status: str
    change_description: str
    generated_at: datetime | None
    overall_impact: str | None
    grounding_score: float | None
    confidence: float | None
    report: FinalReportOutput | None
    findings: list[FindingResponse] = Field(default_factory=list)
    evidence: list[EvidenceResponse] = Field(default_factory=list)
    validation: ValidationReport | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    disclaimer: str = (
        "Engineering and documentation impact analysis only. This is not medical "
        "advice and contains no clinical or patient-specific recommendation."
    )


class OverviewResponse(BaseModel):
    total_documents: int
    indexed_documents: int
    total_analyses: int
    completed_analyses: int
    average_grounding_score: float | None
    average_agent_success_rate: float | None
    total_tokens: int
    total_estimated_cost: float | None


class ErrorResponse(BaseModel):
    detail: str
    error_type: str = "error"
