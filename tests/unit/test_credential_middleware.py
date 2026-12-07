import pytest

from app.api.credential_middleware import (
    CredentialCleanupMiddleware,
)

from app.security.credential_context import (
    get_current_credentials,
)


async def receive():

    return {
        "type": "http.disconnect"
    }


async def send(message):

    pass


@pytest.mark.asyncio
async def test_cleanup_after_response():

    scope = {
        "type": "http",
        "state": {},
    }

    async def app(scope, receive, send):

        scope["state"]["backend_credentials"] = (
            object()
        )

        assert get_current_credentials() is None

    middleware = CredentialCleanupMiddleware(app)

    await middleware(scope, receive, send)

    assert "backend_credentials" not in scope["state"]


@pytest.mark.asyncio
async def test_cleanup_after_exception():

    scope = {
        "type": "http",
        "state": {},
    }

    async def app(scope, receive, send):

        scope["state"]["backend_credentials"] = (
            object()
        )

        raise RuntimeError("Request failed")

    middleware = CredentialCleanupMiddleware(app)

    with pytest.raises(RuntimeError):

        await middleware(scope, receive, send)

    assert "backend_credentials" not in scope["state"]


@pytest.mark.asyncio
async def test_non_http_scope_passthrough():

    received = []

    async def app(scope, receive, send):

        received.append(scope["type"])

    middleware = CredentialCleanupMiddleware(app)

    await middleware(
        {"type": "lifespan"},
        receive,
        send,
    )

    assert received == ["lifespan"]
