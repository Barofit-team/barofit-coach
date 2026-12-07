from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Barofit AI Coach"
    app_version: str = "0.1.0"
    app_env: str = "local"

    host: str = "127.0.0.1"
    port: int = 8000

    barofit_api_base_url: str = "http://127.0.0.1:8080"
    use_mock_api: bool = True
    api_timeout: float = 10.0

    llm_provider: str = "openai"
    llm_model: str = "gpt-4.1-mini"
    openai_api_key: SecretStr | None = None

    use_mock_llm: bool = True
    llm_timeout: float = 30.0
    llm_max_output_tokens: int = 1500

    agent_max_iterations: int = Field(
        default=5,
        ge=1,
        le=10,
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
