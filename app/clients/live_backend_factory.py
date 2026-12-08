"""승인된 개발 Backend 연결 Factory."""

from contextlib import asynccontextmanager

from app.config import get_settings

from app.clients.live_backend_policy import (
    LiveBackendPolicy,
    validate_jwks_url,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.security.credential_context import (
    require_backend_credentials,
)

from app.security.auth_config import (
    get_auth_settings,
)


def build_live_policy(settings, auth_settings):

    # 초기 실제 연동에서는 외부 LLM 사용 차단
    if (
        getattr(settings, "enable_live_backend", False) is not True
        or settings.use_mock_api
        or not settings.use_jwt_auth
        or not settings.use_mock_llm
    ):

        raise RuntimeError(
            "Live backend configuration is not approved"
        )

    policy = LiveBackendPolicy(
        enabled=settings.enable_live_backend,
        approved_origin=settings.live_backend_approved_origin,
        jwks_url=settings.live_backend_jwks_url,
    )

    policy.validate(
        app_env=settings.app_env,
        base_url=settings.barofit_api_base_url,
    )

    approved_jwks = validate_jwks_url(
        policy.jwks_url
    )

    actual_jwks = validate_jwks_url(
        auth_settings.jwt_jwks_url
    )

    if (
        approved_jwks != actual_jwks
        or auth_settings.jwt_allow_local_http
    ):

        raise RuntimeError(
            "Live JWKS configuration mismatch"
        )

    return policy


@asynccontextmanager
async def open_live_backend():

    settings = get_settings()

    auth_settings = get_auth_settings()

    # 연결 전에 승인된 환경인지 검증
    policy = build_live_policy(
        settings,
        auth_settings,
    )

    credentials = require_backend_credentials()

    async with SecureBackendClient(
        base_url=settings.barofit_api_base_url,
        trusted_origins=[
            policy.approved_origin,
        ],
        user_id=credentials.user_id,
        timeout=settings.api_timeout,
        live_policy=policy,
    ) as client:

        yield client
