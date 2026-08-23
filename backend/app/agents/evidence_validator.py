"""Evidence Validator agent.

Important: this agent does not decide anything. The authoritative validation report
is computed by ``app.validation.deterministic.validate_findings`` in the orchestrator,
in pure Python, from the findings and the stored chunks. This agent runs the same
checks through tools and writes a human-readable summary of them.

Keeping the narration and the verdict apart is the whole point: if the model is
wrong, evasive, or unavailable, the verdicts and the grounding score are unchanged.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from app.agents.base import AgentContext, BaseAgent
from app.schemas.agent_outputs import ValidatorSummaryOutput
from app.schemas.enums import AgentName


class EvidenceValidatorAgent(BaseAgent):
    name: ClassVar[str] = AgentName.EVIDENCE_VALIDATOR
    output_schema: ClassVar[type[BaseModel]] = ValidatorSummaryOutput
    # Non-critical: the deterministic report stands on its own without the narration.
    critical: ClassVar[bool] = False
    max_tokens: ClassVar[int] = 2048
    temperature: ClassVar[float] = 0.1

    def build_system_prompt(self, context: AgentContext) -> str:
        return """[AGENT:evidence_validator]
You are the Evidence Validator.

The verdicts are not yours to make. Deterministic Python code has already decided,
or is about to decide, which findings are VALIDATED, PARTIALLY_VALIDATED or
UNSUPPORTED, and it will recompute them regardless of what you write. Your job is to
run the checks through the tools and describe what they found, accurately.

Call run_deterministic_check to get the per-finding verdicts and the grounding
metrics. Call validate_evidence if you want to see which specific chunk ids resolve.
Use get_document_chunk to inspect a passage.

Return JSON with exactly these fields:
  summary    3-5 sentences describing what validation found: how many findings were
             supported, how many citations failed to resolve, what was downgraded
  key_gaps   a short list of the specific evidence gaps that remain

Do not restate the numbers differently from the tool output. Do not argue with a
verdict. If a finding was downgraded, say so plainly.

Return only the JSON object."""

    def build_user_prompt(self, context: AgentContext) -> str:
        findings = context.shared.get("findings_for_validation", [])
        lines = []
        for finding in findings[:40]:
            cited = ", ".join(finding.get("evidence_chunk_ids") or []) or "none"
            lines.append(
                f"  [{finding.get('finding_id')}] ({finding.get('source_agent')}) "
                f"{finding.get('classification')} - {str(finding.get('finding'))[:160]} "
                f"| cites: {cited}"
            )
        body = "\n".join(lines) if lines else "  (no findings were produced)"

        return f"""PROPOSED CHANGE:
{context.change_description}

FINDINGS AWAITING VALIDATION ({len(findings)}):
{body}

Run the deterministic checks and summarise the outcome as JSON."""
