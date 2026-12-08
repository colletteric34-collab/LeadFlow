"""Settings loaded from environment variables / .env (never hard-coded secrets)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://leadflow:leadflow@localhost:5433/leadflow"
    anthropic_api_key: str = ""
    log_level: str = "INFO"


settings = Settings()
