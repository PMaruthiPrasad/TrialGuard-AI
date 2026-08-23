"""Development-time schema initialisation.

For PostgreSQL this also enables the pgvector extension and builds an ivfflat
index for cosine distance. For a real deployment you would run Alembic; this
keeps a fresh clone one command away from working.
"""

from __future__ import annotations

from sqlalchemy import text

from app.config import get_settings
from app.database.session import get_engine
from app.logging_config import get_logger
from app.models import Base  # noqa: F401  (registers all tables)

log = get_logger(__name__)


async def init_db() -> None:
    settings = get_settings()
    engine = get_engine()

    async with engine.begin() as conn:
        if not settings.is_sqlite:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)

    if not settings.is_sqlite:
        # ivfflat needs a populated table to build well; failure here is not fatal.
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_chunks_embedding_cosine "
                        "ON document_chunks USING ivfflat (embedding vector_cosine_ops) "
                        "WITH (lists = 100)"
                    )
                )
        except Exception as exc:  # pragma: no cover - depends on server state
            log.warning("pgvector_index_skipped", error=str(exc))

    log.info("database_initialised", dialect="sqlite" if settings.is_sqlite else "postgresql")
