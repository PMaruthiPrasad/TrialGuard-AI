"""OpenAI provider (official ``openai`` SDK, async client, Chat Completions)."""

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


def _strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """JSON schema with ``additionalProperties: false`` on every object node.

    OpenAI's strict json_schema mode rejects schemas that omit it.
    """
    raw = schema.model_json_schema()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                node.setdefault("additionalProperties", False)
                props = node.get("properties")
                if isinstance(props, dict):
                    node["required"] = list(props)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(raw)
    return raw


class OpenAIProvider(BaseLLMProvider):
    name = "openai"

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        settings = get_settings()
        super().__init__(model or settings.openai_model)
        self._api_key = api_key if api_key is not None else settings.openai_api_key
        self._client: Any | None = None

    def is_available(self) -> bool:
        if not self._api_key:
            return False
        try:
            import openai  # noqa: F401
        except ImportError:
            return False
        return True

    def _get_client(self) -> Any:
        if self._client is None:
            if not self._api_key:
                raise LLMConfigurationError("OPENAI_API_KEY is not set")
            try:
                from openai import AsyncOpenAI
            except ImportError as exc:  # pragma: no cover
                raise LLMConfigurationError("openai is not installed") from exc
            self._client = AsyncOpenAI(api_key=self._api_key)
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
            "messages": self._to_messages(messages, system),
            "max_completion_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]

        try:
            raw = await client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"OpenAI call failed: {exc}", retryable=self._retryable(exc)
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
            "messages": self._to_messages(messages, system),
            "max_completion_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": _strict_schema(schema),
                },
            },
        }
        try:
            raw = await client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"OpenAI structured call failed: {exc}", retryable=self._retryable(exc)
            ) from exc

        response = self._to_response(raw)
        try:
            return schema.model_validate(self._extract_json(response.text)), response
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"OpenAI returned output that does not match {schema.__name__}: {exc}",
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
        try:
            stream = await client.chat.completions.create(
                model=self.model,
                messages=self._to_messages(messages, system),
                max_completion_tokens=max_tokens,
                stream=True,
            )
            async for chunk in stream:
                choices = getattr(chunk, "choices", None) or []
                if choices and getattr(choices[0].delta, "content", None):
                    yield choices[0].delta.content
        except Exception as exc:  # noqa: BLE001
            raise LLMCallError(
                f"OpenAI stream failed: {exc}", retryable=self._retryable(exc)
            ) from exc

    # ----------------------------------------------------------------- private
    @staticmethod
    def _retryable(exc: Exception) -> bool:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int):
            return status == 429 or status >= 500
        text = str(exc).lower()
        return any(m in text for m in ("429", "timeout", "connection", "rate limit"))

    @staticmethod
    def _to_messages(messages: list[LLMMessage], system: str | None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if system:
            out.append({"role": "system", "content": system})
        for message in messages:
            if message.tool_results:
                for result in message.tool_results:
                    out.append(
                        {
                            "role": "tool",
                            "tool_call_id": result.tool_call_id,
                            "content": result.content,
                        }
                    )
                continue
            if message.tool_calls:
                out.append(
                    {
                        "role": "assistant",
                        "content": message.content or None,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "type": "function",
                                "function": {
                                    "name": call.name,
                                    "arguments": json.dumps(call.arguments),
                                },
                            }
                            for call in message.tool_calls
                        ],
                    }
                )
                continue
            if message.content:
                out.append(
                    {
                        "role": "assistant" if message.role == "assistant" else "user",
                        "content": message.content,
                    }
                )
        return out

    def _to_response(self, raw: Any) -> LLMResponse:
        choices = getattr(raw, "choices", None) or []
        text = ""
        tool_calls: list[ToolCall] = []
        finish_reason = None

        if choices:
            choice = choices[0]
            finish_reason = getattr(choice, "finish_reason", None)
            message = getattr(choice, "message", None)
            text = getattr(message, "content", None) or ""
            for call in getattr(message, "tool_calls", None) or []:
                function = getattr(call, "function", None)
                if function is None:
                    continue
                raw_args = getattr(function, "arguments", "") or "{}"
                try:
                    arguments = json.loads(raw_args)
                except json.JSONDecodeError:
                    arguments = {}
                tool_calls.append(
                    ToolCall(id=call.id, name=function.name, arguments=arguments)
                )

        usage = getattr(raw, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        total = int(getattr(usage, "total_tokens", 0) or 0) or (
            prompt_tokens + completion_tokens
        )

        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            usage=LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total,
            ),
            provider=self.name,
            model=getattr(raw, "model", self.model),
            finish_reason=finish_reason,
        )
