"""Similarity search over stored chunks, in two dialects behind one interface.

PostgreSQL is the production path: the search runs *in the database* using the
pgvector ``<=>`` cosine-distance operator and an ivfflat index, so the application
never loads the corpus into memory.

SQLite is the zero-infrastructure path used by the test suite and by an offline
demo: vectors come back as JSON and cosine similarity is computed with numpy. It is
correct but O(n), so it is not the deployment target - it exists so a fresh clone
can run the full multi-agent workflow with nothing installed.

Both return the same ``SearchResult`` shape, so no caller knows which one ran.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.document import Document, DocumentChunk


@dataclass
class SearchResult:
    chunk_id: str
    document_id: str
    document_name: str
    chunk_index: int
    page_number: int | None
    section: str | None
    text: str
    score: float

    def to_tool_payload(self, *, snippet_chars: int = 700) -> dict[str, object]:
        """Compact form handed to an agent.

        Deliberately truncated: agents receive only the passages they retrieved,
        never whole documents, which is what keeps context usage bounded.
        """
        text = self.text if len(self.text) <= snippet_chars else self.text[:snippet_chars] + "..."
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document_name": self.document_name,
            "page_number": self.page_number,
            "section": self.section,
            "relevance_score": round(self.score, 4),
            "text": text,
        }



def _restrict_to_embedding_space(
    stmt: Any, embedding_dim: int | None, embedding_model: str | None
) -> Any:
    """Confine the search to vectors from the *same* embedding configuration.

    Two different embedders can produce vectors of the same width whose geometries
    have nothing to do with each other - a 768-dimension hash embedding and a
    768-dimension Vertex embedding, for instance. Comparing across them yields
    confident nonsense, so both the width and the producing model must match.
    """
    if embedding_dim is not None:
        stmt = stmt.where(DocumentChunk.embedding_dim == embedding_dim)
    if embedding_model is not None:
        stmt = stmt.where(DocumentChunk.embedding_model == embedding_model)
    return stmt


class BaseVectorStore:
    async def search(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        *,
        top_k: int = 6,
        document_ids: list[str] | None = None,
        embedding_dim: int | None = None,
        embedding_model: str | None = None,
    ) -> list[SearchResult]:
        raise NotImplementedError


class PgVectorStore(BaseVectorStore):
    """pgvector cosine search executed inside PostgreSQL."""

    dialect = "postgresql"

    async def search(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        *,
        top_k: int = 6,
        document_ids: list[str] | None = None,
        embedding_dim: int | None = None,
        embedding_model: str | None = None,
    ) -> list[SearchResult]:
        distance = DocumentChunk.embedding.cosine_distance(query_embedding)
        stmt = (
            select(
                DocumentChunk.id,
                DocumentChunk.document_id,
                Document.filename,
                DocumentChunk.chunk_index,
                DocumentChunk.page_number,
                DocumentChunk.section,
                DocumentChunk.text,
                distance.label("distance"),
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.embedding.is_not(None))
            .order_by(distance)
            .limit(top_k)
        )
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
        stmt = _restrict_to_embedding_space(stmt, embedding_dim, embedding_model)

        rows = (await session.execute(stmt)).all()
        return [
            SearchResult(
                chunk_id=row[0],
                document_id=row[1],
                document_name=row[2],
                chunk_index=row[3],
                page_number=row[4],
                section=row[5],
                text=row[6],
                score=1.0 - float(row[7]),
            )
            for row in rows
        ]


class SqliteVectorStore(BaseVectorStore):
    """Cosine search in Python. Correct, but linear in corpus size."""

    dialect = "sqlite"

    async def search(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        *,
        top_k: int = 6,
        document_ids: list[str] | None = None,
        embedding_dim: int | None = None,
        embedding_model: str | None = None,
    ) -> list[SearchResult]:
        stmt = (
            select(
                DocumentChunk.id,
                DocumentChunk.document_id,
                Document.filename,
                DocumentChunk.chunk_index,
                DocumentChunk.page_number,
                DocumentChunk.section,
                DocumentChunk.text,
                DocumentChunk.embedding,
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.embedding.is_not(None))
        )
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
        stmt = _restrict_to_embedding_space(stmt, embedding_dim, embedding_model)

        rows = (await session.execute(stmt)).all()
        if not rows:
            return []

        query = np.asarray(query_embedding, dtype=np.float32)
        query_norm = float(np.linalg.norm(query))
        if query_norm == 0.0:
            return []

        matrix = np.asarray([row[7] for row in rows], dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1)
        norms[norms == 0.0] = 1e-12
        scores = (matrix @ query) / (norms * query_norm)

        top = np.argsort(-scores)[:top_k]
        return [
            SearchResult(
                chunk_id=rows[i][0],
                document_id=rows[i][1],
                document_name=rows[i][2],
                chunk_index=rows[i][3],
                page_number=rows[i][4],
                section=rows[i][5],
                text=rows[i][6],
                score=float(scores[i]),
            )
            for i in top
        ]


def get_vector_store() -> BaseVectorStore:
    """Pick the implementation from the configured database URL."""
    return SqliteVectorStore() if get_settings().is_sqlite else PgVectorStore()
