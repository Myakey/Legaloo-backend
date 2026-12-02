from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres (Supabase) connection string, pgvector enabled.
    database_url: str = ""

    # Embeddings + generation.
    gemini_api_key: str = ""
    embedding_model: str = "gemini-embedding-001"
    # Lite models: fast, and the least likely to 503 under load on the free tier.
    llm_model: str = "gemini-3.5-flash-lite"
    # Comma-separated, tried in order when the model before fails before streaming
    # any text (503 overloaded, 404 retired, 429 rate limit, timeout).
    llm_fallback_models: str = "gemini-flash-lite-latest,gemini-3.1-flash-lite"

    # Retrieval behaviour.
    top_k: int = 5
    max_context_chars: int = 6000
    # Chunks below this cosine similarity are dropped. Measured with
    # gemini-embedding-001 at 768 dims: on-topic questions 0.69-0.78,
    # off-topic ones 0.54-0.59. Re-check after changing the embedding model.
    min_score: float = 0.65

    # Browser origins allowed to call the API (the Next.js admin), comma-separated,
    # e.g. "http://localhost:3000,https://legaloo-admin.vercel.app". Empty = CORS off.
    cors_origins: str = ""

    # Auth (HS256 JWT). Must be set in every environment; tokens can't be issued without it.
    jwt_secret: str = ""
    jwt_expire_days: int = 30

    # Cloudinary (lesson illustrations). Only scripts/upload_images.py needs the key
    # and secret, so keep those out of Vercel; the cloud name alone builds image URLs.
    cloudinary_cloud_name: str = ""
    cloudinary_api_key: str = ""
    cloudinary_api_secret: str = ""

    @field_validator(
        "database_url",
        "gemini_api_key",
        "embedding_model",
        "llm_model",
        "jwt_secret",
        "cloudinary_cloud_name",
        "cloudinary_api_key",
        "cloudinary_api_secret",
    )
    @classmethod
    def _strip(cls, v: str) -> str:
        # Values pasted into a dashboard often carry a trailing newline, spaces or
        # quotes. A newline in the Gemini key makes httpx refuse the header
        # ("Illegal header value") before any request is sent.
        return v.strip().strip("\"'").strip()

    @property
    def llm_models(self) -> list[str]:
        fallbacks = [m.strip() for m in self.llm_fallback_models.split(",")]
        return list(dict.fromkeys([self.llm_model, *filter(None, fallbacks)]))

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
