"""Application configuration.

Every environment-specific value is read from the environment (or a `.env` file).
Nothing here is hard-coded to a deployment: provider selection, model names, cloud
project, database URL, ports and limits are all overridable.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderName = Literal["vertex_ai", "anthropic", "openai", "mock"]
EmbeddingProviderName = Literal["auto", "vertex_ai", "openai", "hash"]

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed application settings sourced from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", Path(".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- application -------------------------------------------------
    app_env: str = "development"
    port: int = 8000
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # ---- LLM provider selection --------------------------------------
    llm_provider: ProviderName = "vertex_ai"
    # Hard override: when true the mock provider is used regardless of LLM_PROVIDER.
    mock_llm_mode: bool = False

    # Google Vertex AI (Application Default Credentials - no JSON key).
    google_cloud_project: str = ""
    google_cloud_location: str = "us-central1"
    vertex_model: str = "gemini-2.5-flash"
    # Gemini 2.5 burns output tokens on internal reasoning. 0 disables thinking
    # (fast, cheap, predictable structured output), -1 enables dynamic thinking,
    # and an empty value leaves the model default alone.
    vertex_thinking_budget: int | None = 0

    # Anthropic
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5"

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # ---- embeddings ---------------------------------------------------
    # "auto" derives the embedding backend from llm_provider, falling back to the
    # deterministic offline hashing embedder when no cloud embedding API applies.
    embedding_provider: EmbeddingProviderName = "auto"
    embedding_model: str = ""
    embedding_dim: int = 768

    # ---- storage ------------------------------------------------------
    # Production must set DATABASE_URL (see .env.example). The SQLite default exists
    # so a fresh clone degrades to a working local demo instead of failing to boot.
    database_url: str = "sqlite+aiosqlite:///./trialguard.db"
    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 25

    # ---- retrieval ----------------------------------------------------
    chunk_target_chars: int = 900
    chunk_overlap_chars: int = 150
    retrieval_top_k: int = 6

    # ---- agent execution ----------------------------------------------
    agent_timeout_seconds: int = 120
    llm_max_retries: int = 3
    llm_retry_base_delay: float = 0.5
    max_tool_iterations: int = 4
    llm_max_output_tokens: int = 4096

    # ---- cost ----------------------------------------------------------
    pricing_file: str = ""

    @field_validator("embedding_dim")
    @classmethod
    def _positive_dim(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("EMBEDDING_DIM must be positive")
        return v

    # ---- derived helpers ------------------------------------------------
    @property
    def effective_provider(self) -> ProviderName:
        """Provider actually requested, honouring the MOCK_LLM_MODE override."""
        return "mock" if self.mock_llm_mode else self.llm_provider

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir).expanduser()
        return p if p.is_absolute() else (_REPO_ROOT / p).resolve()

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def pricing_path(self) -> Path:
        if self.pricing_file:
            return Path(self.pricing_file)
        return Path(__file__).resolve().parent / "resources" / "pricing.yaml"

    def resolved_embedding_provider(self) -> str:
        """Concrete embedding backend after resolving 'auto'."""
        if self.embedding_provider != "auto":
            return self.embedding_provider
        if self.effective_provider == "vertex_ai" and self.google_cloud_project:
            return "vertex_ai"
        if self.effective_provider == "openai" and self.openai_api_key:
            return "openai"
        # Anthropic has no embeddings API; mock/offline uses the hashing embedder.
        return "hash"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    """Test helper - drop the cached Settings so env changes take effect."""
    get_settings.cache_clear()
