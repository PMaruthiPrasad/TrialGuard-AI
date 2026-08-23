"""Analyses, the evidence they retrieved and the findings they produced."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, JSONColumn, UTCDateTime, new_id, utcnow
from app.schemas.enums import AnalysisStatus


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    change_description: Mapped[str] = mapped_column(Text, nullable=False)
    document_ids: Mapped[list[str] | None] = mapped_column(JSONColumn, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default=AnalysisStatus.PENDING, index=True)

    overall_impact: Mapped[str | None] = mapped_column(String(16), nullable=True)
    grounding_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    sequential_estimate_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True)

    findings: Mapped[list[AnalysisFinding]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", lazy="selectin"
    )
    evidence: Mapped[list[EvidenceItem]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", lazy="selectin"
    )


class EvidenceItem(Base):
    __tablename__ = "evidence_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    chunk_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    document_name: Mapped[str] = mapped_column(String(512), nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(512), nullable=True)
    quoted_text: Mapped[str] = mapped_column(Text, nullable=False)
    relevance_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    retrieved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=True)

    analysis: Mapped[Analysis] = relationship(back_populates="evidence")


class AnalysisFinding(Base):
    __tablename__ = "analysis_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    source_agent: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    finding: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_ids: Mapped[list[str] | None] = mapped_column(JSONColumn, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification: Mapped[str] = mapped_column(String(16), nullable=False)
    validation_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    validation_notes: Mapped[list[str] | None] = mapped_column(JSONColumn, nullable=True)
    original_classification: Mapped[str | None] = mapped_column(String(16), nullable=True)

    analysis: Mapped[Analysis] = relationship(back_populates="findings")
