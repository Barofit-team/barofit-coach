import asyncio

import httpx
import pytest

from app.clients.backend_endpoints import (
    BackendEndpoint,
    ENDPOINTS,
)

from app.clients.secure_backend import (
    MAX_RESPONSE_BYTES,
)

from app.clients.exceptions import (
    BarofitResponseError,
    BarofitAuthenticationError,
)

from app.security.credential_context import (
    bind_backend_credentials,
)

from tests.unit.test_secure_backend import (
    make_credentials,
    make_client,
    ORIGIN,
    TOKEN_A,
)

from tests.unit.test_backend_response_policy import (
    MockResponseStream,
)


def test_endpoint_registry_read_only():

    original = ENDPOINTS[
        BackendEndpoint.USER_PROFILE
    ]

    with pytest.raises(TypeError):

        ENDPOINTS[
            BackendEndpoint.USER_PROFILE
        ] = original


@pytest.mark.asyncio
async def test_backend_origin_read_only():

    credentials = make_credentials()

    def handler(request):

        pytest.fail(
            "Unexpected backend request"
        )

    async with make_client(
        credentials,
        handler,
    ) as client:

        assert client.base_url == ORIGIN

        with pytest.raises(AttributeError):

            client.base_url = "https://untrusted.test"

        assert client.base_url == ORIGIN


@pytest.mark.parametrize(
    "body",
    [
        b'{"score":1e999}',
        b'{"score":NaN}',
        b'{"score":80,"score":90}',
        b'{"value":"\xff"}',
    ],
)
@pytest.mark.asyncio
async def test_strict_json_at_http_boundary(body):

    credentials = make_credentials()

    def handler(request):

        return httpx.Response(
            200,
            headers={
                "Content-Type": "application/json",
            },
            content=body,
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
async def test_compression_blocked_at_http_boundary():

    credentials = make_credentials()

    stream = MockResponseStream([
        b"compressed-payload",
    ])

    def handler(request):

        assert request.headers[
            "Accept-Encoding"
        ] == "identity"

        return httpx.Response(
            200,
            headers={
                "Content-Type": "application/json",
                "Content-Encoding": "gzip",
            },
            stream=stream,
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

    assert stream.read_count == 0
    assert stream.closed


@pytest.mark.asyncio
async def test_oversized_header_blocked_before_body():

    credentials = make_credentials()

    stream = MockResponseStream([
        b"{}",
    ])

    def handler(request):

        return httpx.Response(
            200,
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(
                    MAX_RESPONSE_BYTES + 1
                ),
            },
            stream=stream,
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

    assert stream.read_count == 0
    assert stream.closed


@pytest.mark.asyncio
async def test_raw_body_size_limit():

    credentials = make_credentials()

    stream = MockResponseStream([
        b"a" * MAX_RESPONSE_BYTES,
        b"x",
        b"not-read",
    ])

    def handler(request):

        return httpx.Response(
            200,
            headers={
                "Content-Type": "application/json",
            },
            stream=stream,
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

    assert stream.read_count == 2
    assert stream.closed


@pytest.mark.asyncio
async def test_backend_lease_revoked_before_response():

    credentials = make_credentials()

    started = asyncio.Event()
    release = asyncio.Event()

    async def handler(request):

        started.set()

        await release.wait()

        return httpx.Response(
            200,
            json={"id": credentials.user_id},
        )

    async with make_client(
        credentials,
        handler,
    ) as client:

        task = None

        try:

            with bind_backend_credentials(credentials):

                task = asyncio.create_task(
                    client.get(
                        BackendEndpoint.USER_PROFILE
                    )
                )

                await asyncio.wait_for(
                    started.wait(),
                    timeout=3,
                )

            # 상위 요청 종료 이후 Backend 응답 도착
            release.set()

            with pytest.raises(BarofitAuthenticationError):

                await asyncio.wait_for(
                    task,
                    timeout=3,
                )

        finally:

            if task is not None and not task.done():

                task.cancel()

                await asyncio.gather(
                    task,
                    return_exceptions=True,
                )


@pytest.mark.asyncio
async def test_valid_authenticated_response():

    credentials = make_credentials()

    def handler(request):

        assert request.method == "GET"

        assert request.url.host == (
            "gateway.barofit.test"
        )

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
async def test_public_endpoint_no_sensitive_headers():

    credentials = make_credentials()

    def handler(request):

        assert "Authorization" not in request.headers

        assert "Cookie" not in request.headers

        assert request.method == "GET"

        return httpx.Response(
            200,
            json=[],
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials,
            handler,
        ) as client:

            result = await client.get(
                BackendEndpoint.EXERCISE_CATALOG
            )

    assert result == []
