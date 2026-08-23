"""Vertex AI embeddings via the google-genai SDK (Application Default Credentials)."""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.embeddings.base import BaseEmbeddingProvider, EmbeddingError
from app.logging_config import get_logger

log = get_logger(__name__)

DEFAULT_VERTEX_EMBEDDING_MODEL = "text-embedding-005"

# The API caps how many texts one embed_content call accepts.
_BATCH_SIZE = 32


class VertexEmbeddingProvider(BaseEmbeddingProvider):
    name = "vertex_ai"

    def __init__(
        self,
        model: str | None = None,
        dim: int | None = None,
        project: str | None = None,
        location: str | None = None,
    ) -> None:
        settings = get_settings()
        super().__init__(
            model or settings.embedding_model or DEFAULT_VERTEX_EMBEDDING_MODEL,
            dim if dim is not None else settings.embedding_dim,
        )
        self.project = project if project is not None else settings.google_cloud_project
        self.location = location if location is not None else settings.google_cloud_location
        self._client: Any | None = None

    def is_available(self) -> bool:
        if not self.project:
            return False
        try:
            import google.genai  # noqa: F401
        except ImportError:
            return False
        return True

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(
                vertexai=True, project=self.project, location=self.location
            )
        return self._client

    async def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        from google.genai import types

        client = self._get_client()
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _BATCH_SIZE):
            batch = texts[start : start + _BATCH_SIZE]
            try:
                response = await client.aio.models.embed_content(
                    model=self.model,
                    contents=batch,
                    config=types.EmbedContentConfig(
                        task_type=task_type, output_dimensionality=self.dim
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                raise EmbeddingError(f"Vertex AI embedding failed: {exc}") from exc

            for embedding in response.embeddings or []:
                values = list(embedding.values or [])
                if len(values) != self.dim:
                    raise EmbeddingError(
                        f"Vertex AI returned {len(values)} dimensions, expected {self.dim}. "
                        "Set EMBEDDING_DIM to match the configured model."
                    )
                vectors.append(values)
        return vectors

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._embed(texts, "RETRIEVAL_DOCUMENT")

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self._embed([text], "RETRIEVAL_QUERY")
        if not vectors:
            raise EmbeddingError("Vertex AI returned no embedding for the query")
        return vectors[0]
