from functools import lru_cache

from fastapi import Depends, HTTPException, Request

from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

from app.security.auth_config import (
    get_auth_settings,
)

from app.security.auth_policy import (
    AuthenticationError,
    AuthenticationUnavailableError,
)

from app.security.jwt_validator import JWTValidator
from app.security.jwks_provider import JWKSProvider

from app.security.principal import (
    AuthenticatedPrincipal,
)


bearer_scheme = HTTPBearer(
    auto_error=False,
)


@lru_cache(maxsize=1)
def get_jwt_validator():

    settings = get_auth_settings()

    if not settings.jwt_jwks_url:

        return None

    try:

        provider = JWKSProvider(
            url=settings.jwt_jwks_url,
            allow_local_http=(
                settings.jwt_allow_local_http
            ),
        )

    except ValueError:

        return None

    return JWTValidator(provider)


def invalid_token():

    return HTTPException(
        status_code=401,
        headers={
            "WWW-Authenticate": "Bearer",
        },
        detail={
            "code": "AUTH_INVALID_TOKEN",
            "message": "로그인 정보를 확인할 수 없습니다.",
        },
    )


async def require_authenticated_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    validator=Depends(get_jwt_validator),
) -> AuthenticatedPrincipal:

    # 중복 Authorization 헤더 거부
    headers = request.headers.getlist(
        "authorization"
    )

    if len(headers) != 1:

        raise invalid_token()

    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
    ):

        raise invalid_token()

    if validator is None:

        raise HTTPException(
            status_code=503,
            detail={
                "code": "AUTH_SERVICE_UNAVAILABLE",
                "message": "인증 서비스를 사용할 수 없습니다.",
            },
        )

    try:

        return await validator.validate(
            credentials.credentials
        )

    except AuthenticationError:

        raise invalid_token() from None

    except AuthenticationUnavailableError:

        raise HTTPException(
            status_code=503,
            detail={
                "code": "AUTH_SERVICE_UNAVAILABLE",
                "message": "인증 서비스를 사용할 수 없습니다.",
            },
        ) from None
