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
    smtp_host: str = "localhost"
    smtp_port: int = 1025                       # Mailpit test inbox
    mail_from: str = "service@greatlakescomfort.example"
    # Safety: refuse to email through anything but a local test inbox
    allow_real_email: bool = False
    log_level: str = "INFO"


settings = Settings()
