import time

from uuid import uuid4

import jwt
import pytest

from cryptography.hazmat.primitives.asymmetric import rsa

from app.security.jwt_validator import JWTValidator
from app.security.auth_policy import (
    AuthenticationError,
)


class LocalKeyProvider:

    def __init__(self, key):

        self.key = key

    async def get_key(self, kid):

        if kid != "test-kid":

            raise AuthenticationError(
                "Unknown signing key"
            )

        return self.key


@pytest.fixture(scope="module")
def keys():

    private = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    return private, private.public_key()


@pytest.fixture
def claims():

    now = int(time.time())

    return {
        "sub": str(uuid4()),
        "iss": "barofit-identity",
        "aud": ["barofit-api"],
        "iat": now,
        "exp": now + 900,
        "jti": str(uuid4()),
        "role": "USER",
    }


@pytest.fixture
def validator(keys):

    return JWTValidator(
        LocalKeyProvider(keys[1])
    )


def sign(keys, claims, headers=None):

    return jwt.encode(
        claims,
        keys[0],
        algorithm="RS256",
        headers=headers or {
            "kid": "test-kid",
        },
    )


@pytest.mark.asyncio
async def test_valid_access_token(
    keys, claims, validator
):

    token = sign(keys, claims)

    principal = await validator.validate(token)

    assert principal.owner_id == claims["sub"]
    assert principal.role == "USER"

    assert str(principal.token_id) == claims["jti"]

    assert not hasattr(principal, "token")


@pytest.mark.parametrize(
    "claim, value",
    [
        ("iss", "untrusted-identity"),
        ("aud", ["untrusted-api"]),
        ("sub", "not-a-uuid"),
        ("sub", "mock-user"),
        ("jti", "not-a-uuid"),
        ("role", "ADMIN"),
        ("role", "UNKNOWN"),
    ],
)
@pytest.mark.asyncio
async def test_invalid_claim(
    keys, claims, validator, claim, value
):

    claims[claim] = value

    token = sign(keys, claims)

    with pytest.raises(AuthenticationError):

        await validator.validate(token)


@pytest.mark.parametrize(
    "claim",
    [
        "iss",
        "aud",
        "sub",
        "iat",
        "exp",
        "jti",
        "role",
    ],
)
@pytest.mark.asyncio
async def test_required_claim(
    keys, claims, validator, claim
):

    del claims[claim]

    with pytest.raises(AuthenticationError):

        await validator.validate(
            sign(keys, claims)
        )


@pytest.mark.asyncio
async def test_expired_token(
    keys, claims, validator
):

    now = int(time.time())

    claims["iat"] = now - 1000
    claims["exp"] = now - 100

    with pytest.raises(AuthenticationError):

        await validator.validate(
            sign(keys, claims)
        )


@pytest.mark.asyncio
async def test_future_issued_token(
    keys, claims, validator
):

    now = int(time.time())

    claims["iat"] = now + 120
    claims["exp"] = now + 1020

    with pytest.raises(AuthenticationError):

        await validator.validate(
            sign(keys, claims)
        )


@pytest.mark.asyncio
async def test_excessive_token_lifetime(
    keys, claims, validator
):

    claims["exp"] = claims["iat"] + 3600

    with pytest.raises(AuthenticationError):

        await validator.validate(
            sign(keys, claims)
        )


@pytest.mark.asyncio
async def test_forged_signature(
    claims, validator
):

    attacker = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    token = jwt.encode(
        claims,
        attacker,
        algorithm="RS256",
        headers={"kid": "test-kid"},
    )

    with pytest.raises(AuthenticationError):

        await validator.validate(token)


@pytest.mark.asyncio
async def test_algorithm_confusion(
    claims, validator
):

    token = jwt.encode(
        claims,
        "a" * 32,
        algorithm="HS256",
        headers={"kid": "test-kid"},
    )

    with pytest.raises(AuthenticationError):

        await validator.validate(token)


@pytest.mark.asyncio
async def test_unsigned_token(
    claims, validator
):

    token = jwt.encode(
        claims,
        key="",
        algorithm="none",
        headers={"kid": "test-kid"},
    )

    with pytest.raises(AuthenticationError):

        await validator.validate(token)


@pytest.mark.asyncio
async def test_missing_kid(
    keys, claims, validator
):

    token = jwt.encode(
        claims,
        keys[0],
        algorithm="RS256",
    )

    with pytest.raises(AuthenticationError):

        await validator.validate(token)


@pytest.mark.asyncio
async def test_unknown_kid(
    keys, claims, validator
):

    token = sign(
        keys,
        claims,
        headers={"kid": "unknown-kid"},
    )

    with pytest.raises(AuthenticationError):

        await validator.validate(token)


@pytest.mark.asyncio
async def test_untrusted_key_url(
    keys, claims, validator
):

    token = sign(
        keys,
        claims,
        headers={
            "kid": "test-kid",
            "jku": "https://untrusted.example/jwks",
        },
    )

    with pytest.raises(AuthenticationError):

        await validator.validate(token)


@pytest.mark.parametrize(
    "token",
    [
        "",
        "not-a-jwt",
        "a" * 43,
        "a" * 8193,
    ],
)
@pytest.mark.asyncio
async def test_malformed_token(
    validator, token
):

    with pytest.raises(AuthenticationError):

        await validator.validate(token)
