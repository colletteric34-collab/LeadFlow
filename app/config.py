"""Settings loaded from environment variables / .env (never hard-coded secrets)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://leadflow:leadflow@localhost:5433/leadflow"
    ai_provider: str = "lmstudio"               # "lmstudio" (free, local) or "anthropic"
    lmstudio_url: str = "http://localhost:1234"
    local_model: str = "google/gemma-3-12b"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"   # fast and cheap; fine for scoring
    company_name: str = "Great Lakes Comfort HVAC"  # simulated business
    log_level: str = "INFO"


settings = Settings()
