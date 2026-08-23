"""Anthropic provider (official ``anthropic`` SDK, async client).

Notes that come from the current SDK rather than from habit:
* ``messages.create`` on current models takes no ``temperature`` argument.
* Structured output uses ``messages.parse(output_format=Model)`` -> ``parsed_output``.
* Assistant prefill is not supported, so JSON shape is requested in the prompt and
  enforced by the structured-output path.
"""

from __future__ import annotations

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


class AnthropicProvider(BaseLLMProvider):
    name = "anthropic"

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        settings = get_settings()
        super().__init__(model or settings.anthropic_model)
        self._api_key = api_key if api_key is not None else settings.anthropic_api_key
        self._client: Any | None = None

    def is_available(self) -> bool:
        if not self._api_key:
            return False
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return True

    def _get_client(self) -> Any:
        if self._client is None:
            if not self._api_key:
                raise LLMConfigurationError("ANTHROPIC_API_KEY is not set")
            try:
                from anthropic import AsyncAnthropic
            except ImportError as exc:  # pragma: no cover
                raise LLMConfigurationError("anthropic is not installed") from exc
            self._client = AsyncAnthropic(api_key=self._api_key)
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
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": self._to_messages(messages),
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]

        try:
            raw = await client.messages.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"Anthropic call failed: {exc}", retryable=self._retryable(exc)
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
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": self._to_messages(messages),
            "output_format": schema,
        }
        if system:
            kwargs["system"] = system

        try:
            raw = await client.messages.parse(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"Anthropic structured call failed: {exc}", retryable=self._retryable(exc)
            ) from exc

        response = self._to_response(raw)
        parsed = getattr(raw, "parsed_output", None)
        if isinstance(parsed, schema):
            return parsed, response
        try:
            return schema.model_validate(self._extract_json(response.text)), response
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"Anthropic returned output that does not match {schema.__name__}: {exc}",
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
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": self._to_messages(messages),
        }
        if system:
            kwargs["system"] = system
        try:
            async with client.messages.stream(**kwargs) as stream:
                async for text in stream.text_stream:
                    yield text
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"Anthropic stream failed: {exc}", retryable=self._retryable(exc)
            ) from exc

    # ----------------------------------------------------------------- private
    @staticmethod
    def _retryable(exc: Exception) -> bool:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            return status == 429 or status >= 500
        text = str(exc).lower()
        return any(m in text for m in ("429", "timeout", "connection", "overloaded", "5"))

    @staticmethod
    def _to_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for message in messages:
            if message.tool_results:
                out.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": result.tool_call_id,
                                "content": result.content,
                                "is_error": result.is_error,
                            }
                            for result in message.tool_results
                        ],
                    }
                )
                continue

            blocks: list[dict[str, Any]] = []
            if message.content:
                blocks.append({"type": "text", "text": message.content})
            for call in message.tool_calls:
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call.id,
                        "name": call.name,
                        "input": call.arguments,
                    }
                )
            if not blocks:
                continue
            out.append(
                {"role": "assistant" if message.role == "assistant" else "user", "content": blocks}
            )
        return out

    def _to_response(self, raw: Any) -> LLMResponse:
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in getattr(raw, "content", None) or []:
            block_type = getattr(block, "type", None)
            if block_type == "text":
                text_parts.append(block.text)
            elif block_type == "tool_use":
                arguments = block.input if isinstance(block.input, dict) else {}
                tool_calls.append(ToolCall(id=block.id, name=block.name, arguments=arguments))

        usage = getattr(raw, "usage", None)
        prompt_tokens = int(getattr(usage, "input_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "output_tokens", 0) or 0)

        return LLMResponse(
            text="".join(text_parts),
            tool_calls=tool_calls,
            usage=LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            provider=self.name,
            model=getattr(raw, "model", self.model),
            finish_reason=getattr(raw, "stop_reason", None),
        )
