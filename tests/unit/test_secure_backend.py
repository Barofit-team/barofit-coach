import asyncio
import time

from uuid import uuid4

import httpx
import pytest

from pydantic import SecretStr

from app.security.principal import (
    AuthenticatedPrincipal,
)

from app.security.credentials import (
    BackendCredentials,
)

from app.security.credential_context import (
    bind_backend_credentials,
)

from app.clients.backend_endpoints import (
    BackendEndpoint,
)

from app.clients.secure_backend import (
    SecureBackendClient,
    MAX_RESPONSE_BYTES,
)

from app.clients.exceptions import (
    BarofitAPIError,
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitNotFoundError,
    BarofitConnectionError,
    BarofitResponseError,
)


ORIGIN = "https://gateway.barofit.test"

TOKEN_A = "test-header.test-payload.test-signature-a"
TOKEN_B = "test-header.test-payload.test-signature-b"


def make_credentials(token=TOKEN_A, expired=False):

    now = int(time.time())

    return BackendCredentials(
        principal=AuthenticatedPrincipal(
            user_id=uuid4(),
            role="USER",
            token_id=uuid4(),
            issued_at=now - 100,
            expires_at=(
                now - 1 if expired else now + 800
            ),
        ),
        access_token=SecretStr(token),
    )


def make_client(
    credentials,
    handler,
    timeout=10,
):

    return SecureBackendClient(
        base_url=ORIGIN,
        trusted_origins=[ORIGIN],
        user_id=credentials.user_id,
        timeout=timeout,
        transport=httpx.MockTransport(handler),
    )


def test_live_transport_disabled():

    credentials = make_credentials()

    with pytest.raises(RuntimeError):

        SecureBackendClient(
            base_url=ORIGIN,
            trusted_origins=[ORIGIN],
            user_id=credentials.user_id,
        )


@pytest.mark.asyncio
async def test_authenticated_get():

    credentials = make_credentials()

    def handler(request):

        assert request.method == "GET"

        assert request.url.host == (
            "gateway.barofit.test"
        )

        assert request.url.path == "/api/v1/users/me"

        assert request.headers["Authorization"] == (
            f"Bearer {TOKEN_A}"
        )

        return httpx.Response(
            200,
            json={"id": credentials.user_id},
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            result = await client.get(
                BackendEndpoint.USER_PROFILE
            )

    assert result["id"] == credentials.user_id


@pytest.mark.asyncio
async def test_public_api_omits_token():

    credentials = make_credentials()

    def handler(request):

        assert "Authorization" not in request.headers

        return httpx.Response(200, json=[])

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            assert await client.get(
                BackendEndpoint.EXERCISE_CATALOG
            ) == []


@pytest.mark.asyncio
async def test_missing_credentials_no_request():

    credentials = make_credentials()

    def handler(request):

        pytest.fail("Unexpected backend request")

    async with make_client(
        credentials,
        handler,
    ) as client:

        with pytest.raises(BarofitAuthenticationError):

            await client.get(
                BackendEndpoint.USER_PROFILE
            )


@pytest.mark.asyncio
async def test_expired_credentials_no_request():

    credentials = make_credentials(expired=True)

    def handler(request):

        pytest.fail("Expired token forwarded")

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(
                BarofitAuthenticationError
            ):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_wrong_owner_no_request():

    first = make_credentials()
    second = make_credentials(TOKEN_B)

    def handler(request):

        pytest.fail("Cross-user request forwarded")

    with bind_backend_credentials(second):

        async with make_client(
            first,
            handler,
        ) as client:

            with pytest.raises(
                BarofitAuthenticationError
            ):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_revoked_context_no_request():

    credentials = make_credentials()

    def handler(request):

        pytest.fail("Revoked token forwarded")

    async with make_client(
        credentials,
        handler,
    ) as client:

        with bind_backend_credentials(credentials):

            pass

        with pytest.raises(BarofitAuthenticationError):

            await client.get(
                BackendEndpoint.USER_PROFILE
            )


@pytest.mark.parametrize(
    "status,error_type",
    [
        (401, BarofitAuthenticationError),
        (403, BarofitPermissionError),
        (404, BarofitNotFoundError),
        (409, BarofitAPIError),
        (429, BarofitAPIError),
        (500, BarofitAPIError),
        (503, BarofitAPIError),
    ],
)
@pytest.mark.asyncio
async def test_http_error_mapping(status, error_type):

    credentials = make_credentials()

    def handler(request):

        return httpx.Response(
            status,
            json={
                "detail": TOKEN_A,
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(error_type) as captured:

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )

    assert captured.value.status_code == status
    assert TOKEN_A not in str(captured.value)


@pytest.mark.parametrize(
    "status",
    [301, 302, 307, 308],
)
@pytest.mark.asyncio
async def test_redirect_not_followed(status):

    credentials = make_credentials()

    requested = []

    def handler(request):

        requested.append(str(request.url))

        return httpx.Response(
            status,
            headers={
                "Location": "https://untrusted.test",
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(BarofitResponseError):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )

    assert len(requested) == 1
    assert requested[0].startswith(ORIGIN)


@pytest.mark.asyncio
async def test_invalid_json_rejected():

    credentials = make_credentials()

    def handler(request):

        return httpx.Response(
            200,
            content=b"{invalid",
            headers={
                "Content-Type": "application/json",
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(BarofitResponseError):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_non_json_rejected():

    credentials = make_credentials()

    def handler(request):

        return httpx.Response(
            200,
            text="<html>Backend error</html>",
            headers={
                "Content-Type": "text/html",
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(BarofitResponseError):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_invalid_response_type_rejected():

    credentials = make_credentials()

    def handler(request):

        return httpx.Response(200, json=[])

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(BarofitResponseError):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_large_response_rejected():

    credentials = make_credentials()

    def handler(request):

        return httpx.Response(
            200,
            content=b"x" * (MAX_RESPONSE_BYTES + 1),
            headers={
                "Content-Type": "application/json",
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(
                BarofitResponseError,
                match="too large",
            ):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_connection_error_sanitized():

    credentials = make_credentials()

    def handler(request):

        raise httpx.ConnectError(
            TOKEN_A,
            request=request,
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            with pytest.raises(
                BarofitConnectionError
            ) as captured:

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )

    assert TOKEN_A not in str(captured.value)


@pytest.mark.asyncio
async def test_total_timeout():

    credentials = make_credentials()

    async def handler(request):

        await asyncio.sleep(1)

        return httpx.Response(200, json={})

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
            timeout=0.05,
        ) as client:

            with pytest.raises(BarofitConnectionError):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_cookie_not_forwarded():

    credentials = make_credentials()

    def handler(request):

        assert "cookie" not in request.headers

        return httpx.Response(
            200,
            json={},
            headers={
                "Set-Cookie": "session=secret; Path=/",
            },
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            for _ in range(2):

                await client.get(
                    BackendEndpoint.USER_PROFILE
                )


@pytest.mark.asyncio
async def test_concurrent_users_isolated():

    first = make_credentials(TOKEN_A)
    second = make_credentials(TOKEN_B)

    ready_a = asyncio.Event()
    ready_b = asyncio.Event()

    async def worker(
        credentials,
        token,
        ready,
        other_ready,
    ):

        async def handler(request):

            ready.set()

            await other_ready.wait()

            assert request.headers["Authorization"] == (
                f"Bearer {token}"
            )

            return httpx.Response(
                200,
                json={
                    "id": credentials.user_id,
                },
            )

        with bind_backend_credentials(credentials):

            async with make_client(
                credentials,
                handler,
            ) as client:

                return await client.get(
                    BackendEndpoint.USER_PROFILE
                )

    a, b = await asyncio.wait_for(
        asyncio.gather(
            worker(
                first, TOKEN_A, ready_a, ready_b
            ),
            worker(
                second, TOKEN_B, ready_b, ready_a
            ),
        ),
        timeout=2,
    )

    assert a["id"] == first.user_id
    assert b["id"] == second.user_id


@pytest.mark.asyncio
async def test_token_not_stored_in_default_headers():

    credentials = make_credentials()

    async with make_client(
        credentials,
        lambda request: httpx.Response(200, json={}),
    ) as client:

        assert "Authorization" not in client._client.headers

        assert TOKEN_A not in repr(client)


@pytest.mark.asyncio
async def test_proxy_environment_disabled():

    credentials = make_credentials()

    async with make_client(
        credentials,
        lambda request: httpx.Response(200, json={}),
    ) as client:

        assert client._client.trust_env is False
