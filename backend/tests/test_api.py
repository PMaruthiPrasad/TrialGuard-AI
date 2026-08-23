"""HTTP API: validation, status codes, upload hardening, and the report endpoint."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.services.document_service import sanitize_filename


@pytest_asyncio.fixture
async def client(settings, engine, monkeypatch) -> AsyncIterator[AsyncClient]:
    """An app wired to the per-test database, with the background launcher made
    synchronous so tests observe a finished analysis deterministically."""
    import app.api.routes_analyses as routes_analyses
    import app.api.routes_documents as routes_documents
    from app.config import get_settings
    from app.embeddings.hashing import HashingEmbeddingProvider
    from app.llm.mock import MockLLMProvider
    from app.main import create_app
    from app.orchestration.orchestrator import Orchestrator
    from app.rag.retriever import Retriever
    from app.rag.vector_store import SqliteVectorStore
    from app.services.analysis_service import AnalysisService
    from app.services.document_service import DocumentService

    embedder = HashingEmbeddingProvider(dim=settings.embedding_dim)
    retriever = Retriever(embedder=embedder, store=SqliteVectorStore(), settings=settings)

    def make_orchestrator() -> Orchestrator:
        return Orchestrator(
            provider=MockLLMProvider(), retriever=retriever, settings=settings
        )

    class TestAnalysisService(AnalysisService):
        def launch(self, analysis_id: str) -> None:
            # Run inline so the assertions below see a completed analysis.
            task = asyncio.get_running_loop().create_task(
                make_orchestrator().run_analysis(analysis_id)
            )
            self._task = task

        async def wait(self) -> None:
            task = getattr(self, "_task", None)
            if task is not None:
                await task

    shared_service = TestAnalysisService(settings=settings)

    # Use the real application factory so the real exception handlers, routers and
    # middleware are what the tests exercise.
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[routes_documents.get_document_service] = lambda: DocumentService(
        embedder=embedder, settings=settings
    )
    app.dependency_overrides[routes_analyses.get_analysis_service] = lambda: shared_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        c.analysis_service = shared_service  # type: ignore[attr-defined]
        yield c


# ------------------------------------------------------------------ filenames
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../../etc/passwd", "passwd"),
        ("..\\..\\windows\\system32\\cmd.exe", "cmd.exe"),
        ("normal name.pdf", "normal_name.pdf"),
        ("weird;;;chars!!.txt", "weird_chars_.txt"),
        ("", "document"),
        ("....", "document"),
    ],
)
def test_filename_sanitisation_strips_paths(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitised_filename_has_no_separators():
    for raw in ("../a/b/c.txt", "..\\x\\y.pdf", "/abs/path.md"):
        cleaned = sanitize_filename(raw)
        assert "/" not in cleaned and "\\" not in cleaned and ".." not in cleaned


# --------------------------------------------------------------------- health
async def test_health_reports_dependencies(client):
    response = await client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database_reachable"] is True
    assert body["provider"]["active_provider"] == "mock"


async def test_config_exposes_no_secrets(client):
    response = await client.get("/api/config")
    assert response.status_code == 200
    body = response.json()
    assert set(body["availability"]) == {"vertex_ai", "anthropic", "openai", "mock"}
    assert ".pdf" in body["supported_file_types"]
    text = response.text.lower()
    for forbidden in ("api_key", "secret", "token", "credential", "password"):
        assert forbidden not in text


# ------------------------------------------------------------------- uploads
async def test_upload_indexes_a_document(client, sample_protocol_text):
    response = await client.post(
        "/api/documents/upload",
        files={"file": ("PROTOCOL.md", sample_protocol_text.encode(), "text/markdown")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["chunk_count"] > 0
    assert body["document"]["status"] == "INDEXED"
    assert body["document"]["filename"] == "PROTOCOL.md"
    assert len(body["document"]["file_hash"]) == 64
    # Markdown has no pages, so this must be null rather than a made-up number.
    assert body["document"]["page_count"] is None


async def test_upload_rejects_an_unsupported_type(client):
    response = await client.post(
        "/api/documents/upload",
        files={"file": ("payload.exe", b"MZ\x90\x00binary", "application/octet-stream")},
    )
    assert response.status_code == 422
    assert "Unsupported file type" in response.json()["detail"]


async def test_upload_rejects_content_that_belies_its_extension(client):
    """A binary renamed to .pdf must not be accepted."""
    response = await client.post(
        "/api/documents/upload",
        files={"file": ("evil.pdf", b"MZ\x90\x00 this is not a pdf", "application/pdf")},
    )
    assert response.status_code == 422
    assert "does not match" in response.json()["detail"]


async def test_upload_rejects_an_empty_file(client):
    response = await client.post(
        "/api/documents/upload", files={"file": ("empty.txt", b"", "text/plain")}
    )
    assert response.status_code == 422


async def test_upload_enforces_the_size_limit(client, settings):
    oversized = b"a" * (settings.max_upload_bytes + 1024)
    response = await client.post(
        "/api/documents/upload", files={"file": ("big.txt", oversized, "text/plain")}
    )
    assert response.status_code == 413


async def test_uploaded_file_stays_inside_the_upload_directory(
    client, settings, sample_protocol_text
):
    await client.post(
        "/api/documents/upload",
        files={"file": ("../../escape.md", sample_protocol_text.encode(), "text/markdown")},
    )
    stored = list(settings.upload_path.iterdir())
    assert stored, "the file should have been written"
    for path in stored:
        assert settings.upload_path.resolve() in path.resolve().parents


async def test_document_crud(client, sample_protocol_text):
    upload = await client.post(
        "/api/documents/upload",
        files={"file": ("P.md", sample_protocol_text.encode(), "text/markdown")},
    )
    document_id = upload.json()["document"]["id"]

    listing = await client.get("/api/documents")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1

    single = await client.get(f"/api/documents/{document_id}")
    assert single.status_code == 200
    assert single.json()["id"] == document_id

    assert (await client.get("/api/documents/no-such-id")).status_code == 404

    deleted = await client.delete(f"/api/documents/{document_id}")
    assert deleted.status_code == 204
    assert (await client.get("/api/documents")).json()["count"] == 0
    assert (await client.delete(f"/api/documents/{document_id}")).status_code == 404


# ------------------------------------------------------------------ analyses
async def test_create_analysis_validates_the_change_description(client):
    for payload in ({"change_description": "short"}, {"change_description": "   \n  "}):
        response = await client.post("/api/analyses", json=payload)
        assert response.status_code == 422
        assert response.json()["error_type"] in {"validation_error", "http_error"}


async def test_create_analysis_requires_an_indexed_document(client):
    response = await client.post(
        "/api/analyses",
        json={"change_description": "Change the inclusion age range from 18-65 to 18-75."},
    )
    assert response.status_code == 422
    assert "No indexed documents" in response.json()["detail"]


async def test_create_analysis_rejects_unknown_document_ids(client, sample_protocol_text):
    await client.post(
        "/api/documents/upload",
        files={"file": ("P.md", sample_protocol_text.encode(), "text/markdown")},
    )
    response = await client.post(
        "/api/analyses",
        json={
            "change_description": "Change the inclusion age range from 18-65 to 18-75.",
            "document_ids": ["ghost-document"],
        },
    )
    assert response.status_code == 422


async def test_analysis_lifecycle_over_http(client, sample_protocol_text):
    await client.post(
        "/api/documents/upload",
        files={"file": ("P.md", sample_protocol_text.encode(), "text/markdown")},
    )

    created = await client.post(
        "/api/analyses",
        json={"change_description": "Change the inclusion age range from 18-65 to 18-75."},
    )
    assert created.status_code == 202
    analysis_id = created.json()["id"]

    await client.analysis_service.wait()

    detail = await client.get(f"/api/analyses/{analysis_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] in {"COMPLETED", "DEGRADED"}
    assert len(body["agent_runs"]) == 6
    assert body["plan"] is not None
    assert body["report"] is not None
    assert body["validation"] is not None

    events = await client.get(f"/api/analyses/{analysis_id}/events")
    assert events.status_code == 200
    assert events.json()["count"] > 5

    agents = await client.get(f"/api/analyses/{analysis_id}/agents")
    assert agents.json()["count"] == 6

    evidence = await client.get(f"/api/analyses/{analysis_id}/evidence")
    assert evidence.status_code == 200
    payload = evidence.json()
    assert payload["count"] > 0
    assert payload["resolved_count"] == payload["count"]
    # Markdown carries no pages, so the display string must say so.
    assert all(e["page_display"] == "Page unavailable" for e in payload["evidence"])

    report = await client.get(f"/api/analyses/{analysis_id}/report")
    assert report.status_code == 200
    report_body = report.json()
    assert report_body["report"]["executive_summary"]
    assert "not medical advice" in report_body["disclaimer"]

    listing = await client.get("/api/analyses")
    assert listing.json()["count"] == 1


async def test_unknown_analysis_returns_404(client):
    for path in ("", "/events", "/agents", "/evidence", "/report"):
        response = await client.get(f"/api/analyses/no-such-analysis{path}")
        assert response.status_code == 404


async def test_overview_aggregates(client, sample_protocol_text):
    empty = await client.get("/api/overview")
    assert empty.status_code == 200
    assert empty.json()["total_documents"] == 0
    assert empty.json()["average_grounding_score"] is None

    await client.post(
        "/api/documents/upload",
        files={"file": ("P.md", sample_protocol_text.encode(), "text/markdown")},
    )
    created = await client.post(
        "/api/analyses",
        json={"change_description": "Change the inclusion age range from 18-65 to 18-75."},
    )
    await client.analysis_service.wait()

    overview = (await client.get("/api/overview")).json()
    assert overview["total_documents"] == 1
    assert overview["indexed_documents"] == 1
    assert overview["total_analyses"] == 1
    assert overview["completed_analyses"] == 1
    assert overview["average_grounding_score"] is not None
    assert overview["average_agent_success_rate"] == 1.0
    assert created.status_code == 202
