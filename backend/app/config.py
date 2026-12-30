from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./advanced_tools.db"
    model_provider: str = "mock"
    external_llm_api_key: str = ""
    external_llm_base_url: str = ""

    max_steps_per_run: int = 5
    token_budget_per_run: int = 1000
    default_tool_timeout_sec: float = 5.0
    max_retry_attempts: int = 3
    retry_base_delay_sec: float = 0.05


settings = Settings()
