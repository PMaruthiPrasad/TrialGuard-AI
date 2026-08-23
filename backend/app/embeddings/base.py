"""Embedding provider interface.

Kept separate from the LLM provider because the two are configured independently:
Anthropic has no embeddings API, and an offline demo needs embeddings even when no
cloud provider is configured at all.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingError(RuntimeError):
    pass


class BaseEmbeddingProvider(ABC):
    name: str = "base"

    def __init__(self, model: str, dim: int) -> None:
        self.model = model
        self.dim = dim

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed passages for storage."""

    @abstractmethod
    async def embed_query(self, text: str) -> list[float]:
        """Embed a search query.

        Kept distinct from ``embed_documents`` because several providers apply a
        different task type to queries than to stored passages.
        """
