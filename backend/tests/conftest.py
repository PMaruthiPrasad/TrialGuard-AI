"""Test fixtures.

The whole suite runs against SQLite with the mock provider and the deterministic
hashing embedder, so it needs no database server, no API key and no network.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio

# Environment must be set before app.config is imported anywhere.
os.environ.setdefault("MOCK_LLM_MODE", "true")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("EMBEDDING_DIM", "256")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("LOG_LEVEL", "CRITICAL")


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest_asyncio.fixture
async def db_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    directory = tmp_path_factory.mktemp("db")
    return f"sqlite+aiosqlite:///{(directory / 'test.db').as_posix()}"


@pytest_asyncio.fixture
async def settings(db_url: str, tmp_path: Path):
    """Fresh Settings pointed at a per-test database and upload directory."""
    from app.config import Settings

    return Settings(
        llm_provider="mock",
        mock_llm_mode=True,
        embedding_provider="hash",
        embedding_dim=256,
        database_url=db_url,
        upload_dir=str(tmp_path / "uploads"),
        app_env="test",
        agent_timeout_seconds=30,
        llm_max_retries=2,
    )


@pytest_asyncio.fixture
async def engine(settings) -> AsyncIterator[object]:
    """A clean schema per test, with the global session factory pointed at it."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import app.database.session as session_module
    from app.models import Base

    eng = create_async_engine(settings.database_url, future=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_module._engine = eng
    session_module._sessionmaker = async_sessionmaker(bind=eng, expire_on_commit=False)

    yield eng

    await eng.dispose()
    session_module._engine = None
    session_module._sessionmaker = None


@pytest_asyncio.fixture
async def session(engine) -> AsyncIterator[object]:
    from app.database.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        yield s


@pytest.fixture
def embedder(settings):
    from app.embeddings.hashing import HashingEmbeddingProvider

    return HashingEmbeddingProvider(dim=settings.embedding_dim)


@pytest.fixture
def document_service(settings, embedder):
    from app.services.document_service import DocumentService

    return DocumentService(embedder=embedder, settings=settings)


@pytest.fixture
def retriever(settings, embedder):
    from app.rag.retriever import Retriever
    from app.rag.vector_store import SqliteVectorStore

    return Retriever(embedder=embedder, store=SqliteVectorStore(), settings=settings)


@pytest.fixture
def sample_protocol_text() -> str:
    return """# PROTOCOL TG-TEST

SYNTHETIC DEMO DATA - NOT FOR CLINICAL USE

## 4.1 Inclusion Criteria

1. Age 18 to 65 years, inclusive, at the time of signing informed consent.
2. Documented diagnosis of Type 2 Diabetes Mellitus for at least 6 months.
3. HbA1c between 7.0% and 10.5% inclusive at screening.

## 4.2 Exclusion Criteria

1. Diagnosis of Type 1 Diabetes Mellitus.
2. Estimated glomerular filtration rate below 60 mL/min/1.73 m2 at screening.

## 5.1 Study Procedures

Participants attend visits at Screening, Day 1, Week 12 and Week 24. The
Interactive Response Technology system enforces the age range at randomisation.

## 6 Endpoints

The primary endpoint is change from baseline in HbA1c at Week 24.

## 8 Statistical Considerations

Randomisation is stratified by age stratum, 18-49 years and 50-65 years. The
strata partition exactly the eligible age range defined in Section 4.1.
"""


@pytest_asyncio.fixture
async def indexed_document(session, document_service, sample_protocol_text):
    """One fully ingested document, ready to retrieve against."""
    result = await document_service.ingest(
        session, "PROTOCOL-TG-TEST.md", sample_protocol_text.encode("utf-8")
    )
    await session.commit()
    return result


AGE_CHANGE = "Change the study inclusion age range from 18-65 years to 18-75 years."
