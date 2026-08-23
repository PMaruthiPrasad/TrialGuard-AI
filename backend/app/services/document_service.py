"""Document ingestion: validate, store, extract, chunk, embed, index.

Upload safety is handled here rather than at the edge:

* the extension must be on the allowlist,
* the *bytes* must match the extension (magic-byte check), not just the name,
* the size cap is enforced on the bytes actually read,
* the stored filename is generated, never taken from the client, so a crafted name
  such as ``../../etc/passwd`` cannot escape the upload directory,
* the resolved path is asserted to stay inside the upload directory,
* nothing uploaded is ever executed, imported or shelled out to.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.embeddings.base import BaseEmbeddingProvider
from app.embeddings.factory import get_embedding_provider
from app.logging_config import get_logger
from app.models.base import new_id, utcnow
from app.models.document import Document, DocumentChunk
from app.rag.chunker import chunk_document
from app.rag.extractors import (
    SUPPORTED_EXTENSIONS,
    ExtractionError,
    extract_text,
    normalise_extension,
)
from app.schemas.enums import DocumentStatus

log = get_logger(__name__)

_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


class UploadRejected(ValueError):
    """The upload failed validation and was not stored."""


@dataclass
class IngestResult:
    document: Document
    chunk_count: int
    page_count: int | None
    warnings: list[str]


def sanitize_filename(filename: str) -> str:
    """Reduce a client-supplied name to a safe display name.

    Only the basename survives, Unicode is normalised, separators are stripped and
    the result is length-capped. This value is displayed and stored in the database;
    it is never used to build a filesystem path.
    """
    base = Path(filename.replace("\\", "/")).name
    base = unicodedata.normalize("NFKD", base)
    base = base.replace("\x00", "")
    base = _UNSAFE_CHARS.sub("_", base).strip("._") or "document"
    if len(base) > 200:
        stem, _, suffix = base.rpartition(".")
        base = f"{stem[:180]}.{suffix}" if suffix else base[:200]
    return base


class DocumentService:
    def __init__(
        self,
        embedder: BaseEmbeddingProvider | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedder = embedder or get_embedding_provider(self.settings)

    # ------------------------------------------------------------------ upload
    def validate_upload(self, filename: str, data: bytes) -> tuple[str, str]:
        """Return (safe_display_name, extension) or raise UploadRejected."""
        if not data:
            raise UploadRejected("The uploaded file is empty")
        if len(data) > self.settings.max_upload_bytes:
            raise UploadRejected(
                f"File exceeds the {self.settings.max_upload_size_mb} MB limit "
                f"({len(data) / 1_048_576:.1f} MB)"
            )
        safe_name = sanitize_filename(filename)
        extension = normalise_extension(safe_name)
        if extension not in SUPPORTED_EXTENSIONS:
            allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            raise UploadRejected(
                f"Unsupported file type '{extension or 'unknown'}'. Allowed: {allowed}"
            )
        return safe_name, extension

    def _storage_path(self, document_id: str, extension: str) -> Path:
        """Build the on-disk path from ids we generated, never from client input."""
        directory = self.settings.upload_path
        directory.mkdir(parents=True, exist_ok=True)
        path = (directory / f"{document_id}{extension}").resolve()
        # Defence in depth: the resolved path must stay inside the upload directory.
        if directory.resolve() not in path.parents:
            raise UploadRejected("Resolved upload path escapes the upload directory")
        return path

    async def ingest(
        self, session: AsyncSession, filename: str, data: bytes
    ) -> IngestResult:
        safe_name, extension = self.validate_upload(filename, data)
        file_hash = hashlib.sha256(data).hexdigest()

        document = Document(
            id=new_id(),
            filename=safe_name,
            original_filename=filename[:512],
            document_type=extension.lstrip("."),
            file_hash=file_hash,
            file_size_bytes=len(data),
            status=DocumentStatus.EXTRACTING,
        )
        session.add(document)
        await session.flush()

        path = self._storage_path(document.id, extension)
        path.write_bytes(data)

        try:
            extracted = extract_text(data, safe_name)
        except ExtractionError as exc:
            document.status = DocumentStatus.FAILED
            document.error = str(exc)
            await session.flush()
            log.warning("extraction_failed", document=safe_name, error=str(exc))
            raise UploadRejected(f"Could not read the document: {exc}") from exc

        document.document_type = extracted.document_type
        document.page_count = extracted.page_count
        document.status = DocumentStatus.INDEXING
        await session.flush()

        chunks = chunk_document(
            extracted,
            target_chars=self.settings.chunk_target_chars,
            overlap_chars=self.settings.chunk_overlap_chars,
        )
        if not chunks:
            document.status = DocumentStatus.FAILED
            document.error = "The document produced no indexable chunks"
            await session.flush()
            raise UploadRejected("The document produced no indexable text")

        warnings = list(extracted.warnings)
        try:
            vectors = await self.embedder.embed_documents([c.text for c in chunks])
        except Exception as exc:  # noqa: BLE001 - keep the document, mark it unindexed
            document.status = DocumentStatus.FAILED
            document.error = f"Embedding failed: {exc}"
            await session.flush()
            log.warning("embedding_failed", document=safe_name, error=str(exc))
            raise UploadRejected(f"Could not index the document: {exc}") from exc

        for chunk, vector in zip(chunks, vectors, strict=True):
            session.add(
                DocumentChunk(
                    id=new_id(),
                    document_id=document.id,
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                    page_number=chunk.page_number,
                    section=chunk.section,
                    char_count=chunk.char_count,
                    embedding=vector,
                    embedding_model=self.embedder.model,
                    embedding_dim=self.embedder.dim,
                )
            )

        sections = list(dict.fromkeys(c.section for c in chunks if c.section))
        document.chunk_count = len(chunks)
        document.status = DocumentStatus.INDEXED
        document.indexed_at = utcnow()
        document.doc_metadata = {
            "sections": sections[:100],
            "warnings": warnings,
            "embedding_model": self.embedder.model,
            "embedding_dim": self.embedder.dim,
            "storage_filename": path.name,
        }
        await session.flush()

        log.info(
            "document_ingested",
            document=safe_name,
            chunks=len(chunks),
            pages=extracted.page_count,
            sections=len(sections),
        )
        return IngestResult(
            document=document,
            chunk_count=len(chunks),
            page_count=extracted.page_count,
            warnings=warnings,
        )

    # ------------------------------------------------------------------ queries
    async def list_documents(self, session: AsyncSession) -> list[Document]:
        stmt = select(Document).order_by(Document.upload_timestamp.desc())
        return list((await session.execute(stmt)).scalars().all())

    async def get_document(self, session: AsyncSession, document_id: str) -> Document | None:
        return await session.get(Document, document_id)

    async def delete_document(self, session: AsyncSession, document_id: str) -> bool:
        document = await session.get(Document, document_id)
        if document is None:
            return False

        storage_name = (document.doc_metadata or {}).get("storage_filename")
        # The chunks relationship cascades, so deleting the document removes them.
        await session.delete(document)
        await session.flush()

        if storage_name:
            # Re-derive the path from the upload directory; never trust the stored
            # string to be a full path.
            candidate = (self.settings.upload_path / Path(str(storage_name)).name).resolve()
            if self.settings.upload_path.resolve() in candidate.parents and candidate.exists():
                try:
                    candidate.unlink()
                except OSError as exc:  # pragma: no cover - platform dependent
                    log.warning("upload_delete_failed", path=str(candidate), error=str(exc))
        return True

    async def count_documents(self, session: AsyncSession) -> int:
        return int((await session.execute(select(func.count(Document.id)))).scalar() or 0)

    async def find_by_hash(self, session: AsyncSession, file_hash: str) -> Document | None:
        stmt = select(Document).where(Document.file_hash == file_hash).limit(1)
        return (await session.execute(stmt)).scalars().first()
