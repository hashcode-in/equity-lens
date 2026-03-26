from functools import lru_cache
from typing import Literal, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    database_url: str
    database_url_sync: str

    # Redis / Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # ── LLM Provider ──────────────────────────────────────────────────────────
    # Set LLM_PROVIDER to "openai", "anthropic", or "google"
    llm_provider: Literal["openai", "anthropic", "google"] = "openai"

    # Set EMBEDDING_PROVIDER to "openai" or "google"
    # Note: Anthropic has no embeddings API — if llm_provider=anthropic you
    # must set embedding_provider=google and supply a GOOGLE_API_KEY.
    embedding_provider: Literal["openai", "google"] = "openai"

    # API keys — only the ones you're using need to be set
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    google_api_key: Optional[str] = None

    # Model names (sensible defaults for each provider)
    # OpenAI
    openai_chat_model: str = "gpt-4o-mini"
    openai_strong_model: str = "gpt-4o"
    openai_embedding_model: str = "text-embedding-3-small"
    # Anthropic
    anthropic_chat_model: str = "claude-haiku-4-5-20251001"
    anthropic_strong_model: str = "claude-sonnet-4-6"
    # Google
    google_chat_model: str = "gemini-1.5-flash"
    google_strong_model: str = "gemini-1.5-pro"
    google_embedding_model: str = "models/text-embedding-004"

    # RAG
    chunk_size: int = 512
    chunk_overlap: int = 64
    top_k_results: int = 6
    hybrid_alpha: float = 0.7

    # Application
    app_env: str = "development"
    log_level: str = "INFO"
    secret_key: str = "change-me"
    document_store_path: str = "/app/documents"

    @property
    def chat_model(self) -> str:
        return {
            "openai": self.openai_chat_model,
            "anthropic": self.anthropic_chat_model,
            "google": self.google_chat_model,
        }[self.llm_provider]

    @property
    def strong_model(self) -> str:
        return {
            "openai": self.openai_strong_model,
            "anthropic": self.anthropic_strong_model,
            "google": self.google_strong_model,
        }[self.llm_provider]

    @property
    def embedding_model(self) -> str:
        return {
            "openai": self.openai_embedding_model,
            "google": self.google_embedding_model,
        }[self.embedding_provider]

    @property
    def embedding_dim(self) -> int:
        """Vector dimension — must match the pgvector column size."""
        return 768 if self.embedding_provider == "google" else 1536


@lru_cache
def get_settings() -> Settings:
    return Settings()
