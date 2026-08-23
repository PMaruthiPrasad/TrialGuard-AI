"""Extraction, chunking and retrieval."""

from __future__ import annotations

import pytest

from app.rag.chunker import chunk_document
from app.rag.extractors import (
    ExtractedDocument,
    ExtractionError,
    TextBlock,
    extract_text,
    verify_magic_bytes,
)


# ------------------------------------------------------------------ extraction
def test_markdown_sections_are_captured(sample_protocol_text):
    doc = extract_text(sample_protocol_text.encode("utf-8"), "PROTOCOL.md")
    sections = {b.section for b in doc.blocks if b.section}
    assert "4.1 Inclusion Criteria" in sections
    assert "4.2 Exclusion Criteria" in sections
    assert doc.document_type == "markdown"


def test_text_formats_report_no_page_numbers(sample_protocol_text):
    """Markdown carries no pages, so page_number must stay None - never invented."""
    doc = extract_text(sample_protocol_text.encode("utf-8"), "PROTOCOL.md")
    assert doc.page_count is None
    assert all(b.page_number is None for b in doc.blocks)
    assert any("Page unavailable" in w for w in doc.warnings)


def test_pdf_extraction_records_real_pages():
    pytest.importorskip("reportlab")
    import io

    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    SimpleDocTemplate(buffer, pagesize=LETTER).build(
        [
            Paragraph("4.1 Inclusion Criteria", styles["Heading2"]),
            Paragraph("Age 18 to 65 years inclusive at consent.", styles["BodyText"]),
            PageBreak(),
            Paragraph("Second page content about study procedures.", styles["BodyText"]),
        ]
    )

    doc = extract_text(buffer.getvalue(), "protocol.pdf")
    assert doc.page_count == 2
    pages = {b.page_number for b in doc.blocks}
    assert pages == {1, 2}


def test_unsupported_extension_is_rejected():
    with pytest.raises(ExtractionError, match="Unsupported file type"):
        extract_text(b"whatever", "payload.exe")


def test_content_must_match_the_extension():
    """A renamed binary must not be accepted just because the name says .pdf."""
    with pytest.raises(ExtractionError, match="does not match"):
        extract_text(b"MZ\x90\x00 not a pdf at all", "malware.pdf")


def test_magic_bytes_check():
    assert verify_magic_bytes(b"%PDF-1.7 ...", ".pdf") is True
    assert verify_magic_bytes(b"not a pdf", ".pdf") is False
    assert verify_magic_bytes(b"PK\x03\x04zip", ".docx") is True
    assert verify_magic_bytes(b"plain text", ".txt") is True
    assert verify_magic_bytes(b"binary\x00data", ".txt") is False


def test_empty_text_file_is_rejected():
    with pytest.raises(ExtractionError):
        extract_text(b"   \n  \n ", "empty.txt")


# -------------------------------------------------------------------- chunking
def _doc(blocks: list[TextBlock]) -> ExtractedDocument:
    return ExtractedDocument(blocks=blocks, document_type="txt")


def test_chunks_never_span_a_page_boundary():
    """Page provenance is only honest if a chunk lives on exactly one page."""
    document = _doc(
        [
            TextBlock(text="Alpha " * 40, page_number=1, section="S1"),
            TextBlock(text="Beta " * 40, page_number=2, section="S1"),
        ]
    )
    chunks = chunk_document(document, target_chars=10_000, overlap_chars=0)
    assert {c.page_number for c in chunks} == {1, 2}
    for chunk in chunks:
        assert not ("Alpha" in chunk.text and "Beta" in chunk.text)


def test_chunks_never_span_a_section_boundary():
    document = _doc(
        [
            TextBlock(text="Inclusion text here.", page_number=None, section="4.1 Inclusion"),
            TextBlock(text="Exclusion text here.", page_number=None, section="4.2 Exclusion"),
        ]
    )
    chunks = chunk_document(document, target_chars=10_000, overlap_chars=0)
    assert {c.section for c in chunks} == {"4.1 Inclusion", "4.2 Exclusion"}


def test_long_text_is_split_towards_the_target_size():
    long_text = " ".join(f"Sentence number {i} about eligibility." for i in range(200))
    document = _doc([TextBlock(text=long_text, page_number=None, section="S")])
    chunks = chunk_document(document, target_chars=400, overlap_chars=50)
    assert len(chunks) > 3
    # Allow generous slack for the overlap tail and sentence boundaries.
    assert all(c.char_count <= 900 for c in chunks)


def test_chunk_indexes_are_sequential():
    document = _doc([TextBlock(text="Para " * 200, page_number=None, section=None)])
    chunks = chunk_document(document, target_chars=200, overlap_chars=20)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_real_document_chunks_carry_sections(sample_protocol_text):
    document = extract_text(sample_protocol_text.encode("utf-8"), "P.md")
    chunks = chunk_document(document, target_chars=500, overlap_chars=80)
    assert chunks
    assert any(c.section == "4.1 Inclusion Criteria" for c in chunks)


# ------------------------------------------------------------------- retrieval
async def test_ingest_indexes_chunks_with_embeddings(session, indexed_document, settings):
    from sqlalchemy import select

    from app.models.document import DocumentChunk

    assert indexed_document.chunk_count > 0
    assert indexed_document.document.status == "INDEXED"

    chunks = (
        (
            await session.execute(
                select(DocumentChunk).where(
                    DocumentChunk.document_id == indexed_document.document.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(chunks) == indexed_document.chunk_count
    assert all(c.embedding is not None for c in chunks)
    assert all(len(c.embedding) == settings.embedding_dim for c in chunks)
    # The embedding configuration is recorded so retrieval can refuse to mix spaces.
    assert all(c.embedding_dim == settings.embedding_dim for c in chunks)
    assert all(c.embedding_model for c in chunks)


async def test_search_finds_the_relevant_section(session, retriever, indexed_document):
    results = await retriever.search(session, "inclusion criteria age range eligibility")
    assert results
    top_sections = [r.section for r in results[:3]]
    assert any(s and "Inclusion" in s for s in top_sections)


async def test_search_results_carry_full_provenance(session, retriever, indexed_document):
    results = await retriever.search(session, "age range")
    result = results[0]
    assert result.chunk_id and result.document_id
    assert result.document_name == "PROTOCOL-TG-TEST.md"
    assert result.text
    assert -1.0 <= result.score <= 1.0
    payload = result.to_tool_payload()
    assert set(payload) == {
        "chunk_id",
        "document_id",
        "document_name",
        "page_number",
        "section",
        "relevance_score",
        "text",
    }


async def test_search_ranks_by_relevance(session, retriever, indexed_document):
    results = await retriever.search(session, "primary endpoint HbA1c week 24", top_k=6)
    assert results
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


async def test_search_can_be_scoped_to_documents(session, retriever, indexed_document):
    doc_id = indexed_document.document.id
    assert await retriever.search(session, "age", document_ids=[doc_id])
    assert await retriever.search(session, "age", document_ids=["no-such-document"]) == []


async def test_empty_query_returns_nothing(session, retriever, indexed_document):
    assert await retriever.search(session, "   ") == []


async def test_get_chunk_round_trip(session, retriever, indexed_document):
    results = await retriever.search(session, "inclusion criteria")
    record = await retriever.get_chunk(session, results[0].chunk_id)
    assert record is not None
    assert record.chunk_id == results[0].chunk_id
    assert await retriever.get_chunk(session, "does-not-exist") is None


async def test_retrieval_ignores_a_different_embedding_space(
    session, retriever, indexed_document, settings
):
    """Vectors from another embedder must never be compared against these."""
    from app.embeddings.hashing import HashingEmbeddingProvider
    from app.rag.retriever import Retriever
    from app.rag.vector_store import SqliteVectorStore

    other = HashingEmbeddingProvider(dim=settings.embedding_dim, model="some-other-model")
    foreign = Retriever(embedder=other, store=SqliteVectorStore(), settings=settings)
    assert await foreign.search(session, "inclusion criteria") == []
