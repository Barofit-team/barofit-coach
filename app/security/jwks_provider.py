import asyncio
import json
import time

from urllib.parse import urlsplit

import httpx
import jwt

from cryptography.hazmat.primitives.asymmetric.rsa import (
    RSAPublicKey,
)

from app.security.auth_policy import (
    AuthenticationError,
    AuthenticationUnavailableError,
    JWKS_CACHE_TTL,
    JWKS_REFRESH_INTERVAL,
    JWKS_TIMEOUT,
)


class JWKSProvider:

    def __init__(
        self,
        url: str,
        cache_ttl: float = JWKS_CACHE_TTL,
        refresh_interval: float = JWKS_REFRESH_INTERVAL,
        timeout: float = JWKS_TIMEOUT,
        transport=None,
        allow_local_http: bool = False,
    ):

        parsed = urlsplit(url)

        local_http = (
            allow_local_http
            and parsed.scheme == "http"
            and parsed.hostname in {
                "127.0.0.1", "localhost", "::1"
            }
        )

        if (
            not parsed.hostname
            or (
                parsed.scheme != "https"
                and not local_http
            )
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or parsed.query
        ):

            raise ValueError("Invalid JWKS URL")

        if cache_ttl <= 0 or timeout <= 0:
            raise ValueError("Invalid JWKS configuration")

        if refresh_interval < 0:
            raise ValueError("Invalid refresh interval")

        self.url = url
        self.cache_ttl = cache_ttl
        self.refresh_interval = refresh_interval
        self.timeout = timeout
        self.transport = transport

        self._keys = {}
        self._expires_at = 0.0
        self._last_attempt = float("-inf")
        self._refresh_failed = False
        self._lock = asyncio.Lock()

    async def _fetch_keys(self):

        try:

            # 전체 공개키 조회 시간 제한
            async with asyncio.timeout(self.timeout):

                async with httpx.AsyncClient(
                    timeout=self.timeout,
                    transport=self.transport,
                    follow_redirects=False,
                    trust_env=False,
                ) as client:

                    async with client.stream(
                        "GET",
                        self.url,
                        headers={
                            "Accept": "application/json"
                        },
                    ) as response:

                        response.raise_for_status()

                        body = bytearray()

                        async for chunk in response.aiter_bytes():

                            body.extend(chunk)

                            if len(body) > 262144:

                                raise ValueError(
                                    "JWKS response too large"
                                )

            data = json.loads(body)

            raw_keys = data["keys"]

            if (
                not isinstance(raw_keys, list)
                or not 1 <= len(raw_keys) <= 64
            ):

                raise ValueError("Invalid JWKS key list")

            keys = {}
            seen = set()

            for raw in raw_keys:

                if not isinstance(raw, dict):
                    raise ValueError("Invalid JWK")

                kid = raw.get("kid")

                if (
                    not isinstance(kid, str)
                    or not 1 <= len(kid) <= 128
                ):

                    raise ValueError("Invalid key ID")

                if kid in seen:
                    raise ValueError("Duplicate key ID")

                seen.add(kid)

                # 개인키가 포함된 응답은 사용하지 않음
                if any(
                    name in raw
                    for name in (
                        "d", "p", "q", "dp",
                        "dq", "qi", "oth",
                    )
                ):

                    raise ValueError(
                        "Private key in JWKS"
                    )

                if raw.get("kty") != "RSA":
                    continue

                if raw.get("alg", "RS256") != "RS256":
                    continue

                if raw.get("use", "sig") != "sig":
                    continue

                if "key_ops" in raw:

                    if raw["key_ops"] != ["verify"]:
                        continue

                public_key = (
                    jwt.algorithms.RSAAlgorithm.from_jwk(
                        json.dumps(raw)
                    )
                )

                if not isinstance(
                    public_key, RSAPublicKey
                ):

                    raise ValueError("Invalid RSA key")

                if public_key.key_size < 2048:

                    raise ValueError("Weak RSA key")

                keys[kid] = public_key

            if not keys:
                raise ValueError("No usable signing keys")

            return keys

        except asyncio.CancelledError:
            raise

        except Exception:

            # 내부 URL 및 외부 예외 원문 노출 금지
            raise AuthenticationUnavailableError(
                "Signing keys unavailable"
            ) from None

    async def get_key(self, kid: str):

        if (
            not isinstance(kid, str)
            or not 1 <= len(kid) <= 128
        ):

            raise AuthenticationError("Invalid key ID")

        async with self._lock:

            now = time.monotonic()

            if (
                now < self._expires_at
                and kid in self._keys
            ):

                return self._keys[kid]

            # 임의 kid 요청에 의한 반복 JWKS 조회 방지
            if (
                now - self._last_attempt
                < self.refresh_interval
            ):

                if (
                    self._refresh_failed
                    or now >= self._expires_at
                ):

                    raise AuthenticationUnavailableError(
                        "Signing keys unavailable"
                    )

                raise AuthenticationError(
                    "Unknown signing key"
                )

            self._last_attempt = now

            try:

                keys = await self._fetch_keys()

            except AuthenticationUnavailableError:

                self._refresh_failed = True

                raise

            self._keys = keys
            self._refresh_failed = False

            self._expires_at = (
                time.monotonic()
                + self.cache_ttl
            )

            if kid not in self._keys:

                raise AuthenticationError(
                    "Unknown signing key"
                )

            return self._keys[kid]
