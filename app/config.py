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

    # 실제 개발 Backend 연결 승인 설정
    enable_live_backend: bool = False
    live_backend_approved_origin: str = ""
    live_backend_jwks_url: str = ""

    # Local session persistence
    use_persistent_sessions: bool = False
    use_usage_limits: bool = False
    use_idempotency: bool = False

    # 로컬 JWT 인증 검증 모드
    use_jwt_auth: bool = False
    session_database_path: str = "data/chat_history.db"
    use_mcp_tools: bool = False
    mcp_timeout: float = Field(default=15.0, gt=0, le=60)
    api_timeout: float = 10.0

    llm_provider: str = "openai"
    llm_model: str = "gpt-4.1-mini"
    openai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None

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
