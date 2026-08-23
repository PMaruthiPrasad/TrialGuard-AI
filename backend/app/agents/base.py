"""Shared agent machinery.

Every agent inherits the same execution envelope:

* a tool loop bounded by ``max_tool_iterations`` (no unbounded agent loops),
* allowlist enforcement on every tool request, with a refusal recorded as an event
  rather than an execution,
* bounded LLM retries,
* schema validation of the final output, with one repair turn if it fails,
* an ``agent_runs`` row and start/finish events carrying real wall-clock times.

Subclasses supply only a name, an output schema, a system prompt and a user prompt.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.llm.base import (
    BaseLLMProvider,
    LLMMessage,
    LLMResponse,
    LLMUsage,
    ToolResult,
)
from app.llm.pricing import estimate_cost
from app.llm.retry import with_retries
from app.logging_config import get_logger
from app.models.base import new_id, utcnow
from app.observability.events import EventEmitter
from app.rag.retriever import Retriever
from app.schemas.enums import AGENT_DISPLAY_NAMES, AgentStatus, EventType
from app.tools.document_tools import ToolContext
from app.tools.registry import ToolAccessDenied, ToolNotFound, ToolRegistry

log = get_logger(__name__)

# Guardrail prepended to every agent system prompt.
SAFETY_PREAMBLE = """\
You analyse clinical-trial DOCUMENTATION for the operational and engineering impact
of a proposed document or process change.

Hard boundaries:
- You do NOT give medical advice, clinical recommendations, or any patient-specific
  determination. If asked for one, state that it is out of scope.
- You do NOT invent evidence. Every factual claim about the documents must cite a
  chunk_id returned by a tool in this conversation.
- If the uploaded documents do not support a point, say so explicitly and classify
  it as UNCERTAIN. "Insufficient evidence in the uploaded documents" is a correct
  and expected answer.
- Never present an inference as a confirmed fact.

Classification vocabulary:
- CONFIRMED: directly stated in a passage you retrieved and cited.
- INFERRED: strongly suggested by retrieved passages but not stated verbatim.
- UNCERTAIN: the retrieved evidence is insufficient.
"""


@dataclass
class AgentContext:
    """Everything an agent needs, assembled by the orchestrator."""

    analysis_id: str
    change_description: str
    session: AsyncSession
    provider: BaseLLMProvider
    registry: ToolRegistry
    retriever: Retriever
    emitter: EventEmitter
    settings: Settings
    document_ids: list[str] | None = None
    # Outputs of earlier stages, keyed by agent name.
    shared: dict[str, Any] = field(default_factory=dict)


class UsageAccumulator:
    """Running token total that survives an agent failure.

    Tokens spent before a parse error were still spent, so the cost and observability
    records must reflect them rather than resetting to zero.
    """

    def __init__(self) -> None:
        self.usage = LLMUsage()

    def add(self, other: LLMUsage) -> None:
        self.usage = self.usage + other


@dataclass
class ToolCallRecord:
    tool: str
    arguments: dict[str, Any]
    status: str
    duration_seconds: float
    result_summary: str


@dataclass
class AgentResult:
    agent_name: str
    display_name: str
    status: AgentStatus
    started_at: datetime
    completed_at: datetime
    duration_seconds: float
    provider: str
    model: str
    usage: LLMUsage
    estimated_cost: float | None
    output: BaseModel | None = None
    confidence: float | None = None
    reasoning_summary: str | None = None
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    retries: int = 0
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.status is AgentStatus.SUCCESS

    def output_dict(self) -> dict[str, Any] | None:
        return self.output.model_dump(mode="json") if self.output is not None else None


class AgentExecutionError(RuntimeError):
    pass


class BaseAgent(ABC):
    name: ClassVar[str] = "base"
    output_schema: ClassVar[type[BaseModel]]
    # A critical agent failing fails the analysis; a non-critical one degrades it.
    critical: ClassVar[bool] = True
    uses_tools: ClassVar[bool] = True
    max_tokens: ClassVar[int] = 4096
    temperature: ClassVar[float] = 0.2

    def __init__(self) -> None:
        # Populated by _parse_output so the repair turn can quote the exact problem.
        self._last_validation_detail: str = ""

    @property
    def display_name(self) -> str:
        return AGENT_DISPLAY_NAMES.get(self.name, self.name)

    # ---------------------------------------------------------------- subclass
    @abstractmethod
    def build_system_prompt(self, context: AgentContext) -> str: ...

    @abstractmethod
    def build_user_prompt(self, context: AgentContext) -> str: ...

    def extract_confidence(self, output: BaseModel) -> float | None:
        value = getattr(output, "confidence", None)
        return float(value) if isinstance(value, (int, float)) else None

    def extract_reasoning_summary(self, output: BaseModel) -> str | None:
        """A short summary written for observability.

        This is a deliberately shallow, model-authored summary of what the agent did.
        Hidden chain-of-thought is never requested, captured or displayed.
        """
        value = getattr(output, "reasoning_summary", None)
        return str(value) if value else None

    # ----------------------------------------------------------------- execute
    async def run(self, context: AgentContext) -> AgentResult:
        started_at = utcnow()
        monotonic_start = time.perf_counter()
        accumulator = UsageAccumulator()
        tool_records: list[ToolCallRecord] = []
        retries = 0

        await context.emitter.emit(
            EventType.AGENT_STARTED,
            f"{self.display_name} started",
            agent_name=self.name,
            data={"tools_allowed": list(context.registry.allowed_for(self.name))},
        )

        def note_retry(attempt: int, error: Exception) -> None:
            nonlocal retries
            retries = attempt

        try:
            output = await self._execute(context, note_retry, accumulator, tool_records)
            status = AgentStatus.SUCCESS
            error: str | None = None
        except Exception as exc:  # noqa: BLE001 - the orchestrator decides what a failure means
            output = None
            status = AgentStatus.FAILED
            error = f"{type(exc).__name__}: {exc}"
            log.warning("agent_failed", agent=self.name, error=error)

        # Tokens spent before a failure were still spent; report them either way.
        usage = accumulator.usage
        completed_at = utcnow()
        duration = time.perf_counter() - monotonic_start
        cost = estimate_cost(
            context.provider.name,
            context.provider.model,
            usage.prompt_tokens,
            usage.completion_tokens,
        )

        result = AgentResult(
            agent_name=self.name,
            display_name=self.display_name,
            status=status,
            started_at=started_at,
            completed_at=completed_at,
            duration_seconds=round(duration, 3),
            provider=context.provider.name,
            model=context.provider.model,
            usage=usage,
            estimated_cost=cost,
            output=output,
            confidence=self.extract_confidence(output) if output else None,
            reasoning_summary=self.extract_reasoning_summary(output) if output else None,
            tool_calls=tool_records,
            retries=retries,
            error=error,
        )

        if status is AgentStatus.SUCCESS:
            await context.emitter.emit(
                EventType.AGENT_COMPLETED,
                f"{self.display_name} completed in {result.duration_seconds:.2f}s",
                agent_name=self.name,
                data={
                    "duration_seconds": result.duration_seconds,
                    "total_tokens": usage.total_tokens,
                    "confidence": result.confidence,
                    "tool_calls": len(tool_records),
                },
            )
        else:
            await context.emitter.emit(
                EventType.AGENT_FAILED,
                f"{self.display_name} failed: {error}",
                agent_name=self.name,
                data={"error": error, "critical": self.critical},
            )
        return result

    # ----------------------------------------------------------------- private
    async def _execute(
        self,
        context: AgentContext,
        note_retry: Any,
        accumulator: UsageAccumulator,
        tool_records: list[ToolCallRecord],
    ) -> BaseModel:
        system = SAFETY_PREAMBLE + "\n" + self.build_system_prompt(context)
        messages = [LLMMessage(role="user", content=self.build_user_prompt(context))]

        tools = context.registry.schemas_for(self.name) if self.uses_tools else []
        tool_context = ToolContext(
            session=context.session,
            retriever=context.retriever,
            analysis_id=context.analysis_id,
            agent_name=self.name,
            document_ids=context.document_ids,
            findings=context.shared.get("findings_for_validation", []),
        )

        # Agents with no tools use the provider's structured-output path directly.
        if not tools:
            output, structured_response = await with_retries(
                lambda: context.provider.generate_structured(
                    messages,
                    self.output_schema,
                    system=system,
                    max_tokens=self.max_tokens,
                    metadata={"agent": self.name},
                ),
                max_attempts=context.settings.llm_max_retries,
                base_delay=context.settings.llm_retry_base_delay,
                on_retry=note_retry,
            )
            accumulator.add(structured_response.usage)
            return output

        for _ in range(context.settings.max_tool_iterations):
            # `messages` is only appended to after this await returns, so retries
            # inside with_retries always see the same conversation.
            response: LLMResponse = await with_retries(
                lambda: context.provider.generate(
                    messages,
                    system=system,
                    tools=tools,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    metadata={"agent": self.name},
                ),
                max_attempts=context.settings.llm_max_retries,
                base_delay=context.settings.llm_retry_base_delay,
                on_retry=note_retry,
            )
            accumulator.add(response.usage)

            if not response.wants_tools:
                return await self._parse_with_repair(
                    context, system, messages, response.text, accumulator, note_retry
                )

            messages.append(
                LLMMessage(role="assistant", content=response.text, tool_calls=response.tool_calls)
            )
            results: list[ToolResult] = []

            for call in response.tool_calls:
                record, tool_result = await self._invoke_tool(context, tool_context, call)
                tool_records.append(record)
                results.append(tool_result)

            messages.append(LLMMessage(role="tool", tool_results=results))

        # The loop budget is exhausted: ask once, without tools, for the final answer.
        messages.append(
            LLMMessage(
                role="user",
                content=(
                    "Tool budget exhausted. Produce your final JSON answer now using only "
                    "the evidence already retrieved in this conversation."
                ),
            )
        )
        final_response: LLMResponse = await with_retries(
            lambda: context.provider.generate(
                messages,
                system=system,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                metadata={"agent": self.name},
            ),
            max_attempts=context.settings.llm_max_retries,
            base_delay=context.settings.llm_retry_base_delay,
            on_retry=note_retry,
        )
        accumulator.add(final_response.usage)
        return await self._parse_with_repair(
            context, system, messages, final_response.text, accumulator, note_retry
        )

    async def _invoke_tool(
        self, context: AgentContext, tool_context: ToolContext, call: Any
    ) -> tuple[ToolCallRecord, ToolResult]:
        start = time.perf_counter()
        await context.emitter.emit(
            EventType.TOOL_CALLED,
            f"{self.display_name} called {call.name}",
            agent_name=self.name,
            data={"tool": call.name, "arguments": call.arguments},
        )

        try:
            payload = await context.registry.dispatch(
                self.name, call.name, call.arguments, tool_context
            )
            status = "ok"
            is_error = False
        except ToolAccessDenied as exc:
            status = "denied"
            is_error = True
            payload = {"error": str(exc)}
            await context.emitter.emit(
                EventType.TOOL_DENIED,
                f"{self.display_name} was denied access to {call.name}",
                agent_name=self.name,
                data={"tool": call.name, "reason": str(exc)},
            )
        except ToolNotFound:
            status = "not_found"
            is_error = True
            payload = {"error": f"No such tool: {call.name}"}
        except Exception as exc:  # noqa: BLE001 - a tool failure must not kill the agent
            status = "error"
            is_error = True
            payload = {"error": f"{type(exc).__name__}: {exc}"}
            log.warning("tool_failed", agent=self.name, tool=call.name, error=str(exc))

        duration = time.perf_counter() - start
        content = json.dumps(payload, default=str)

        if status != "denied":
            await context.emitter.emit(
                EventType.TOOL_COMPLETED,
                f"{call.name} {status} in {duration:.2f}s",
                agent_name=self.name,
                data={
                    "tool": call.name,
                    "status": status,
                    "duration_seconds": round(duration, 3),
                    "result_count": payload.get("result_count"),
                },
            )

        record = ToolCallRecord(
            tool=call.name,
            arguments=call.arguments,
            status=status,
            duration_seconds=round(duration, 3),
            result_summary=content[:400],
        )
        return record, ToolResult(
            tool_call_id=call.id, name=call.name, content=content, is_error=is_error
        )

    async def _parse_with_repair(
        self,
        context: AgentContext,
        system: str,
        messages: list[LLMMessage],
        text: str,
        accumulator: UsageAccumulator,
        note_retry: Any,
    ) -> BaseModel:
        """Validate the answer, giving the model exactly one chance to fix it.

        A malformed answer is usually a near-miss (a field returned as a string
        instead of a list, a stray prose preamble). One targeted repair turn, with the
        validation error quoted back, recovers most of those. It is capped at one -
        an agent that cannot produce its own schema twice is a failure, not something
        to keep paying for.
        """
        try:
            return self._parse_output(text)
        except AgentExecutionError as first_error:
            log.warning("agent_output_repair_attempt", agent=self.name, error=str(first_error))

        repair_messages = [
            *messages,
            LLMMessage(role="assistant", content=text),
            LLMMessage(
                role="user",
                content=(
                    "Your previous response was rejected by schema validation.\n\n"
                    f"Problem: {self._last_validation_detail}\n\n"
                    f"Return a corrected JSON object matching "
                    f"{self.output_schema.__name__} exactly. Use the evidence already "
                    "gathered in this conversation. Output the JSON object only, with "
                    "no surrounding prose and no markdown fence."
                ),
            ),
        ]
        repair_response: LLMResponse = await with_retries(
            lambda: context.provider.generate(
                repair_messages,
                system=system,
                max_tokens=self.max_tokens,
                temperature=0.0,
                metadata={"agent": self.name, "repair": True},
            ),
            max_attempts=context.settings.llm_max_retries,
            base_delay=context.settings.llm_retry_base_delay,
            on_retry=note_retry,
        )
        accumulator.add(repair_response.usage)
        await context.emitter.emit(
            EventType.AGENT_RETRY,
            f"{self.display_name} output failed validation; repair turn issued",
            agent_name=self.name,
            data={"reason": self._last_validation_detail},
        )
        return self._parse_output(repair_response.text)

    def _parse_output(self, text: str) -> BaseModel:
        if not text or not text.strip():
            self._last_validation_detail = "the response was empty"
            raise AgentExecutionError(f"{self.name} returned an empty response")
        try:
            data = BaseLLMProvider._extract_json(text)
        except (json.JSONDecodeError, ValueError) as exc:
            self._last_validation_detail = f"the response was not valid JSON ({exc})"
            raise AgentExecutionError(
                f"{self.name} did not return valid JSON: {exc}"
            ) from exc
        try:
            return self.output_schema.model_validate(data)
        except ValidationError as exc:
            problems = "; ".join(
                f"field '{'.'.join(str(p) for p in err['loc'])}': {err['msg']}"
                for err in exc.errors()[:5]
            )
            self._last_validation_detail = problems
            raise AgentExecutionError(
                f"{self.name} output failed {self.output_schema.__name__} validation: "
                f"{problems}"
            ) from exc


def build_agent_run_row(analysis_id: str, result: AgentResult) -> dict[str, Any]:
    """Flatten an AgentResult into the columns of ``agent_runs``."""
    return {
        "id": new_id(),
        "analysis_id": analysis_id,
        "agent_name": result.agent_name,
        "display_name": result.display_name,
        "status": result.status.value,
        "started_at": result.started_at,
        "completed_at": result.completed_at,
        "duration_seconds": result.duration_seconds,
        "provider": result.provider,
        "model": result.model,
        "prompt_tokens": result.usage.prompt_tokens,
        "completion_tokens": result.usage.completion_tokens,
        "total_tokens": result.usage.total_tokens,
        "estimated_cost": result.estimated_cost,
        "confidence": result.confidence,
        "retries": result.retries,
        "error": result.error,
        "tool_calls": [
            {
                "tool": t.tool,
                "arguments": t.arguments,
                "status": t.status,
                "duration_seconds": t.duration_seconds,
                "result_summary": t.result_summary,
            }
            for t in result.tool_calls
        ],
        "output": result.output_dict(),
        "reasoning_summary": result.reasoning_summary,
    }
