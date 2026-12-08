import asyncio

from contextvars import copy_context

import pytest

from tests.unit.test_mcp_auth_boundary_v2 import (
    make_credentials,
)

from app.security.credential_context import (
    bind_backend_credentials,
    require_credential_lease,
    require_backend_credentials,
)

from app.security.auth_policy import (
    AuthenticationError,
)

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
)

from services.mcp.auth_boundary import (
    MCPAuthBoundary,
)


def test_missing_lease_rejected():

    with bind_backend_credentials(None):

        with pytest.raises(AuthenticationError):

            require_credential_lease()


def test_expired_lease_rejected():

    credentials = make_credentials(expired=True)

    with bind_backend_credentials(credentials):

        with pytest.raises(AuthenticationError):

            require_credential_lease()


def test_same_binding_returns_same_lease():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        first = require_credential_lease()
        second = require_credential_lease()

        assert first is second


def test_same_credential_new_lease():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        first = require_credential_lease()

        with bind_backend_credentials(credentials):

            second = require_credential_lease()

            assert first is not second


def test_same_credential_nested_lease_blocked():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

        try:

            with bind_backend_credentials(credentials):

                with pytest.raises(BarofitPermissionError):

                    boundary.verify()

            assert boundary.verify() is credentials

        finally:

            boundary.close()


def test_same_credential_rebinding_blocked():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

    try:

        with bind_backend_credentials(credentials):

            with pytest.raises(BarofitPermissionError):

                boundary.verify()

    finally:

        boundary.close()


def test_copied_lease_revoked():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        context = copy_context()

        boundary = MCPAuthBoundary()

    try:

        with pytest.raises(BarofitAuthenticationError):

            context.run(boundary.verify)

    finally:

        boundary.close()


def test_boundary_close_preserves_parent_lease():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

        lease = require_credential_lease()

        boundary.close()

        assert lease.active is True

        assert require_backend_credentials() is credentials


@pytest.mark.asyncio
async def test_child_task_lease_revocation():

    credentials = make_credentials()

    started = asyncio.Event()
    released = asyncio.Event()

    async def worker(boundary):

        assert boundary.verify() is credentials

        started.set()

        await released.wait()

        with pytest.raises(BarofitAuthenticationError):

            boundary.verify()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

        task = asyncio.create_task(worker(boundary))

        await asyncio.wait_for(
            started.wait(),
            timeout=3,
        )

    try:

        released.set()

        await asyncio.wait_for(
            task,
            timeout=3,
        )

    finally:

        boundary.close()
