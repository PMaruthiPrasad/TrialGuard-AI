"""Retrieval tools available to agents.

Each handler receives a ``ToolContext`` supplied by the orchestrator - never by the
model - so an agent cannot widen its own scope by passing a different session,
analysis id or document filter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.rag.retriever import Retriever
from app.tools.registry import ToolSpec

MAX_TOP_K = 12


@dataclass
class ToolContext:
    """Everything a tool is allowed to touch, injected by the orchestrator."""

    session: AsyncSession
    retriever: Retriever
    analysis_id: str
    agent_name: str
    # When the user scoped the analysis to specific documents, retrieval is
    # confined to them regardless of what the model asks for.
    document_ids: list[str] | None = None
    findings: list[dict[str, Any]] = field(default_factory=list)
    evidence_index: dict[str, Any] = field(default_factory=dict)


async def search_documents(
    *, context: ToolContext, query: str, top_k: int | None = None, **_: Any
) -> dict[str, Any]:
    """Semantic similarity search over the indexed chunks."""
    if not isinstance(query, str) or not query.strip():
        return {"error": "query must be a non-empty string", "results": []}

    requested = top_k if isinstance(top_k, int) else context.retriever.settings.retrieval_top_k
    requested = max(1, min(requested, MAX_TOP_K))

    results = await context.retriever.search(
        context.session, query, top_k=requested, document_ids=context.document_ids
    )
    return {
        "query": query,
        "result_count": len(results),
        "results": [r.to_tool_payload() for r in results],
        "note": (
            "No indexed passage matched this query."
            if not results
            else "Cite chunk_id values exactly as given; they are verified afterwards."
        ),
    }


async def get_document_chunk(*, context: ToolContext, chunk_id: str, **_: Any) -> dict[str, Any]:
    """Fetch one chunk in full, by id."""
    if not isinstance(chunk_id, str) or not chunk_id:
        return {"error": "chunk_id must be a non-empty string"}

    record = await context.retriever.get_chunk(context.session, chunk_id)
    if record is None:
        return {"error": f"No chunk found with id {chunk_id}", "exists": False}
    if context.document_ids and record.document_id not in context.document_ids:
        return {"error": "That chunk is outside the scope of this analysis", "exists": False}

    return {
        "exists": True,
        "chunk_id": record.chunk_id,
        "document_id": record.document_id,
        "document_name": record.document_name,
        "chunk_index": record.chunk_index,
        "page_number": record.page_number,
        "section": record.section,
        "text": record.text,
    }


async def get_document_metadata(
    *, context: ToolContext, document_id: str | None = None, **_: Any
) -> dict[str, Any]:
    """Describe one document, or list the documents in scope when given no id."""
    if not document_id:
        documents = await context.retriever.list_documents(context.session)
        if context.document_ids:
            documents = [d for d in documents if d["document_id"] in context.document_ids]
        return {"documents": documents, "count": len(documents)}

    if context.document_ids and document_id not in context.document_ids:
        return {"error": "That document is outside the scope of this analysis"}

    metadata = await context.retriever.get_document_metadata(context.session, document_id)
    if metadata is None:
        return {"error": f"No document found with id {document_id}"}
    return metadata


DOCUMENT_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="search_documents",
        description=(
            "Semantic search over the uploaded clinical trial documents. Returns the "
            "most relevant passages with their document name, page, section, chunk_id "
            "and relevance score. Cite the chunk_id values you rely on."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What to search for, in natural language.",
                },
                "top_k": {
                    "type": "integer",
                    "description": f"How many passages to return (1-{MAX_TOP_K}).",
                },
            },
            "required": ["query"],
        },
        handler=search_documents,
    ),
    ToolSpec(
        name="get_document_chunk",
        description=(
            "Retrieve the full text of one chunk by its chunk_id, for when a search "
            "snippet was truncated and you need the whole passage."
        ),
        parameters={
            "type": "object",
            "properties": {
                "chunk_id": {"type": "string", "description": "The chunk id to fetch."}
            },
            "required": ["chunk_id"],
        },
        handler=get_document_chunk,
    ),
    ToolSpec(
        name="get_document_metadata",
        description=(
            "Describe an uploaded document (type, pages, chunk count, sections). "
            "Called without a document_id it lists every document in scope."
        ),
        parameters={
            "type": "object",
            "properties": {
                "document_id": {
                    "type": "string",
                    "description": "Optional document id; omit to list all documents.",
                }
            },
        },
        handler=get_document_metadata,
    ),
)
