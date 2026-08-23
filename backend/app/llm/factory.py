"""Provider selection.

One rule governs everything here: a provider is used only if ``is_available()``
returns true; otherwise the request falls back to the mock. That is what lets a new
user clone the repository and run the whole multi-agent workflow with an empty
``.env`` and no API keys.

``is_available()`` reports *configured*, not *credentials valid* - a wrong key or a
blocked billing account fails loudly at call time rather than silently faking an answer.
"""

from __future__ import annotations

from typing import Any

from app.config import ProviderName, Settings, get_settings
from app.llm.base import BaseLLMProvider
from app.llm.mock import MockLLMProvider
from app.logging_config import get_logger

log = get_logger(__name__)


def build_provider(name: ProviderName, settings: Settings) -> BaseLLMProvider:
    """Construct a provider by name without applying the availability fallback."""
    if name == "mock":
        return MockLLMProvider()
    if name == "vertex_ai":
        from app.llm.vertex import VertexAIProvider

        return VertexAIProvider(
            model=settings.vertex_model,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )
    if name == "anthropic":
        from app.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            model=settings.anthropic_model, api_key=settings.anthropic_api_key
        )
    if name == "openai":
        from app.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(model=settings.openai_model, api_key=settings.openai_api_key)
    raise ValueError(f"Unknown LLM provider: {name}")


def get_llm_provider(settings: Settings | None = None) -> BaseLLMProvider:
    """Return the provider selected by configuration, falling back to mock."""
    settings = settings or get_settings()
    requested = settings.effective_provider

    provider = build_provider(requested, settings)
    if provider.is_available():
        log.info("llm_provider_selected", provider=provider.name, model=provider.model)
        return provider

    log.warning(
        "llm_provider_unavailable_falling_back_to_mock",
        requested=requested,
        reason="provider reports it is not configured",
    )
    return MockLLMProvider()


def provider_status(settings: Settings | None = None) -> dict[str, Any]:
    """Non-secret description of provider configuration, safe to expose over the API."""
    settings = settings or get_settings()
    requested = settings.effective_provider
    active = get_llm_provider(settings)

    availability: dict[str, bool] = {}
    for name in ("vertex_ai", "anthropic", "openai", "mock"):
        try:
            availability[name] = build_provider(name, settings).is_available()  # type: ignore[arg-type]
        except Exception:  # noqa: BLE001 - a missing optional SDK is not fatal here
            availability[name] = False

    return {
        "requested_provider": requested,
        "active_provider": active.name,
        "active_model": active.model,
        "fell_back_to_mock": active.name == "mock" and requested != "mock",
        "availability": availability,
        "embedding_provider": settings.resolved_embedding_provider(),
        "embedding_dim": settings.embedding_dim,
    }
