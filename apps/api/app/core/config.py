from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Runtime
    app_env: str = "development"
    app_name: str = "xmetai-food"
    app_version: str = "2.0.0"
    log_level: str = "INFO"

    # Database
    database_url: str = "postgresql+asyncpg://xmetai_food:xmetai_dev_password@127.0.0.1:5432/xmetai_food"
    database_sync_url: str = "postgresql+psycopg://xmetai_food:xmetai_dev_password@127.0.0.1:5432/xmetai_food"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False

    # Redis
    redis_url: str | None = None
    redis_cache_ttl_seconds: int = 300

    # Security / Auth
    jwt_secret_key: str = Field(default="dev-only-change-in-production-min-32-bytes-secret")
    jwt_algorithm: str = "HS256"
    jwt_access_expire_minutes: int = 30
    jwt_refresh_expire_days: int = 14
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # AI (DeepSeek OpenAI-compatible)
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_timeout_seconds: int = 40

    # Embedding (optional)
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_base_url: str = ""
    embedding_dimensions: int = 1024

    # Media / S3
    media_storage_driver: str = "local"  # local | s3
    media_local_root: str = "./storage/media"
    media_public_base_url: str = "http://127.0.0.1:8000/media"
    s3_endpoint_url: str | None = None
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_bucket_name: str = "xmetai-food-media"
    s3_region: str = "us-east-1"

    # Crawler / Ingestion
    crawler_user_agent: str = "XMetaiFoodBot/2.0 (+https://github.com/ShenZhewen/xmetia-food)"
    crawler_timeout_seconds: int = 20
    crawler_default_delay_seconds: float = 1.5
    crawl_proxy_domestic: str = ""
    crawl_proxy_overseas: str = ""
    auto_qa_max_published: int = 5000
    local_ingestion_root: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def deepseek_configured(self) -> bool:
        key = self.deepseek_api_key.strip()
        return bool(key and not key.startswith("replace-with-"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
