import asyncio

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
async def test_middleware_cleanup_on_cancellation():

    started = asyncio.Event()

    scope = {
        "type": "http",
        "state": {},
    }

    async def app(scope, receive, send):

        scope["state"]["backend_credentials"] = object()

        started.set()

        await asyncio.sleep(60)

    middleware = CredentialCleanupMiddleware(app)

    task = asyncio.create_task(
        middleware(scope, receive, send)
    )

    await asyncio.wait_for(
        started.wait(),
        timeout=2,
    )

    task.cancel()

    with pytest.raises(asyncio.CancelledError):

        await task

    assert "backend_credentials" not in scope["state"]

    assert get_current_credentials() is None


@pytest.mark.asyncio
async def test_concurrent_request_state_isolation():

    first = object()
    second = object()

    ready_a = asyncio.Event()
    ready_b = asyncio.Event()

    scope_a = {
        "type": "http",
        "state": {},
        "marker": first,
    }

    scope_b = {
        "type": "http",
        "state": {},
        "marker": second,
    }

    async def app(scope, receive, send):

        marker = scope["marker"]

        scope["state"]["backend_credentials"] = marker

        if marker is first:

            ready_a.set()
            await ready_b.wait()

        else:

            ready_b.set()
            await ready_a.wait()

        assert (
            scope["state"]["backend_credentials"]
            is marker
        )

    middleware = CredentialCleanupMiddleware(app)

    await asyncio.wait_for(
        asyncio.gather(
            middleware(scope_a, receive, send),
            middleware(scope_b, receive, send),
        ),
        timeout=2,
    )

    assert "backend_credentials" not in scope_a["state"]
    assert "backend_credentials" not in scope_b["state"]


@pytest.mark.asyncio
async def test_cleanup_preserves_unrelated_state():

    scope = {
        "type": "http",
        "state": {
            "request_id": "test-request",
        },
    }

    async def app(scope, receive, send):

        scope["state"]["backend_credentials"] = object()

    middleware = CredentialCleanupMiddleware(app)

    await middleware(scope, receive, send)

    assert scope["state"] == {
        "request_id": "test-request",
    }


@pytest.mark.asyncio
async def test_cleanup_when_state_missing():

    scope = {
        "type": "http",
    }

    async def app(scope, receive, send):

        pass

    middleware = CredentialCleanupMiddleware(app)

    await middleware(scope, receive, send)
