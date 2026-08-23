"""TrialGuard AI - FastAPI application.

One service serves both the JSON API under /api and, when the frontend has been
built, the compiled single-page application from the same origin. That keeps the
production deployment to a single container with a single configurable port.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import analyses_router, documents_router, health_router
from app.config import get_settings
from app.database.init_db import init_db
from app.database.session import dispose_engine
from app.llm.factory import provider_status
from app.logging_config import configure_logging, get_logger

settings = get_settings()
configure_logging(settings.log_level, json_output=settings.app_env != "development")
log = get_logger(__name__)

# Where the built frontend lands inside the container (see Dockerfile).
_STATIC_DIR = Path(__file__).resolve().parent / "static"

DESCRIPTION = """
Agentic Clinical Trial Change-Impact & Compliance Copilot.

Specialised agents investigate a proposed documentation or process change, retrieve
evidence through controlled tools, and produce evidence-linked findings that pass
through deterministic Python validation before an auditable report is generated.

**Scope**: engineering and documentation impact only. This service gives no medical
advice, no clinical recommendation and no patient-specific determination.
"""


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    await init_db()
    status = provider_status(settings)
    log.info(
        "application_started",
        app_env=settings.app_env,
        database="sqlite" if settings.is_sqlite else "postgresql",
        provider=status["active_provider"],
        model=status["active_model"],
        fell_back_to_mock=status["fell_back_to_mock"],
        embedding_provider=status["embedding_provider"],
    )
    try:
        yield
    finally:
        await dispose_engine()
        log.info("application_stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="TrialGuard AI",
        description=DESCRIPTION,
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(analyses_router)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return a readable message instead of a raw pydantic error dump."""
        problems = []
        for error in exc.errors():
            location = " -> ".join(str(p) for p in error.get("loc", ()) if p != "body")
            problems.append(f"{location or 'request'}: {error.get('msg')}")
        return JSONResponse(
            status_code=422,
            content={"detail": "; ".join(problems), "error_type": "validation_error"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "error_type": "http_error"},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        # Log the detail; return a generic message so internals are not exposed.
        log.exception("unhandled_error", path=request.url.path, error=str(exc))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "error_type": "internal_error"},
        )

    _mount_frontend(app)
    return app


def _mount_frontend(app: FastAPI) -> None:
    """Serve the built SPA, if it is present."""
    if not _STATIC_DIR.exists():
        log.info("frontend_not_bundled", hint="run the Vite build, or use the dev server")

        @app.get("/", include_in_schema=False)
        async def api_only_root() -> dict[str, str]:
            return {
                "service": "TrialGuard AI",
                "api_docs": "/docs",
                "health": "/api/health",
                "note": "Frontend assets are not bundled in this build.",
            }

        return

    assets = _STATIC_DIR / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    index = _STATIC_DIR / "index.html"

    # response_model=None: the union return type is a Response, not a schema, and
    # FastAPI would otherwise try to build a Pydantic model from it.
    @app.get("/{full_path:path}", include_in_schema=False, response_model=None)
    async def spa_fallback(full_path: str) -> FileResponse | JSONResponse:
        # Anything under /api that reached here is genuinely missing.
        if full_path.startswith("api/"):
            return JSONResponse(
                status_code=404, content={"detail": "Not found", "error_type": "http_error"}
            )
        candidate = (_STATIC_DIR / full_path).resolve()
        if (
            full_path
            and _STATIC_DIR.resolve() in candidate.parents
            and candidate.is_file()
        ):
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=False)
