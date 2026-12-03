from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # infra
    database_url: str = "postgresql+psycopg2://invoice:invoice@db:5432/invoice"
    redis_url: str = "redis://redis:6379/0"
    celery_eager: bool = False  # True = run tasks inline (no Redis needed, dev only)

    # security
    secret_key: str = "change-me-in-production"
    access_token_minutes: int = 60
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    cors_origins: str = "http://localhost:5173"
    frontend_url: str = "http://localhost:5173"
    first_admin_email: str = "admin@example.com"
    first_admin_password: str = "Admin@12345"

    # uploads
    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 10

    # extraction
    anthropic_api_key: str = ""
    extraction_model: str = "claude-sonnet-5-5"
    confidence_threshold: float = 0.80
    max_extraction_retries: int = 3

    # workflow
    reminder_after_hours: int = 48
    base_currency: str = "INR"
    fx_rates: dict[str, float] = {"INR": 1.0, "USD": 83.0, "EUR": 90.0, "GBP": 105.0, "AED": 22.6}

    # email (leave smtp_host empty to just log emails)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "invoices@example.com"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
