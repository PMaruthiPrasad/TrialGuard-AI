"""Google Vertex AI provider (google-genai SDK).

Authentication is Application Default Credentials only - there is no service-account
JSON key anywhere in this project. Locally that means:

    gcloud auth application-default login

and in a Google runtime it is the attached service identity. Credentials are never
read from, written to, or logged by this module.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel

from app.config import get_settings
from app.llm.base import (
    BaseLLMProvider,
    LLMCallError,
    LLMConfigurationError,
    LLMMessage,
    LLMResponse,
    LLMUsage,
    ToolCall,
    ToolSchema,
)
from app.logging_config import get_logger

log = get_logger(__name__)

# Errors that are worth retrying; anything else fails fast.
_RETRYABLE_MARKERS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "deadline",
    "timeout",
    "unavailable",
    "resource exhausted",
)


def _is_retryable(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(marker in text for marker in _RETRYABLE_MARKERS)


def _thinking_config(types: Any) -> Any:
    """Thinking budget for Gemini 2.5 models.

    Gemini 2.5 spends output tokens on internal reasoning before it emits any text,
    so a small max_output_tokens can return an empty response. The budget is
    configurable; the default of 0 disables thinking, which keeps the six agent
    calls fast, cheap and predictable for structured output. Set
    VERTEX_THINKING_BUDGET=-1 for dynamic thinking, or a positive token budget.
    """
    budget = get_settings().vertex_thinking_budget
    if budget is None:
        return None
    return types.ThinkingConfig(thinking_budget=budget)


class VertexAIProvider(BaseLLMProvider):
    name = "vertex_ai"

    def __init__(
        self, model: str | None = None, project: str | None = None, location: str | None = None
    ) -> None:
        settings = get_settings()
        super().__init__(model or settings.vertex_model)
        self.project = project if project is not None else settings.google_cloud_project
        self.location = location if location is not None else settings.google_cloud_location
        self._client: Any | None = None

    # ------------------------------------------------------------------ config
    def is_available(self) -> bool:
        """Configured, not necessarily authorised.

        A project id plus an importable SDK is all that can be checked without
        making a network call. A missing or expired ADC token therefore surfaces
        as a loud failure at call time rather than as a silent fallback.
        """
        if not self.project:
            return False
        try:
            import google.genai  # noqa: F401
        except ImportError:
            return False
        return True

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.project:
                raise LLMConfigurationError(
                    "GOOGLE_CLOUD_PROJECT is not set - Vertex AI cannot be initialised"
                )
            try:
                from google import genai
            except ImportError as exc:  # pragma: no cover - dependency is declared
                raise LLMConfigurationError("google-genai is not installed") from exc
            # vertexai=True routes through Vertex and resolves ADC automatically.
            self._client = genai.Client(
                vertexai=True, project=self.project, location=self.location
            )
        return self._client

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
        from google.genai import types

        client = self._get_client()
        config = self._build_config(
            types, system=system, tools=tools, max_tokens=max_tokens, temperature=temperature
        )
        contents = self._to_contents(types, messages)

        try:
            raw = await client.aio.models.generate_content(
                model=self.model, contents=contents, config=config
            )
        except Exception as exc:  # noqa: BLE001 - SDK raises a wide range of errors
            raise LLMCallError(
                f"Vertex AI call failed: {exc}", retryable=_is_retryable(exc)
            ) from exc

        return self._to_response(raw)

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
        from google.genai import types

        client = self._get_client()
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
            response_schema=schema,
            thinking_config=_thinking_config(types),
        )
        contents = self._to_contents(types, messages)

        try:
            raw = await client.aio.models.generate_content(
                model=self.model, contents=contents, config=config
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"Vertex AI call failed: {exc}", retryable=_is_retryable(exc)
            ) from exc

        response = self._to_response(raw)
        parsed = getattr(raw, "parsed", None)
        if isinstance(parsed, schema):
            return parsed, response
        try:
            return schema.model_validate(self._extract_json(response.text)), response
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"Vertex AI returned output that does not match {schema.__name__}: {exc}",
                retryable=True,
            ) from exc

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.2,
        metadata: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """Real token streaming - the SDK yields partial chunks as they arrive."""
        from google.genai import types

        client = self._get_client()
        config = self._build_config(
            types, system=system, tools=None, max_tokens=max_tokens, temperature=temperature
        )
        contents = self._to_contents(types, messages)
        try:
            stream = await client.aio.models.generate_content_stream(
                model=self.model, contents=contents, config=config
            )
            async for chunk in stream:
                if getattr(chunk, "text", None):
                    yield chunk.text
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"Vertex AI stream failed: {exc}", retryable=_is_retryable(exc)
            ) from exc

    # ----------------------------------------------------------------- private
    @staticmethod
    def _build_config(
        types: Any,
        *,
        system: str | None,
        tools: list[ToolSchema] | None,
        max_tokens: int,
        temperature: float,
    ) -> Any:
        genai_tools = None
        if tools:
            genai_tools = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=t.name, description=t.description, parameters=t.parameters
                        )
                        for t in tools
                    ]
                )
            ]
        return types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_tokens,
            tools=genai_tools,
            thinking_config=_thinking_config(types),
        )

    @staticmethod
    def _to_contents(types: Any, messages: list[LLMMessage]) -> list[Any]:
        contents: list[Any] = []
        for message in messages:
            if message.role == "tool" or message.tool_results:
                parts = [
                    types.Part.from_function_response(
                        name=result.name, response={"result": result.content}
                    )
                    for result in message.tool_results
                ]
                if parts:
                    contents.append(types.Content(role="user", parts=parts))
                continue

            parts = []
            if message.content:
                parts.append(types.Part.from_text(text=message.content))
            for call in message.tool_calls:
                parts.append(
                    types.Part.from_function_call(name=call.name, args=call.arguments)
                )
            if not parts:
                continue
            role = "model" if message.role == "assistant" else "user"
            contents.append(types.Content(role=role, parts=parts))
        return contents

    def _to_response(self, raw: Any) -> LLMResponse:
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []

        for index, candidate in enumerate(getattr(raw, "candidates", None) or []):
            content = getattr(candidate, "content", None)
            for part_index, part in enumerate(getattr(content, "parts", None) or []):
                if getattr(part, "text", None):
                    text_parts.append(part.text)
                fn = getattr(part, "function_call", None)
                if fn is not None:
                    args = dict(getattr(fn, "args", None) or {})
                    tool_calls.append(
                        ToolCall(
                            id=getattr(fn, "id", None) or f"vertex-{index}-{part_index}",
                            name=fn.name,
                            arguments=args,
                        )
                    )

        meta = getattr(raw, "usage_metadata", None)
        prompt_tokens = int(getattr(meta, "prompt_token_count", 0) or 0)
        completion_tokens = int(getattr(meta, "candidates_token_count", 0) or 0)
        total = int(getattr(meta, "total_token_count", 0) or 0) or (
            prompt_tokens + completion_tokens
        )

        finish_reason = None
        candidates = getattr(raw, "candidates", None) or []
        if candidates:
            fr = getattr(candidates[0], "finish_reason", None)
            finish_reason = getattr(fr, "name", None) or (str(fr) if fr else None)

        return LLMResponse(
            text="".join(text_parts),
            tool_calls=tool_calls,
            usage=LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total,
            ),
            provider=self.name,
            model=self.model,
            finish_reason=finish_reason,
        )

    @staticmethod
    def _dump_args(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return {}
