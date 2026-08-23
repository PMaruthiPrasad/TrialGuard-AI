"""Embedding provider selection.

Same availability rule as the LLM factory: an unconfigured provider falls back to
the deterministic offline embedder rather than failing the ingest.
"""

from __future__ import annotations

from app.config import Settings, get_settings
from app.embeddings.base import BaseEmbeddingProvider
from app.embeddings.hashing import HashingEmbeddingProvider
from app.logging_config import get_logger

log = get_logger(__name__)


def get_embedding_provider(settings: Settings | None = None) -> BaseEmbeddingProvider:
    settings = settings or get_settings()
    resolved = settings.resolved_embedding_provider()

    if resolved == "vertex_ai":
        from app.embeddings.vertex import VertexEmbeddingProvider

        provider: BaseEmbeddingProvider = VertexEmbeddingProvider(
            model=settings.embedding_model or None,
            dim=settings.embedding_dim,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )
    elif resolved == "openai":
        from app.embeddings.openai_embed import OpenAIEmbeddingProvider

        provider = OpenAIEmbeddingProvider(
            model=settings.embedding_model or None,
            dim=settings.embedding_dim,
            api_key=settings.openai_api_key,
        )
    else:
        return HashingEmbeddingProvider(dim=settings.embedding_dim)

    if provider.is_available():
        return provider

    log.warning("embedding_provider_unavailable_using_hash", requested=resolved)
    return HashingEmbeddingProvider(dim=settings.embedding_dim)
