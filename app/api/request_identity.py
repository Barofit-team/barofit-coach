from pydantic import SecretStr

from app.security.credentials import BackendCredentials

from fastapi import Depends, Request, HTTPException

from fastapi.security import (
    HTTPAuthorizationCredentials,
)

from app.config import get_settings

from app.api.auth_dependencies import (
    bearer_scheme,
    get_jwt_validator,
    require_authenticated_user,
)

from app.repositories.ownership import MOCK_USER_ID

from app.security.auth_runtime import validate_auth_mode


async def get_request_user_id(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    validator=Depends(get_jwt_validator),
):

    settings = get_settings()

    # 기존 명시적 Mock 모드
    if not settings.use_jwt_auth:

        if request.headers.getlist("authorization"):

            raise HTTPException(
                status_code=403,
                detail="JWT authentication is disabled",
            )

        return MOCK_USER_ID

    try:

        validate_auth_mode(settings)

    except RuntimeError:

        raise HTTPException(
            status_code=503,
            detail="Invalid authentication configuration",
        ) from None

    # JWT 인증 실패 시 Mock 사용자로 전환하지 않음
    principal = await require_authenticated_user(
        request=request,
        credentials=credentials,
        validator=validator,
    )

    # 검증을 완료한 토큰만 요청 객체에 보관
    request.state.backend_credentials = BackendCredentials(
        principal=principal,
        access_token=SecretStr(
            credentials.credentials
        ),
    )

    return principal.owner_id
