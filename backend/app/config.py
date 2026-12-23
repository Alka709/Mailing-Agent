"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

# Prefer backend/.env as specified, with fallback to project root .env
load_dotenv(BACKEND_DIR / ".env", override=False)
load_dotenv(PROJECT_ROOT / ".env", override=False)


def normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs to use the installed psycopg v3 SQLAlchemy driver."""
    trimmed = url.strip()
    if trimmed.startswith("postgres://"):
        return "postgresql+psycopg://" + trimmed[len("postgres://") :]
    if trimmed.startswith("postgresql://"):
        return "postgresql+psycopg://" + trimmed[len("postgresql://") :]
    return trimmed


class Settings(BaseSettings):
    """Runtime settings sourced from environment variables."""

    apollo_api_key: str = ""
    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-2.5-flash"
    llm_provider: str = "openai"
    tavily_api_key: Optional[str] = None
    firecrawl_api_key: Optional[str] = None
    firecrawl_base_url: str = "https://api.firecrawl.dev/v2"
    firecrawl_page_limit: int = 8
    tavily_base_url: str = "https://api.tavily.com"
    research_timeout_seconds: float = 45.0
    database_url: str = ""
    apollo_base_url: str = "https://api.apollo.io/api/v1"
    apollo_timeout_seconds: float = 30.0
    hunter_api_key: Optional[str] = None
    hunter_base_url: str = "https://api.hunter.io/v2"
    hunter_timeout_seconds: float = 30.0
    crustdata_api_key: Optional[str] = None
    crustdata_base_url: str = "https://api.crustdata.com"
    crustdata_api_version: str = "2025-11-01"
    crustdata_timeout_seconds: float = 45.0
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(PROJECT_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return normalized SQLAlchemy connection URL."""
        if not self.database_url:
            raise ValueError("DATABASE_URL environment variable is not set.")
        return normalize_database_url(self.database_url)

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
