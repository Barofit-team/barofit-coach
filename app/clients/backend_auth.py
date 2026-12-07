from app.security.credential_context import (
    require_backend_credentials,
)

from app.security.auth_policy import (
    AuthenticationError,
)


def build_backend_authorization(
    expected_user_id,
):

    credentials = require_backend_credentials()

    # 요청 사용자와 인증 정보의 소유자 일치 검증
    if credentials.user_id != expected_user_id:

        raise AuthenticationError(
            "Backend credential owner mismatch"
        )

    return credentials.authorization_headers()
