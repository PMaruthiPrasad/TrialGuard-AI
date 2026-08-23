"""Deterministic offline provider.

This is not a stub that echoes a fixed blob. It plays a different, role-appropriate
part for every agent, and - critically - the retrieval agents really do request the
``search_documents`` tool on their first turn and then cite the chunk ids that came
back. That means the offline end-to-end test exercises the tool loop, real pgvector /
sqlite retrieval, citation resolution and deterministic validation, not just plumbing.

Responses are a pure function of (agent role, conversation content), so the same
input always yields the same output.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel

from app.llm.base import (
    BaseLLMProvider,
    LLMMessage,
    LLMResponse,
    LLMUsage,
    ToolCall,
    ToolSchema,
)

MOCK_MODEL = "mock-deterministic-v1"

_CHANGE_TYPE_RULES: list[tuple[tuple[str, ...], str, list[str]]] = [
    (
        ("age", "eligib", "inclusion", "exclusion", "enrol"),
        "eligibility_criteria",
        ["eligibility", "study_procedures", "data_collection", "system_configuration"],
    ),
    (
        ("endpoint", "outcome measure", "primary efficacy"),
        "endpoint_change",
        ["endpoints", "analysis", "data_collection"],
    ),
    (
        ("visit", "schedule", "procedure", "assessment"),
        "study_procedure_change",
        ["study_procedures", "operational_workflow", "data_collection"],
    ),
    (
        ("statistic", "sample size", "power", "analysis population"),
        "statistical_change",
        ["analysis", "endpoints", "documentation"],
    ),
    (
        ("crf", "ecrf", "data field", "database", "edc"),
        "data_collection_change",
        ["data_collection", "system_configuration", "documentation"],
    ),
]


def _stable_float(seed: str, low: float, high: float) -> float:
    """Deterministic pseudo-value in [low, high] derived from a seed string."""
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    fraction = int(digest[:8], 16) / 0xFFFFFFFF
    return round(low + fraction * (high - low), 2)


def _classify_change(text: str) -> tuple[str, list[str]]:
    lowered = text.lower()
    for keywords, change_type, areas in _CHANGE_TYPE_RULES:
        if any(k in lowered for k in keywords):
            return change_type, areas
    return "general_protocol_change", ["documentation", "operational_workflow"]


def _conversation_text(messages: list[LLMMessage]) -> str:
    parts: list[str] = []
    for message in messages:
        if message.content:
            parts.append(message.content)
        for result in message.tool_results:
            parts.append(result.content)
    return "\n".join(parts)


def _first_user_text(messages: list[LLMMessage]) -> str:
    for message in messages:
        if message.role == "user" and message.content:
            return message.content
    return ""


def _extract_change_description(messages: list[LLMMessage]) -> str:
    """Pull the proposed change out of the prompt.

    Agent prompts mark it with a stable delimiter so the mock does not have to
    guess; if the delimiter is absent it falls back to the first user turn.
    """
    text = _first_user_text(messages)
    match = re.search(r"PROPOSED CHANGE:\s*(.+?)(?:\n\n|\Z)", text, re.S)
    return (match.group(1) if match else text).strip()


def _collect_retrieved_chunks(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    """Read back everything the search tool returned earlier in this conversation."""
    chunks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for message in messages:
        for result in message.tool_results:
            if result.is_error:
                continue
            try:
                payload = json.loads(result.content)
            except (json.JSONDecodeError, TypeError):
                continue
            candidates = payload.get("results") if isinstance(payload, dict) else None
            if candidates is None and isinstance(payload, dict) and "chunk_id" in payload:
                candidates = [payload]
            for item in candidates or []:
                cid = item.get("chunk_id")
                if cid and cid not in seen:
                    seen.add(cid)
                    chunks.append(item)
    return chunks


def _has_searched(messages: list[LLMMessage]) -> bool:
    return any(m.tool_results for m in messages)


def _last_tool_payload(messages: list[LLMMessage], tool_name: str) -> dict[str, Any] | None:
    """The most recent successful result from a named tool, if any."""
    for message in reversed(messages):
        for result in reversed(message.tool_results):
            if result.name != tool_name or result.is_error:
                continue
            try:
                payload = json.loads(result.content)
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(payload, dict):
                return payload
    return None


class MockLLMProvider(BaseLLMProvider):
    """Always available - it makes no network calls at all."""

    name = "mock"

    def __init__(self, model: str = MOCK_MODEL) -> None:
        super().__init__(model)

    def is_available(self) -> bool:
        return True

    # ------------------------------------------------------------------ public
    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        tools: list[ToolSchema] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.2,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResponse:
        role = self._role(metadata, system)
        tool_names = {t.name for t in tools or []}

        # Turn 1 for a retrieval-capable agent: really ask for the search tool.
        if "search_documents" in tool_names and not _has_searched(messages):
            change = _extract_change_description(messages)
            return self._response(
                tool_calls=[
                    ToolCall(
                        id=f"mock-call-{role}-1",
                        name="search_documents",
                        arguments={"query": self._search_query(role, change), "top_k": 6},
                    )
                ],
                prompt_text=_conversation_text(messages) + (system or ""),
                completion_text="search_documents",
                finish_reason="tool_use",
            )

        # Turn 1 for the validator: really run the deterministic checks through the
        # tool, so the offline test exercises that path too.
        if "run_deterministic_check" in tool_names and not _has_searched(messages):
            return self._response(
                tool_calls=[
                    ToolCall(
                        id=f"mock-call-{role}-1",
                        name="run_deterministic_check",
                        arguments={},
                    )
                ],
                prompt_text=_conversation_text(messages) + (system or ""),
                completion_text="run_deterministic_check",
                finish_reason="tool_use",
            )

        payload = self._payload_for_role(role, messages)
        text = json.dumps(payload, indent=2)
        return self._response(
            text=text,
            prompt_text=_conversation_text(messages) + (system or ""),
            completion_text=text,
            finish_reason="stop",
        )

    async def generate_structured(
        self,
        messages: list[LLMMessage],
        schema: type[BaseModel],
        *,
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.1,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[BaseModel, LLMResponse]:
        role = self._role(metadata, system)
        payload = self._payload_for_role(role, messages)
        text = json.dumps(payload, indent=2)
        response = self._response(
            text=text,
            prompt_text=_conversation_text(messages) + (system or ""),
            completion_text=text,
            finish_reason="stop",
        )
        return schema.model_validate(payload), response

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.2,
        metadata: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        response = await self.generate(
            messages, system=system, max_tokens=max_tokens, temperature=temperature
        )
        for word in response.text.split(" "):
            yield word + " "

    # ----------------------------------------------------------------- private
    @staticmethod
    def _role(metadata: dict[str, Any] | None, system: str | None) -> str:
        if metadata and metadata.get("agent"):
            return str(metadata["agent"])
        if system:
            match = re.search(r"\[AGENT:([a-z_]+)\]", system)
            if match:
                return match.group(1)
        return "generic"

    @staticmethod
    def _search_query(role: str, change: str) -> str:
        focus = {
            "document_evidence": "inclusion exclusion criteria eligibility",
            "impact_analyst": "study procedures endpoints data collection",
            "risk_analyst": "safety monitoring regulatory compliance risk",
            "planner": "protocol overview",
        }.get(role, "")
        return f"{change} {focus}".strip()

    def _response(
        self,
        *,
        prompt_text: str,
        completion_text: str,
        text: str = "",
        tool_calls: list[ToolCall] | None = None,
        finish_reason: str | None = None,
    ) -> LLMResponse:
        # Roughly 4 characters per token - enough for a believable usage figure,
        # and the mock is priced at zero so no cost is ever invented.
        prompt_tokens = max(1, len(prompt_text) // 4)
        completion_tokens = max(1, len(completion_text) // 4)
        return LLMResponse(
            text=text,
            tool_calls=tool_calls or [],
            usage=LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            provider=self.name,
            model=self.model,
            finish_reason=finish_reason,
        )

    def _payload_for_role(self, role: str, messages: list[LLMMessage]) -> dict[str, Any]:
        change = _extract_change_description(messages)
        chunks = _collect_retrieved_chunks(messages)
        handler = {
            "planner": self._planner_payload,
            "document_evidence": self._evidence_payload,
            "impact_analyst": self._impact_payload,
            "risk_analyst": self._risk_payload,
            "evidence_validator": self._validator_payload,
            "final_reviewer": self._reviewer_payload,
        }.get(role, self._generic_payload)
        return handler(change, chunks, messages)

    # -- role handlers ------------------------------------------------------
    def _planner_payload(
        self, change: str, chunks: list[dict[str, Any]], messages: list[LLMMessage]
    ) -> dict[str, Any]:
        change_type, areas = _classify_change(change)
        return {
            "change_type": change_type,
            "change_summary": f"Proposed change under investigation: {change[:280]}",
            "investigation_questions": [
                "Which document sections state the current value being changed?",
                "Which downstream procedures or assessments reference that value?",
                "Which data collection fields or system configurations encode it?",
                "What documentation and approval artefacts would need revision?",
            ],
            "required_evidence": [
                "The section that currently defines the affected criterion",
                "Sections describing dependent study procedures",
                "Data collection or CRF specifications referencing the criterion",
                "Statistical or analysis text that assumes the current value",
            ],
            "likely_affected_areas": areas,
            "agents_required": ["document_evidence", "impact_analyst", "risk_analyst"],
            "reasoning_summary": (
                f"Classified the request as {change_type} from its wording, then framed "
                "four investigation questions that trace the change from the defining "
                "section through to dependent procedures, data capture and documentation."
            ),
            "confidence": _stable_float(f"planner:{change}", 0.72, 0.88),
        }

    def _evidence_payload(
        self, change: str, chunks: list[dict[str, Any]], messages: list[LLMMessage]
    ) -> dict[str, Any]:
        selected = chunks[:5]
        notes = []
        for chunk in selected:
            doc = chunk.get("document_name", "document")
            section = chunk.get("section") or "unspecified section"
            notes.append(f"{doc} / {section}: mentions terms present in the proposed change.")
        return {
            "evidence_chunk_ids": [c["chunk_id"] for c in selected],
            "evidence_notes": notes,
            "coverage_assessment": (
                f"Retrieved {len(selected)} passage(s) relevant to the proposed change."
                if selected
                else "No passages in the uploaded documents matched the proposed change."
            ),
            "reasoning_summary": (
                "Issued one semantic search derived from the proposed change and kept the "
                "highest-scoring passages that mention the affected criterion."
            ),
            "confidence": (
                _stable_float(f"evidence:{change}:{len(selected)}", 0.6, 0.85) if selected else 0.2
            ),
        }

    def _impact_payload(
        self, change: str, chunks: list[dict[str, Any]], messages: list[LLMMessage]
    ) -> dict[str, Any]:
        _, areas = _classify_change(change)
        templates = [
            (
                "eligibility",
                "The section defining the affected criterion must be revised to carry the "
                "new value, and every cross-reference to it re-checked.",
            ),
            (
                "study_procedures",
                "Procedures that branch on the affected criterion may need their "
                "instructions and worksheets updated.",
            ),
            (
                "data_collection",
                "Data collection fields and their validation rules encode the current "
                "value and would require reconfiguration.",
            ),
            (
                "documentation",
                "Approved documents, training material and site-facing instructions "
                "referencing the current value need a controlled revision.",
            ),
        ]
        findings: list[dict[str, Any]] = []
        for index, (category, statement) in enumerate(templates):
            cited = [chunks[index]["chunk_id"]] if index < len(chunks) else []
            findings.append(
                {
                    "category": category,
                    "finding": statement,
                    "rationale": (
                        f"Supported by retrieved passage {index + 1}."
                        if cited
                        else "No retrieved passage supports this directly."
                    ),
                    "severity": "MEDIUM" if index < 2 else "LOW",
                    "classification": "CONFIRMED" if cited else "UNCERTAIN",
                    "confidence": _stable_float(f"impact:{category}:{change}", 0.55, 0.9),
                    "evidence_chunk_ids": cited,
                }
            )
        return {
            "findings": findings,
            "affected_areas": areas,
            "overall_impact": "MEDIUM" if chunks else "LOW",
            "reasoning_summary": (
                "Traced the proposed change from the section that defines it to the "
                "procedures, data capture and documents that depend on it, attaching a "
                "retrieved passage to each step that had one."
            ),
            "confidence": _stable_float(f"impactoverall:{change}", 0.6, 0.85),
        }

    def _risk_payload(
        self, change: str, chunks: list[dict[str, Any]], messages: list[LLMMessage]
    ) -> dict[str, Any]:
        templates = [
            (
                "regulatory_compliance",
                "HIGH",
                "A change to an approved document normally requires a controlled "
                "amendment and re-approval before it takes effect.",
                "CONFIRMED",
            ),
            (
                "safety_monitoring",
                "MEDIUM",
                "Monitoring and reporting text that assumes the current value may become "
                "inconsistent with the revised criterion.",
                "INFERRED",
            ),
            (
                "system_configuration",
                "MEDIUM",
                "Validation rules configured against the current value would reject or "
                "accept the wrong records until reconfigured and re-tested.",
                "INFERRED",
            ),
            (
                "operational_workflow",
                "LOW",
                "Site staff would need re-training on the revised criterion before it is "
                "applied in practice.",
                "UNCERTAIN",
            ),
        ]
        findings: list[dict[str, Any]] = []
        for index, (category, severity, statement, classification) in enumerate(templates):
            cited = [chunks[index]["chunk_id"]] if index < len(chunks) else []
            findings.append(
                {
                    "category": category,
                    "finding": statement,
                    "rationale": (
                        "Grounded in a retrieved passage."
                        if cited
                        else "Raised from general process reasoning; no passage retrieved."
                    ),
                    "severity": severity,
                    # An unsupported claim is never presented as confirmed. The
                    # deterministic validator enforces this independently.
                    "classification": classification if cited else "UNCERTAIN",
                    "confidence": _stable_float(f"risk:{category}:{change}", 0.5, 0.88),
                    "evidence_chunk_ids": cited,
                }
            )
        return {
            "findings": findings,
            "highest_severity": "HIGH" if chunks else "MEDIUM",
            "reasoning_summary": (
                "Examined the change for document-control, monitoring, system and "
                "operational exposure, then downgraded anything without a retrieved "
                "passage to UNCERTAIN."
            ),
            "confidence": _stable_float(f"riskoverall:{change}", 0.55, 0.8),
        }

    def _validator_payload(
        self, change: str, chunks: list[dict[str, Any]], messages: list[LLMMessage]
    ) -> dict[str, Any]:
        # Narrate the numbers the deterministic tool actually returned, rather than
        # asserting numbers of its own.
        verdicts = _last_tool_payload(messages, "run_deterministic_check") or {}
        total = verdicts.get("total_findings")
        validated = verdicts.get("validated_finding_count")
        unsupported = verdicts.get("unsupported_claim_count")
        grounding = verdicts.get("grounding_score")

        if total is None:
            summary = (
                "Every finding was checked against the stored chunks it cites. Findings "
                "whose citations resolved are marked VALIDATED; findings citing nothing "
                "are marked UNSUPPORTED and their classification is downgraded."
            )
        else:
            summary = (
                f"Checked {total} finding(s) against the indexed corpus. {validated} were "
                f"fully supported by citations that resolved to stored chunks and "
                f"{unsupported} cited nothing that resolved. The resulting grounding "
                f"score is {grounding}. Findings whose citations did not resolve were "
                "downgraded automatically; those verdicts are computed in Python and "
                "are not open to reinterpretation here."
            )

        gaps = ["Findings without a resolvable citation cannot be treated as confirmed."]
        for result in verdicts.get("results") or []:
            if result.get("downgraded"):
                gaps.append(
                    f"Finding {result.get('finding_id')} was downgraded from "
                    f"{result.get('original_classification')} to "
                    f"{result.get('final_classification')}."
                )
        return {"summary": summary, "key_gaps": gaps[:6]}

    def _reviewer_payload(
        self, change: str, chunks: list[dict[str, Any]], messages: list[LLMMessage]
    ) -> dict[str, Any]:
        change_type, areas = _classify_change(change)
        body = _conversation_text(messages)
        has_validated = "VALIDATED" in body
        return {
            "executive_summary": (
                f"The proposed change was classified as {change_type}. Specialised agents "
                "retrieved supporting passages from the uploaded documents and produced "
                "evidence-linked findings, which were then checked by a deterministic "
                "validator before this report was assembled. "
                + (
                    "Findings that survived validation are reported as confirmed; the rest "
                    "are reported as inferred or uncertain."
                    if has_validated
                    else "Insufficient evidence in the uploaded documents."
                )
            ),
            "overall_impact": "MEDIUM" if has_validated else "LOW",
            "affected_areas": areas,
            "impact_map": [
                {
                    "area": areas[0] if areas else "documentation",
                    "children": ["Protocol", "Screening workflow", "Data collection"],
                },
                {
                    "area": "documentation",
                    "children": ["Approved document revision", "Site training material"],
                },
            ],
            "affected_requirements": [
                "The section defining the criterion being changed",
                "Dependent procedure and assessment descriptions",
                "Data collection field definitions and validation rules",
            ],
            "risk_assessment": [
                "Document control: a controlled amendment is normally required.",
                "System configuration: validation rules need reconfiguration and re-testing.",
                "Operational: site staff need re-training before the change is applied.",
            ],
            "recommended_validation_tests": [
                "Verify the revised criterion is applied consistently across all sections.",
                "Re-run data validation rules against boundary values of the new range.",
                "Confirm cross-references to the old value no longer appear anywhere.",
            ],
            "documentation_impact": [
                "Revise the affected sections under document control.",
                "Update site-facing instructions and training material.",
                "Record the change rationale in the revision history.",
            ],
            "engineering_actions": [
                "Update configuration that encodes the current value.",
                "Add regression checks around the new boundary values.",
                "Re-index affected documents after the revision is approved.",
            ],
            "confirmed_points": (
                ["Findings citing a resolvable passage from the uploaded documents."]
                if has_validated
                else []
            ),
            "inferred_points": [
                "Downstream configuration and training consequences follow from the "
                "retrieved text but are not stated in it verbatim.",
            ],
            "uncertain_points": [
                "Any area not covered by the uploaded documents cannot be assessed here.",
            ],
            "evidence_sufficiency": (
                "Sufficient evidence was retrieved to ground the principal findings."
                if has_validated
                else "Insufficient evidence in the uploaded documents."
            ),
            "reasoning_summary": (
                "Combined the validated findings from the impact and risk agents with the "
                "retrieved evidence, kept only what the validator supported as confirmed, "
                "and separated the remainder into inferred and uncertain."
            ),
            "confidence": _stable_float(f"review:{change}", 0.6, 0.85),
        }

    def _generic_payload(
        self, change: str, chunks: list[dict[str, Any]], messages: list[LLMMessage]
    ) -> dict[str, Any]:
        return {
            "summary": "Deterministic mock response.",
            "change": change[:200],
            "retrieved_chunks": len(chunks),
        }
