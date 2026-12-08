from pathlib import Path

from app.repositories.database import (
    PROJECT_ROOT,
    DEFAULT_DATABASE_PATH,
)


def validate_live_auth_mode(settings):

    from app.security.auth_config import get_auth_settings
    from app.clients.live_backend_factory import build_live_policy

    # 실제 Backend 연결에 필요한 보호 기능
    if not all((
        settings.use_jwt_auth,
        settings.use_mock_llm,
        settings.use_mcp_tools,
        settings.use_persistent_sessions,
        settings.use_usage_limits,
        settings.use_idempotency,
    )):

        raise RuntimeError(
            "Live backend requires authenticated protected mode"
        )

    try:

        build_live_policy(
            settings,
            get_auth_settings(),
        )

    except (RuntimeError, ValueError) as exc:

        raise RuntimeError(
            "Live backend configuration rejected"
        ) from None

    # PostgreSQL(RDS) 설정 시 별도 파일 경로 검증 생략
    if settings.has_postgres_config():
        settings.build_postgres_dsn()
        return

    # 실제 연동용 DB를 기존 Mock DB와 분리
    path = Path(
        settings.session_database_path
    ).expanduser()

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    live_root = PROJECT_ROOT / "data" / "live-dev"

    if live_root.resolve() != live_root:

        raise RuntimeError(
            "Live database directory must not be redirected"
        )

    if not path.resolve().is_relative_to(live_root):

        raise RuntimeError(
            "Live backend requires a separate live database"
        )


def validate_auth_mode(settings):

    # 실제 Backend 환경은 별도의 승인 정책 적용
    if not settings.use_mock_api:

        validate_live_auth_mode(settings)
        return

    if not settings.use_jwt_auth:
        return

    # 실제 운영 API 및 외부 LLM 사용 차단
    if (
        settings.app_env != "local"
        or not settings.use_mock_api
        or not settings.use_mock_llm
        or not settings.use_persistent_sessions
        or not settings.use_usage_limits
        or not settings.use_idempotency
    ):

        raise RuntimeError(
            "JWT testing requires local mock API, "
            "mock LLM, persistence, usage and idempotency"
        )

    path = Path(
        settings.session_database_path
    ).expanduser()

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    # 기존 개발 DB에 인증 마이그레이션 적용 금지
    if path.resolve() == DEFAULT_DATABASE_PATH.resolve():

        raise RuntimeError(
            "JWT testing requires a separate database"
        )
