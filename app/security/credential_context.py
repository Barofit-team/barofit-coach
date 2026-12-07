from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from app.security.credentials import (
    BackendCredentials,
)

from app.security.auth_policy import (
    AuthenticationError,
)


@dataclass(slots=True)
class CredentialLease:

    credentials: BackendCredentials | None = field(
        repr=False,
        default=None,
    )

    active: bool = True

    def revoke(self):

        # 모든 공유 컨텍스트의 인증 정보 조회 차단
        self.active = False
        self.credentials = None

    def get(self):

        if not self.active:
            return None

        return self.credentials


_credentials: ContextVar[
    CredentialLease | None
] = ContextVar(
    "backend_credentials",
    default=None,
)


def get_current_credentials():

    lease = _credentials.get()

    if lease is None:
        return None

    return lease.get()


def require_backend_credentials():

    credentials = get_current_credentials()

    if credentials is None:

        raise AuthenticationError(
            "Backend credentials required"
        )

    credentials.ensure_valid()

    return credentials


def require_credential_lease():

    # 유효한 인증 정보가 존재하는 현재 Lease만 반환
    require_backend_credentials()

    lease = _credentials.get()

    if lease is None or not lease.active:

        raise AuthenticationError(
            "Active credential lease required"
        )

    return lease


@contextmanager
def bind_backend_credentials(credentials):

    if (
        credentials is not None
        and not isinstance(
            credentials,
            BackendCredentials,
        )
    ):

        raise TypeError(
            "Invalid credential context"
        )

    lease = CredentialLease(
        credentials=credentials,
    )

    context_token = _credentials.set(lease)

    try:

        yield credentials

    finally:

        # 자식 Task에 상속된 Lease도 함께 폐기
        lease.revoke()

        _credentials.reset(context_token)
