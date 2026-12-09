from pydantic import ValidationError

from app.clients.adapters import log_validation_error

from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitPermissionError,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.schemas.backend_identity import (
    IdentityMeResponse,
)


def normalize_identity_response(
    payload,
    expected_user_id,
):

    try:

        account = IdentityMeResponse.model_validate(
            payload
        )

    except ValidationError as exc:

        log_validation_error("user_profile", exc)
        # 원본 개인정보 및 검증 오류 내용 노출 금지
        raise BarofitResponseError(
            "Invalid identity response",
            endpoint="user_profile",
        ) from None

    # 인증 사용자와 응답 소유자 검증
    if account.id != expected_user_id:

        raise BarofitPermissionError(
            "Identity response owner mismatch",
            endpoint="user_profile",
        )

    if not account.isOnboarded:

        return {
            "isOnboarded": False,
            "profile": None,
        }

    # 코칭에 필요한 데이터만 반환
    return {
        "isOnboarded": True,
        "profile": account.profile.model_dump(),
    }


class IdentityAdapter:

    def __init__(
        self,
        client: SecureBackendClient,
    ):

        self.client = client

    async def get_user_profile(self):

        payload = await self.client.get(
            BackendEndpoint.USER_PROFILE
        )

        return normalize_identity_response(
            payload,
            expected_user_id=self.client.user_id,
        )
