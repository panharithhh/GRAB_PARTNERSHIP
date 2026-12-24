"""All settings come from .env or Render. The app does not start if a required one is missing."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    telegram_bot_token: str = Field(min_length=1)
    telegram_webhook_secret: str = Field(min_length=16)
    telegram_staff_group_id: int = 0

    supabase_url: str = Field(min_length=1)
    supabase_secret_key: str = Field(min_length=1)

    cron_secret: str = Field(min_length=16)
    frontend_url: str = "http://localhost:3000"

    # needed later, by the person who builds that part
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""  # Jev, for the advice


@lru_cache
def settings() -> Settings:
    return Settings()
