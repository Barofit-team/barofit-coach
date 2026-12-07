import asyncio
import json

import httpx
import jwt
import pytest

from cryptography.hazmat.primitives.asymmetric import rsa

from app.security.jwks_provider import JWKSProvider

from app.security.auth_policy import (
    AuthenticationError,
    AuthenticationUnavailableError,
)


URL = "https://identity.test/.well-known/jwks.json"


@pytest.fixture(scope="module")
def public_jwk():

    private = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    key = json.loads(
        jwt.algorithms.RSAAlgorithm.to_jwk(
            private.public_key()
        )
    )

    key["kid"] = "key-1"

    return key


def make_provider(handler, **kwargs):

    return JWKSProvider(
        URL,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_fetch_public_key(public_jwk):

    def handler(request):

        return httpx.Response(
            200,
            json={"keys": [public_jwk]},
        )

    provider = make_provider(handler)

    key = await provider.get_key("key-1")

    assert key.key_size == 2048


@pytest.mark.asyncio
async def test_cache_reuses_key(public_jwk):

    calls = 0

    def handler(request):

        nonlocal calls

        calls += 1

        return httpx.Response(
            200,
            json={"keys": [public_jwk]},
        )

    provider = make_provider(handler)

    for _ in range(5):

        await provider.get_key("key-1")

    assert calls == 1


@pytest.mark.asyncio
async def test_unknown_key_refresh_limited(
    public_jwk,
):

    calls = 0

    def handler(request):

        nonlocal calls

        calls += 1

        return httpx.Response(
            200,
            json={"keys": [public_jwk]},
        )

    provider = make_provider(handler)

    await provider.get_key("key-1")

    for index in range(5):

        with pytest.raises(AuthenticationError):

            await provider.get_key(
                f"unknown-{index}"
            )

    assert calls == 1


@pytest.mark.asyncio
async def test_key_rotation(public_jwk):

    keys = [public_jwk]

    def handler(request):

        return httpx.Response(
            200,
            json={"keys": keys},
        )

    provider = make_provider(
        handler,
        refresh_interval=0,
    )

    await provider.get_key("key-1")

    # 동일 RSA 키로 kid 변경 및 갱신 경로 검증
    keys.append({
        **public_jwk,
        "kid": "key-2",
    })

    assert await provider.get_key("key-2")


@pytest.mark.asyncio
async def test_expired_cache_refresh(public_jwk):

    calls = 0

    def handler(request):

        nonlocal calls

        calls += 1

        return httpx.Response(
            200,
            json={"keys": [public_jwk]},
        )

    provider = make_provider(
        handler,
        refresh_interval=0,
    )

    await provider.get_key("key-1")

    # 테스트에서 캐시 만료 상태 재현
    provider._expires_at = 0

    await provider.get_key("key-1")

    assert calls == 2


@pytest.mark.asyncio
async def test_jwks_server_failure():

    def handler(request):

        return httpx.Response(503)

    provider = make_provider(handler)

    with pytest.raises(
        AuthenticationUnavailableError
    ):

        await provider.get_key("key-1")


@pytest.mark.asyncio
async def test_expired_key_not_used_on_failure(
    public_jwk,
):

    available = True

    def handler(request):

        if not available:

            return httpx.Response(503)

        return httpx.Response(
            200,
            json={"keys": [public_jwk]},
        )

    provider = make_provider(
        handler,
        refresh_interval=0,
    )

    await provider.get_key("key-1")

    provider._expires_at = 0
    available = False

    with pytest.raises(
        AuthenticationUnavailableError
    ):

        await provider.get_key("key-1")


@pytest.mark.asyncio
async def test_duplicate_key_ids(public_jwk):

    def handler(request):

        return httpx.Response(
            200,
            json={
                "keys": [
                    public_jwk,
                    public_jwk,
                ]
            },
        )

    provider = make_provider(handler)

    with pytest.raises(
        AuthenticationUnavailableError
    ):

        await provider.get_key("key-1")


@pytest.mark.asyncio
async def test_private_key_rejected(public_jwk):

    def handler(request):

        return httpx.Response(
            200,
            json={
                "keys": [
                    {
                        **public_jwk,
                        "d": "invalid-private-data",
                    }
                ]
            },
        )

    provider = make_provider(handler)

    with pytest.raises(
        AuthenticationUnavailableError
    ):

        await provider.get_key("key-1")


@pytest.mark.asyncio
async def test_concurrent_key_fetch(public_jwk):

    calls = 0

    async def handler(request):

        nonlocal calls

        calls += 1

        await asyncio.sleep(0.01)

        return httpx.Response(
            200,
            json={"keys": [public_jwk]},
        )

    provider = make_provider(handler)

    results = await asyncio.gather(
        *[
            provider.get_key("key-1")
            for _ in range(10)
        ]
    )

    assert len(results) == 10
    assert calls == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://identity.test/jwks",
        "file:///tmp/key.json",
        "https://user:pass@identity.test/jwks",
        "https://identity.test/jwks#fragment",
        "https://identity.test/jwks?key=1",
    ],
)
def test_unsafe_jwks_url(url):

    with pytest.raises(ValueError):

        JWKSProvider(url)


@pytest.mark.asyncio
async def test_redirect_rejected():

    def handler(request):

        return httpx.Response(
            302,
            headers={
                "Location": "https://other.test/jwks"
            },
        )

    provider = make_provider(handler)

    with pytest.raises(
        AuthenticationUnavailableError
    ):

        await provider.get_key("key-1")
