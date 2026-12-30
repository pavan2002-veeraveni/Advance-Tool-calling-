import os
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_DATABASE_URL = (
    "sqlite:////tmp/advanced_tools.db"
    if os.environ.get("VERCEL")
    else "sqlite:///./advanced_tools.db"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = _DEFAULT_DATABASE_URL

    @field_validator("database_url", mode="after")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        # Neon / Vercel Postgres supply postgres:// or postgresql:// URLs;
        # normalize to psycopg v3 dialect installed by this project.
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value[len("postgres://"):]
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value[len("postgresql://"):]
        return value
    model_provider: str = "mock"
    external_llm_api_key: str = ""
    external_llm_base_url: str = ""

    max_steps_per_run: int = 5
    token_budget_per_run: int = 1000
    default_tool_timeout_sec: float = 5.0
    max_retry_attempts: int = 3
    retry_base_delay_sec: float = 0.05


settings = Settings()
