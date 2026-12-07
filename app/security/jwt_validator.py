from uuid import UUID

import jwt

from app.security.auth_policy import (
    JWT_ISSUER,
    JWT_AUDIENCE,
    JWT_ALGORITHM,
    JWT_CLOCK_SKEW,
    ACCESS_TOKEN_TTL,
    MAX_TOKEN_LENGTH,
    REQUIRED_CLAIMS,
    AuthenticationError,
)

from app.security.principal import (
    AuthenticatedPrincipal,
)


class JWTValidator:

    def __init__(
        self,
        jwks_provider,
        allowed_roles=("USER",),
    ):

        self.jwks_provider = jwks_provider
        self.allowed_roles = frozenset(allowed_roles)

        if not self.allowed_roles:

            raise ValueError(
                "Allowed roles must not be empty"
            )

    async def validate(
        self,
        token: str,
    ) -> AuthenticatedPrincipal:

        if (
            not isinstance(token, str)
            or not 1 <= len(token) <= MAX_TOKEN_LENGTH
            or token.count(".") != 2
        ):

            raise AuthenticationError(
                "Invalid access token"
            )

        try:

            header = jwt.get_unverified_header(token)

        except (jwt.PyJWTError, ValueError, TypeError):

            raise AuthenticationError(
                "Invalid access token"
            ) from None

        # JWT가 지정한 알고리즘을 그대로 신뢰하지 않음
        if header.get("alg") != JWT_ALGORITHM:

            raise AuthenticationError(
                "Invalid signing algorithm"
            )

        if any(
            name in header
            for name in ("jku", "jwk", "x5u", "crit")
        ):

            raise AuthenticationError(
                "Unsupported JWT header"
            )

        kid = header.get("kid")

        if (
            not isinstance(kid, str)
            or not 1 <= len(kid) <= 128
        ):

            raise AuthenticationError(
                "Invalid key ID"
            )

        # 신뢰된 JWKS Provider만 사용
        public_key = await self.jwks_provider.get_key(
            kid
        )

        try:

            claims = jwt.decode(
                token,
                public_key,
                algorithms=[JWT_ALGORITHM],
                issuer=JWT_ISSUER,
                audience=JWT_AUDIENCE,
                leeway=JWT_CLOCK_SKEW,
                options={
                    "require": list(REQUIRED_CLAIMS),
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iat": True,
                    "verify_nbf": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )

            user_id = UUID(claims["sub"])
            token_id = UUID(claims["jti"])

            role = claims["role"]
            issued_at = claims["iat"]
            expires_at = claims["exp"]

            if (
                type(issued_at) is not int
                or type(expires_at) is not int
            ):

                raise ValueError(
                    "Invalid timestamp type"
                )

            if (
                expires_at <= issued_at
                or expires_at - issued_at
                > ACCESS_TOKEN_TTL
            ):

                raise ValueError(
                    "Invalid token lifetime"
                )

            if (
                not isinstance(role, str)
                or role not in self.allowed_roles
            ):

                raise ValueError("Invalid role")

            return AuthenticatedPrincipal(
                user_id=user_id,
                role=role,
                token_id=token_id,
                issued_at=issued_at,
                expires_at=expires_at,
            )

        except (
            jwt.PyJWTError,
            ValueError,
            TypeError,
            AttributeError,
            OverflowError,
            KeyError,
        ):

            raise AuthenticationError(
                "Invalid access token"
            ) from None
