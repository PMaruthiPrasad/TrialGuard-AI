"""Retrieval service - the single entry point agents reach through tools."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.embeddings.base import BaseEmbeddingProvider
from app.embeddings.factory import get_embedding_provider
from app.logging_config import get_logger
from app.models.document import Document, DocumentChunk
from app.rag.vector_store import BaseVectorStore, SearchResult, get_vector_store

log = get_logger(__name__)


@dataclass
class ChunkRecord:
    chunk_id: str
    document_id: str
    document_name: str
    chunk_index: int
    page_number: int | None
    section: str | None
    text: str


class Retriever:
    """Embeds queries and searches the configured vector store."""

    def __init__(
        self,
        embedder: BaseEmbeddingProvider | None = None,
        store: BaseVectorStore | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedder = embedder or get_embedding_provider(self.settings)
        self.store = store or get_vector_store()

    async def search(
        self,
        session: AsyncSession,
        query: str,
        *,
        top_k: int | None = None,
        document_ids: list[str] | None = None,
    ) -> list[SearchResult]:
        if not query.strip():
            return []
        k = top_k or self.settings.retrieval_top_k
        k = max(1, min(k, 20))
        embedding = await self.embedder.embed_query(query)
        results = await self.store.search(
            session,
            embedding,
            top_k=k,
            document_ids=document_ids,
            embedding_dim=self.embedder.dim,
            embedding_model=self.embedder.model,
        )
        log.info(
            "retrieval_search",
            query_chars=len(query),
            top_k=k,
            hits=len(results),
            store=type(self.store).__name__,
        )
        return results

    async def get_chunk(self, session: AsyncSession, chunk_id: str) -> ChunkRecord | None:
        stmt = (
            select(
                DocumentChunk.id,
                DocumentChunk.document_id,
                Document.filename,
                DocumentChunk.chunk_index,
                DocumentChunk.page_number,
                DocumentChunk.section,
                DocumentChunk.text,
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id == chunk_id)
        )
        row = (await session.execute(stmt)).first()
        if row is None:
            return None
        return ChunkRecord(
            chunk_id=row[0],
            document_id=row[1],
            document_name=row[2],
            chunk_index=row[3],
            page_number=row[4],
            section=row[5],
            text=row[6],
        )

    async def get_chunks(
        self, session: AsyncSession, chunk_ids: list[str]
    ) -> dict[str, ChunkRecord]:
        """Bulk lookup used by the deterministic validator."""
        if not chunk_ids:
            return {}
        stmt = (
            select(
                DocumentChunk.id,
                DocumentChunk.document_id,
                Document.filename,
                DocumentChunk.chunk_index,
                DocumentChunk.page_number,
                DocumentChunk.section,
                DocumentChunk.text,
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_(list(set(chunk_ids))))
        )
        rows = (await session.execute(stmt)).all()
        return {
            row[0]: ChunkRecord(
                chunk_id=row[0],
                document_id=row[1],
                document_name=row[2],
                chunk_index=row[3],
                page_number=row[4],
                section=row[5],
                text=row[6],
            )
            for row in rows
        }

    async def get_document_metadata(
        self, session: AsyncSession, document_id: str
    ) -> dict[str, object] | None:
        document = await session.get(Document, document_id)
        if document is None:
            return None
        return {
            "document_id": document.id,
            "filename": document.filename,
            "document_type": document.document_type,
            "page_count": document.page_count,
            "chunk_count": document.chunk_count,
            "status": document.status,
            "uploaded_at": document.upload_timestamp.isoformat(),
            "sections": (document.doc_metadata or {}).get("sections", []),
        }

    async def list_documents(self, session: AsyncSession) -> list[dict[str, object]]:
        rows = (await session.execute(select(Document))).scalars().all()
        return [
            {
                "document_id": d.id,
                "filename": d.filename,
                "document_type": d.document_type,
                "page_count": d.page_count,
                "chunk_count": d.chunk_count,
                "status": d.status,
            }
            for d in rows
        ]
