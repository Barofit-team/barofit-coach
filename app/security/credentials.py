import time

from dataclasses import dataclass, field

from pydantic import SecretStr

from app.security.principal import (
    AuthenticatedPrincipal,
)

from app.security.auth_policy import (
    AuthenticationError,
    MAX_TOKEN_LENGTH,
)


@dataclass(frozen=True, slots=True)
class BackendCredentials:

    principal: AuthenticatedPrincipal

    access_token: SecretStr = field(
        repr=False,
        compare=False,
    )

    def __post_init__(self):

        if not isinstance(self.access_token, SecretStr):

            raise TypeError(
                "Access token must use SecretStr"
            )

        token = self.access_token.get_secret_value()

        if (
            not 1 <= len(token) <= MAX_TOKEN_LENGTH
            or token.count(".") != 2
            or any(char.isspace() for char in token)
        ):

            raise AuthenticationError(
                "Invalid credential format"
            )

    @property
    def user_id(self):

        return self.principal.owner_id

    def ensure_valid(self, now=None):

        current = (
            time.time()
            if now is None
            else now
        )

        # 백엔드 전달 시 만료된 토큰 사용 금지
        if current >= self.principal.expires_at:

            raise AuthenticationError(
                "Backend credentials expired"
            )

    def authorization_headers(self):

        self.ensure_valid()

        return {
            "Authorization": (
                "Bearer "
                + self.access_token.get_secret_value()
            )
        }
