"""Health and non-secret configuration endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database.session import get_session
from app.llm.factory import provider_status
from app.rag.extractors import SUPPORTED_EXTENSIONS
from app.schemas.api import ConfigResponse, HealthResponse

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Liveness and dependency check")
async def health(
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    reachable = True
    try:
        await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - the endpoint reports the failure, it does not raise
        reachable = False

    return HealthResponse(
        status="ok" if reachable else "degraded",
        app_env=settings.app_env,
        database="sqlite" if settings.is_sqlite else "postgresql",
        database_reachable=reachable,
        provider=provider_status(settings),
    )


@router.get("/config", response_model=ConfigResponse, summary="Active runtime configuration")
async def config(settings: Settings = Depends(get_settings)) -> ConfigResponse:
    """Which provider and model are live.

    Deliberately returns no key, token or credential of any kind.
    """
    status_payload = provider_status(settings)
    return ConfigResponse(
        requested_provider=str(status_payload["requested_provider"]),
        active_provider=str(status_payload["active_provider"]),
        active_model=str(status_payload["active_model"]),
        fell_back_to_mock=bool(status_payload["fell_back_to_mock"]),
        availability=dict(status_payload["availability"]),
        embedding_provider=str(status_payload["embedding_provider"]),
        embedding_dim=int(status_payload["embedding_dim"]),
        max_upload_size_mb=settings.max_upload_size_mb,
        supported_file_types=sorted(SUPPORTED_EXTENSIONS),
    )
