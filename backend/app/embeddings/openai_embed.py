"""OpenAI embeddings (text-embedding-3-*, which support a configurable dimension)."""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.embeddings.base import BaseEmbeddingProvider, EmbeddingError

DEFAULT_OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"
_BATCH_SIZE = 64


class OpenAIEmbeddingProvider(BaseEmbeddingProvider):
    name = "openai"

    def __init__(
        self, model: str | None = None, dim: int | None = None, api_key: str | None = None
    ) -> None:
        settings = get_settings()
        super().__init__(
            model or settings.embedding_model or DEFAULT_OPENAI_EMBEDDING_MODEL,
            dim if dim is not None else settings.embedding_dim,
        )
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
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(api_key=self._api_key)
        return self._client

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        client = self._get_client()
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _BATCH_SIZE):
            batch = texts[start : start + _BATCH_SIZE]
            try:
                response = await client.embeddings.create(
                    model=self.model, input=batch, dimensions=self.dim
                )
            except Exception as exc:  # noqa: BLE001
                raise EmbeddingError(f"OpenAI embedding failed: {exc}") from exc
            for item in response.data:
                vectors.append(list(item.embedding))
        return vectors

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._embed(texts)

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self._embed([text])
        if not vectors:
            raise EmbeddingError("OpenAI returned no embedding for the query")
        return vectors[0]
