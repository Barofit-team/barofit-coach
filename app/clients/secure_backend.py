import asyncio
import math

import httpx

from app.config import get_settings

from app.clients.live_backend_policy import (
    LiveBackendPolicy,
)

from app.clients.backend_auth import (
    build_backend_authorization,
)

from app.clients.backend_response_policy import (
    read_bounded_response,
    decode_backend_json,
)

from app.clients.backend_endpoints import (
    resolve_endpoint,
)

from app.clients.backend_policy import (
    validate_backend_origin,
)

from app.clients.exceptions import (
    BarofitAPIError,
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitNotFoundError,
    BarofitConnectionError,
    BarofitResponseError,
)

from app.security.auth_policy import (
    AuthenticationError,
)

from app.security.credential_context import (
    require_backend_credentials,
    require_credential_lease,
)

from app.repositories.ownership import (
    validate_owner_id,
    MOCK_USER_ID,
)


MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class SecureBackendClient:

    def __init__(
        self,
        *,
        base_url,
        trusted_origins,
        user_id,
        timeout=10.0,
        transport=None,
        live_policy=None,
    ):

        self._base_url = validate_backend_origin(
            base_url,
            trusted_origins,
        )

        self._user_id = validate_owner_id(user_id)

        if self._user_id == MOCK_USER_ID:

            raise ValueError(
                "Authenticated user is required"
            )

        if (
            not isinstance(timeout, (int, float))
            or isinstance(timeout, bool)
            or not math.isfinite(timeout)
            or not 0 < timeout <= 30
        ):

            raise ValueError(
                "Invalid backend timeout"
            )

        self.timeout = timeout

        # 기본적으로 MockTransport만 허용
        if isinstance(transport, httpx.MockTransport):

            if live_policy is not None:

                raise ValueError(
                    "Live policy cannot be used with mock transport"
                )

        else:

            if (
                transport is not None
                or type(live_policy) is not LiveBackendPolicy
            ):

                raise RuntimeError(
                    "Live backend transport is not enabled"
                )

            settings = get_settings()

            if (
                settings.enable_live_backend is not True
                or settings.use_mock_api
                or not settings.use_jwt_auth
            ):

                raise RuntimeError(
                    "Live backend execution is not approved"
                )

            # 실제 연결 대상과 승인 주소 검증
            approved = live_policy.validate(
                app_env=settings.app_env,
                base_url=self.base_url,
            )

            configured = LiveBackendPolicy(
                enabled=settings.enable_live_backend,
                approved_origin=settings.live_backend_approved_origin,
                jwks_url=settings.live_backend_jwks_url,
            )

            if live_policy != configured:

                raise RuntimeError(
                    "Live backend policy mismatch"
                )

            if approved != self.base_url:

                raise RuntimeError(
                    "Live backend origin mismatch"
                )

            # TLS 인증서 검증 및 환경 프록시 사용 차단
            transport = httpx.AsyncHTTPTransport(
                verify=True,
                trust_env=False,
                retries=0,
                limits=httpx.Limits(
                    max_connections=5,
                    max_keepalive_connections=2,
                ),
            )

        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=transport,
            follow_redirects=False,
            trust_env=False,
            headers={
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            },
        )

    @property
    def base_url(self):

        return self._base_url

    @property
    def user_id(self):

        return self._user_id

    async def __aenter__(self):

        return self

    async def __aexit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        await self.close()

    async def close(self):

        await self._client.aclose()

    def _request_headers(self, spec):

        try:

            credentials = require_backend_credentials()

            if credentials.user_id != self.user_id:

                raise AuthenticationError(
                    "Backend credential owner mismatch"
                )

            # 공개 API에는 불필요한 인증 정보 전달 금지
            if spec.public:

                return {}

            return build_backend_authorization(
                self.user_id
            )

        except AuthenticationError:

            raise BarofitAuthenticationError(
                "Backend authentication unavailable"
            ) from None

    @staticmethod
    def _check_status(status, endpoint):

        if status == 401:

            raise BarofitAuthenticationError(
                "Backend authentication rejected",
                status_code=status,
                endpoint=endpoint,
            )

        if status == 403:

            raise BarofitPermissionError(
                "Backend permission denied",
                status_code=status,
                endpoint=endpoint,
            )

        if status == 404:

            raise BarofitNotFoundError(
                "Backend resource not found",
                status_code=status,
                endpoint=endpoint,
            )

        if 300 <= status < 400:

            raise BarofitResponseError(
                "Backend redirect rejected",
                status_code=status,
                endpoint=endpoint,
            )

        if not 200 <= status < 300:

            raise BarofitAPIError(
                f"Backend returned HTTP {status}",
                status_code=status,
                endpoint=endpoint,
            )

    async def get(
        self,
        endpoint,
        *,
        path_params=None,
        query_params=None,
    ):

        path, params, spec = resolve_endpoint(
            endpoint,
            path_params=path_params,
            query_params=query_params,
        )

        # 인증 헤더는 요청 직전에 생성
        headers = self._request_headers(spec)

        try:

            request_lease = require_credential_lease()

        except AuthenticationError:

            raise BarofitAuthenticationError(
                "Backend authentication unavailable"
            ) from None

        try:

            async with asyncio.timeout(
                self.timeout
            ):

                # 요청 간 Cookie 공유 방지
                request = httpx.Request(
                    "GET",
                    self.base_url + path,
                    params=params,
                    headers={
                        "Accept": "application/json",
                        "Accept-Encoding": "identity",
                        **headers,
                    },
                )

                response = await self._client.send(
                    request,
                    stream=True,
                    follow_redirects=False,
                )

                try:

                    self._check_status(
                        response.status_code,
                        endpoint.value,
                    )

                    content_type = (
                        response.headers
                        .get("content-type", "")
                        .split(";", 1)[0]
                        .strip()
                        .lower()
                    )

                    if (
                        content_type != "application/json"
                        and not content_type.endswith("+json")
                    ):

                        raise BarofitResponseError(
                            "Backend returned non-JSON data",
                            endpoint=endpoint.value,
                        )

                    body = await read_bounded_response(
                        response,
                        MAX_RESPONSE_BYTES,
                        endpoint.value,
                    )

                finally:

                    await response.aclose()

                    self._client.cookies.clear()

        except (TimeoutError, httpx.TimeoutException):

            raise BarofitConnectionError(
                "Backend request timed out",
                endpoint=endpoint.value,
            ) from None

        except httpx.RequestError:

            raise BarofitConnectionError(
                "Backend connection failed",
                endpoint=endpoint.value,
            ) from None

        data = decode_backend_json(
            body,
            spec.response_type,
            endpoint.value,
        )

        # 응답을 반환하기 직전에 요청 인증 수명 재확인
        try:

            credentials = require_backend_credentials()

            if credentials.user_id != self.user_id:

                raise AuthenticationError(
                    "Backend credential owner mismatch"
                )

            if require_credential_lease() is not request_lease:

                raise AuthenticationError(
                    "Backend credential lease mismatch"
                )

        except AuthenticationError:

            raise BarofitAuthenticationError(
                "Backend authentication unavailable"
            ) from None

        return data
