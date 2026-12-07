import asyncio
import time

from contextvars import copy_context
from uuid import uuid4

import pytest

from pydantic import SecretStr

from app.security.principal import (
    AuthenticatedPrincipal,
)

from app.security.credentials import (
    BackendCredentials,
)

from app.security.credential_context import (
    CredentialLease,
    bind_backend_credentials,
    get_current_credentials,
    require_backend_credentials,
)

from app.security.auth_policy import (
    AuthenticationError,
)

from app.clients.backend_auth import (
    build_backend_authorization,
)


TOKEN = "test-header.test-payload.test-signature"


def make_credentials():

    now = int(time.time())

    return BackendCredentials(
        principal=AuthenticatedPrincipal(
            user_id=uuid4(),
            role="USER",
            token_id=uuid4(),
            issued_at=now,
            expires_at=now + 900,
        ),
        access_token=SecretStr(TOKEN),
    )


def test_lease_revocation():

    credentials = make_credentials()

    lease = CredentialLease(credentials)

    assert lease.get() is credentials

    lease.revoke()

    assert lease.get() is None
    assert lease.credentials is None
    assert lease.active is False


def test_lease_revocation_is_idempotent():

    lease = CredentialLease(
        make_credentials()
    )

    lease.revoke()
    lease.revoke()

    assert lease.get() is None


def test_lease_repr_excludes_credentials():

    lease = CredentialLease(
        make_credentials()
    )

    assert TOKEN not in repr(lease)
    assert "access_token" not in repr(lease)


def test_copied_context_revoked_after_exit():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        copied = copy_context()

        assert copied.run(
            get_current_credentials
        ) is credentials

    assert copied.run(
        get_current_credentials
    ) is None


def test_copied_context_cannot_build_headers():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        copied = copy_context()

    with pytest.raises(AuthenticationError):

        copied.run(
            build_backend_authorization,
            credentials.user_id,
        )


def test_nested_context_revocation():

    outer = make_credentials()
    inner = make_credentials()

    with bind_backend_credentials(outer):

        with bind_backend_credentials(inner):

            copied = copy_context()

            assert get_current_credentials() is inner

        assert copied.run(
            get_current_credentials
        ) is None

        assert get_current_credentials() is outer

    assert get_current_credentials() is None


def test_nested_none_context_blocks_credentials():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        with bind_backend_credentials(None):

            assert get_current_credentials() is None

            with pytest.raises(AuthenticationError):

                require_backend_credentials()

        assert get_current_credentials() is credentials


@pytest.mark.asyncio
async def test_child_task_revoked_after_parent_exit():

    credentials = make_credentials()

    ready = asyncio.Event()
    proceed = asyncio.Event()

    async def child():

        assert get_current_credentials() is credentials

        ready.set()

        await proceed.wait()

        assert get_current_credentials() is None

        with pytest.raises(AuthenticationError):

            require_backend_credentials()

    with bind_backend_credentials(credentials):

        task = asyncio.create_task(child())

        await asyncio.wait_for(
            ready.wait(),
            timeout=2,
        )

    proceed.set()

    await asyncio.wait_for(
        task,
        timeout=2,
    )


@pytest.mark.asyncio
async def test_child_task_cannot_forward_revoked_token():

    credentials = make_credentials()

    proceed = asyncio.Event()

    async def child():

        await proceed.wait()

        with pytest.raises(AuthenticationError):

            build_backend_authorization(
                credentials.user_id
            )

    with bind_backend_credentials(credentials):

        task = asyncio.create_task(child())

    proceed.set()

    await asyncio.wait_for(
        task,
        timeout=2,
    )


@pytest.mark.asyncio
async def test_exception_revokes_child_context():

    credentials = make_credentials()

    proceed = asyncio.Event()

    async def child():

        await proceed.wait()

        assert get_current_credentials() is None

    with pytest.raises(RuntimeError):

        with bind_backend_credentials(credentials):

            task = asyncio.create_task(child())

            raise RuntimeError("Request failure")

    proceed.set()

    await asyncio.wait_for(
        task,
        timeout=2,
    )


@pytest.mark.asyncio
async def test_parent_cancellation_revokes_context():

    credentials = make_credentials()

    ready = asyncio.Event()

    captured = []

    async def parent():

        with bind_backend_credentials(credentials):

            captured.append(copy_context())

            ready.set()

            await asyncio.sleep(60)

    task = asyncio.create_task(parent())

    await asyncio.wait_for(
        ready.wait(),
        timeout=2,
    )

    task.cancel()

    with pytest.raises(asyncio.CancelledError):

        await task

    assert captured[0].run(
        get_current_credentials
    ) is None


@pytest.mark.asyncio
async def test_revocation_does_not_affect_other_request():

    first = make_credentials()
    second = make_credentials()

    ready = asyncio.Event()
    proceed = asyncio.Event()

    async def worker():

        with bind_backend_credentials(second):

            ready.set()

            await proceed.wait()

            assert get_current_credentials() is second

    with bind_backend_credentials(first):

        task = asyncio.create_task(worker())

        await asyncio.wait_for(
            ready.wait(),
            timeout=2,
        )

    proceed.set()

    await asyncio.wait_for(
        task,
        timeout=2,
    )

    assert get_current_credentials() is None
