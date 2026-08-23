# TrialGuard AI - single application image.
#
# Stage 1 builds the React frontend; stage 2 runs the FastAPI backend and serves the
# compiled assets from the same origin, so the deployment is one service on one
# configurable port.

# ---------------------------------------------------------------- frontend build
FROM node:22-alpine AS frontend

WORKDIR /build

# Install dependencies first so the layer caches independently of source changes.
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build


# ------------------------------------------------------------------- app runtime
FROM python:3.12-slim AS runtime

# PYTHONUNBUFFERED keeps logs flowing to the container runtime immediately.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# libmagic is not needed - file types are verified from magic bytes in Python.
# curl is only used by the container healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml ./backend/pyproject.toml
COPY backend/app ./backend/app
RUN pip install ./backend

# The compiled SPA is served by FastAPI from app/static.
COPY --from=frontend /build/dist ./backend/app/static

COPY data ./data
COPY scripts ./scripts

# Run as an unprivileged user; uploads must be writable by it.
RUN useradd --create-home --uid 10001 trialguard \
    && mkdir -p /app/uploads \
    && chown -R trialguard:trialguard /app
USER trialguard

WORKDIR /app/backend

# PORT is supplied by the platform (Railway sets it); 8000 is only a local default.
ENV PORT=8000 \
    UPLOAD_DIR=/app/uploads \
    APP_ENV=production

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/api/health" || exit 1

# exec form via sh -c: JSON form keeps signal handling correct, and sh expands
# ${PORT} at runtime rather than baking it in at build time.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
