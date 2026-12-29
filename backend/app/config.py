from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = Field(min_length=1)
    redis_url: str = "redis://localhost:6380/0"
    allowed_destination_origins: list[str] = ["http://demo-receiver:9000"]
    delivery_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    max_delivery_attempts: int = Field(default=3, ge=1, le=20)
    retry_base_delay_seconds: float = Field(default=2.0, gt=0, le=3600)
    retry_max_delay_seconds: float = Field(default=300.0, gt=0, le=86400)
    retry_dispatch_interval_seconds: float = Field(default=2.0, gt=0, le=60)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
