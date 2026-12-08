import asyncio
import time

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


# 실제 인증 토큰이 아닌 테스트 문자열
TOKEN_A = "test-header.test-payload.test-signature-a"
TOKEN_B = "test-header.test-payload.test-signature-b"


def make_credentials(token=TOKEN_A, expired=False):

    now = int(time.time())

    principal = AuthenticatedPrincipal(
        user_id=uuid4(),
        role="USER",
        token_id=uuid4(),
        issued_at=now - 100,
        expires_at=(
            now - 1
            if expired
            else now + 800
        ),
    )

    return BackendCredentials(
        principal=principal,
        access_token=SecretStr(token),
    )


def test_credential_repr_masks_token():

    credentials = make_credentials()

    assert TOKEN_A not in repr(credentials)
    assert TOKEN_A not in str(credentials)


def test_credential_owner():

    credentials = make_credentials()

    assert credentials.user_id == str(
        credentials.principal.user_id
    )


def test_valid_authorization_header():

    credentials = make_credentials()

    assert credentials.authorization_headers() == {
        "Authorization": f"Bearer {TOKEN_A}"
    }


def test_expired_credentials_rejected():

    credentials = make_credentials(expired=True)

    with pytest.raises(AuthenticationError):

        credentials.authorization_headers()


def test_raw_token_type_rejected():

    credentials = make_credentials()

    with pytest.raises(TypeError):

        BackendCredentials(
            principal=credentials.principal,
            access_token=TOKEN_A,
        )


@pytest.mark.parametrize(
    "token",
    [
        "",
        "invalid",
        "a.b.c\n",
        "a.b. c",
        "a" * 8193,
    ],
)
def test_invalid_token_format(token):

    credentials = make_credentials()

    with pytest.raises(AuthenticationError):

        BackendCredentials(
            principal=credentials.principal,
            access_token=SecretStr(token),
        )


def test_no_default_credentials():

    assert get_current_credentials() is None


def test_missing_credentials_fail_closed():

    with pytest.raises(AuthenticationError):

        require_backend_credentials()


def test_context_binding_and_cleanup():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        assert get_current_credentials() is credentials

    assert get_current_credentials() is None


def test_context_cleanup_after_error():

    credentials = make_credentials()

    with pytest.raises(RuntimeError):

        with bind_backend_credentials(credentials):

            raise RuntimeError("Test failure")

    assert get_current_credentials() is None


def test_nested_context_restoration():

    a = make_credentials(TOKEN_A)
    b = make_credentials(TOKEN_B)

    with bind_backend_credentials(a):

        with bind_backend_credentials(b):

            assert get_current_credentials() is b

        assert get_current_credentials() is a

    assert get_current_credentials() is None


def test_invalid_context_type_rejected():

    with pytest.raises(TypeError):

        with bind_backend_credentials("invalid"):
            pass


def test_backend_authorization_owner():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        headers = build_backend_authorization(
            credentials.user_id
        )

        assert headers["Authorization"] == (
            f"Bearer {TOKEN_A}"
        )


def test_backend_authorization_other_owner_blocked():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        with pytest.raises(AuthenticationError):

            build_backend_authorization(
                str(uuid4())
            )


def test_backend_authorization_missing_context():

    with pytest.raises(AuthenticationError):

        build_backend_authorization(
            str(uuid4())
        )


def test_expired_context_rejected():

    credentials = make_credentials(
        expired=True
    )

    with bind_backend_credentials(credentials):

        with pytest.raises(AuthenticationError):

            require_backend_credentials()


@pytest.mark.asyncio
async def test_concurrent_context_isolation():

    a = make_credentials(TOKEN_A)
    b = make_credentials(TOKEN_B)

    ready_a = asyncio.Event()
    ready_b = asyncio.Event()

    async def worker(
        credentials,
        ready,
        other_ready,
    ):

        with bind_backend_credentials(credentials):

            ready.set()

            await other_ready.wait()

            await asyncio.sleep(0)

            assert get_current_credentials() is (
                credentials
            )

            result = build_backend_authorization(
                credentials.user_id
            )

        assert get_current_credentials() is None

        return result

    first, second = await asyncio.gather(
        worker(a, ready_a, ready_b),
        worker(b, ready_b, ready_a),
    )

    assert first["Authorization"] == f"Bearer {TOKEN_A}"
    assert second["Authorization"] == f"Bearer {TOKEN_B}"

    assert get_current_credentials() is None


@pytest.mark.asyncio
async def test_context_cleanup_after_cancellation():

    credentials = make_credentials()

    started = asyncio.Event()
    cleaned = asyncio.Event()

    async def worker():

        try:

            with bind_backend_credentials(credentials):

                started.set()

                await asyncio.sleep(60)

        finally:

            assert get_current_credentials() is None

            cleaned.set()

    task = asyncio.create_task(worker())

    await started.wait()

    task.cancel()

    with pytest.raises(asyncio.CancelledError):

        await task

    assert cleaned.is_set()

    assert get_current_credentials() is None
