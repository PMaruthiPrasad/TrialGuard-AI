"""Provider-agnostic LLM interface.

Nothing above this module imports a vendor SDK. Agents talk to ``BaseLLMProvider``
only, which is what makes the provider swappable through one environment variable.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel, Field


class LLMError(RuntimeError):
    """Base class for provider failures."""


class LLMConfigurationError(LLMError):
    """The provider is not configured (missing project, key, or SDK)."""


class LLMCallError(LLMError):
    """The provider was called and failed."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class LLMUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def __add__(self, other: LLMUsage) -> LLMUsage:
        return LLMUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    tool_call_id: str
    name: str
    content: str
    is_error: bool = False


class LLMMessage(BaseModel):
    """One turn of the conversation, in provider-neutral form."""

    role: str  # user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)


class ToolSchema(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class LLMResponse(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: LLMUsage = Field(default_factory=LLMUsage)
    provider: str = ""
    model: str = ""
    finish_reason: str | None = None

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


class BaseLLMProvider(ABC):
    """Contract every provider implements."""

    name: str = "base"

    def __init__(self, model: str) -> None:
        self.model = model

    @abstractmethod
    def is_available(self) -> bool:
        """Whether the provider is *configured*.

        This deliberately reports configuration, not credential validity: a wrong
        key or a blocked billing account should fail loudly at call time rather
        than silently degrade to a fabricated answer.
        """

    # ``metadata`` carries non-prompt routing/observability context such as
    # ``{"agent": "planner"}``. Real providers use it for logging only; the mock
    # provider uses it to select a deterministic role-appropriate response.
    @abstractmethod
    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        tools: list[ToolSchema] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.2,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResponse: ...

    @abstractmethod
    async def generate_structured(
        self,
        messages: list[LLMMessage],
        schema: type[BaseModel],
        *,
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.1,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[BaseModel, LLMResponse]: ...

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        """Default: no token streaming - emit the completed text once.

        Providers that support real token streaming override this. The application
        never fakes token streaming; agent-level progress is streamed separately
        over SSE from real orchestration events.
        """
        response = await self.generate(
            messages, system=system, max_tokens=max_tokens, temperature=temperature
        )
        yield response.text

    # -- helpers shared by concrete providers ---------------------------------
    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        """Best-effort JSON recovery from a model response."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("```", 2)[1] if "```" in cleaned[3:] else cleaned[3:]
            if cleaned.lstrip().startswith("json"):
                cleaned = cleaned.lstrip()[4:]
            cleaned = cleaned.rsplit("```", 1)[0]
        cleaned = cleaned.strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            start, end = cleaned.find("{"), cleaned.rfind("}")
            if start != -1 and end > start:
                return json.loads(cleaned[start : end + 1])
            raise
