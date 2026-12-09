from fastapi import HTTPException

from app.config import get_settings

from app.security.auth_config import get_auth_settings

from app.clients.live_backend_factory import (
    build_live_policy,
    open_live_backend,
)


def validate_live_execution(settings):

    # 실제 연결에 필요한 보호 기능을 모두 활성화
    required = (
        settings.app_env == "local"
        and settings.use_jwt_auth
        and settings.use_mcp_tools
        and settings.use_persistent_sessions
        and settings.use_usage_limits
        and settings.use_idempotency
    )

    if not required:

        raise HTTPException(
            status_code=503,
            detail={
                "code": "unsupported_environment",
                "message": "실제 Backend 실행 환경이 올바르지 않습니다.",
            },
        )

    try:

        return build_live_policy(
            settings,
            get_auth_settings(),
        )

    except (RuntimeError, ValueError):

        raise HTTPException(
            status_code=503,
            detail={
                "code": "unsupported_environment",
                "message": "승인된 Backend 설정을 확인해 주세요.",
            },
        ) from None


def get_authenticated_backend_factory():

    settings = get_settings()

    # 기존 Mock 환경 유지
    if settings.use_mock_api:
        return None

    validate_live_execution(settings)

    return open_live_backend


def get_authenticated_coaching_generator():

    settings = get_settings()

    if settings.use_mock_api or settings.use_mock_llm:
        return None

    validate_live_execution(settings)

    from app.agent.llm_client import create_llm_client
    from app.services.backend_coaching.llm_response_generator import (
        CoachingResponseGenerator,
    )

    try:
        llm_client = create_llm_client()
    except RuntimeError:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "unsupported_environment",
                "message": "LLM 클라이언트 구성을 확인해 주세요.",
            },
        ) from None

    return CoachingResponseGenerator(
        llm_client,
        timeout=settings.llm_timeout,
        personalized=True,
    )


def validate_coaching_generator_mode(
    factory,
    generator,
):

    if generator is None:
        return

    from app.services.backend_coaching.llm_response_generator import (
        CoachingResponseGenerator,
    )

    if (
        factory is None
        or not isinstance(
            generator,
            CoachingResponseGenerator,
        )
    ):

        raise HTTPException(
            status_code=503,
            detail={
                "code": "unsupported_environment",
                "message": "코칭 생성 환경이 올바르지 않습니다.",
            },
        )

    # 기존 인증 실행 환경 제한 유지
    validate_backend_agent_mode(factory)


def validate_backend_agent_mode(factory):

    if factory is None:

        return

    settings = get_settings()

    # 승인된 Live Factory만 실제 환경에서 사용
    if not settings.use_mock_api:

        validate_live_execution(settings)

        if factory is not open_live_backend:

            raise HTTPException(
                status_code=503,
                detail={
                    "code": "unsupported_environment",
                    "message": "승인되지 않은 Backend 연결입니다.",
                },
            )

        return

    allowed = (
        settings.app_env == "local"
        and settings.use_jwt_auth
        and settings.use_mock_api
        and settings.use_mock_llm
        and settings.use_mcp_tools
        and settings.use_persistent_sessions
        and settings.use_usage_limits
        and settings.use_idempotency
    )

    if not allowed or not callable(factory):

        raise HTTPException(
            status_code=503,
            detail={
                "code": "unsupported_environment",
                "message": "인증 코칭 실행 환경이 올바르지 않습니다.",
            },
        )
