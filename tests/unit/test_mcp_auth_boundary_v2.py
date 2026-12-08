import time

from uuid import uuid4

import pytest

from pydantic import SecretStr

from app.security.principal import AuthenticatedPrincipal
from app.security.credentials import BackendCredentials

from app.security.credential_context import (
    bind_backend_credentials,
)

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
)

from services.mcp.auth_boundary import MCPAuthBoundary


def make_credentials(
    user_id=None,
    token="header.payload.signature",
    expired=False,
):

    now = int(time.time())

    return BackendCredentials(
        principal=AuthenticatedPrincipal(
            user_id=user_id or uuid4(),
            role="USER",
            token_id=uuid4(),
            issued_at=now - 900 if expired else now,
            expires_at=now - 1 if expired else now + 900,
        ),
        access_token=SecretStr(token),
    )


def test_missing_credentials():

    with bind_backend_credentials(None):

        with pytest.raises(BarofitAuthenticationError):

            MCPAuthBoundary()


def test_valid_credentials():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

        assert boundary.verify() is credentials

        assert boundary.user_id == credentials.user_id

        boundary.close()


def test_expired_credentials():

    credentials = make_credentials(expired=True)

    with bind_backend_credentials(credentials):

        with pytest.raises(BarofitAuthenticationError):

            MCPAuthBoundary()


def test_other_user_rejected():

    first = make_credentials()
    second = make_credentials()

    with bind_backend_credentials(first):

        boundary = MCPAuthBoundary()

        with bind_backend_credentials(second):

            with pytest.raises(BarofitPermissionError):

                boundary.verify()

        boundary.close()


def test_same_user_different_credentials_rejected():

    first = make_credentials()

    second = make_credentials(
        user_id=first.principal.user_id,
        token="another.payload.signature",
    )

    with bind_backend_credentials(first):

        boundary = MCPAuthBoundary()

        with bind_backend_credentials(second):

            with pytest.raises(BarofitPermissionError):

                boundary.verify()

        boundary.close()


def test_revoked_context():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

    with pytest.raises(BarofitAuthenticationError):

        boundary.verify()

    boundary.close()


def test_closed_boundary():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

        boundary.close()

        with pytest.raises(BarofitAuthenticationError):

            boundary.verify()


def test_close_is_idempotent():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

        boundary.close()
        boundary.close()

        with pytest.raises(BarofitAuthenticationError):

            boundary.verify()


def test_boundary_repr_no_credentials():

    credentials = make_credentials(
        token="private.payload.signature"
    )

    with bind_backend_credentials(credentials):

        boundary = MCPAuthBoundary()

        text = repr(boundary)

        assert credentials.user_id not in text

        assert "private.payload.signature" not in text

        boundary.close()
