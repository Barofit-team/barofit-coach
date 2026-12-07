from app.security.auth_policy import AuthenticationError

from app.security.credential_context import (
    require_backend_credentials,
    require_credential_lease,
)

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
)


class MCPAuthBoundary:

    def __init__(self):

        self._active = False

        self._lease = self._require_lease()

        self._credentials = self._require_credentials()

        self._active = True

    @staticmethod
    def _require_lease():

        try:

            return require_credential_lease()

        except AuthenticationError:

            raise BarofitAuthenticationError(
                "MCP credential lease unavailable"
            ) from None

    @staticmethod
    def _require_credentials():

        try:

            return require_backend_credentials()

        except AuthenticationError:

            raise BarofitAuthenticationError(
                "MCP authentication unavailable"
            ) from None

    @property
    def user_id(self):

        return self.verify().user_id

    def verify(self):

        if not self._active:

            raise BarofitAuthenticationError(
                "MCP authentication boundary closed"
            )

        current = self._require_credentials()

        current_lease = self._require_lease()

        # 사용자 및 인증 객체 일치 검증
        if current is not self._credentials:

            raise BarofitPermissionError(
                "MCP request credential mismatch"
            )

        # 동일 Credential의 다른 요청 재사용 차단
        if current_lease is not self._lease:

            raise BarofitPermissionError(
                "MCP request lease mismatch"
            )

        if not self._lease.active:

            raise BarofitAuthenticationError(
                "MCP credential lease revoked"
            )

        return current

    def close(self):

        # 상위 요청의 Lease 자체는 폐기하지 않음
        self._active = False
        self._credentials = None
        self._lease = None

    def __repr__(self):

        return (
            f"MCPAuthBoundary(active={self._active})"
        )
