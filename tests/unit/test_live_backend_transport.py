from unittest.mock import Mock

import httpx
import pytest

from app.clients import secure_backend

from app.clients.live_backend_policy import (
    LiveBackendPolicy,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from tests.unit.test_live_backend_factory import (
    ORIGIN,
    JWKS,
    make_settings,
)


USER = "11111111-1111-4111-8111-111111111111"


def make_policy():

    return LiveBackendPolicy(
        enabled=True,
        approved_origin=ORIGIN,
        jwks_url=JWKS,
    )


@pytest.fixture
def transport_state(monkeypatch):

    settings = make_settings()

    monkeypatch.setattr(
        secure_backend,
        "get_settings",
        lambda: settings,
    )

    def reject_request(request):

        raise AssertionError(
            "Network request must not occur"
        )

    transport = httpx.MockTransport(
        reject_request
    )

    constructor = Mock(
        return_value=transport
    )

    monkeypatch.setattr(
        secure_backend.httpx,
        "AsyncHTTPTransport",
        constructor,
    )

    return settings, constructor


@pytest.mark.asyncio
async def test_approved_transport_created(
    transport_state,
):

    settings, constructor = transport_state

    async with SecureBackendClient(
        base_url=ORIGIN,
        trusted_origins=[ORIGIN],
        user_id=USER,
        live_policy=make_policy(),
    ) as client:

        assert client.base_url == ORIGIN

    constructor.assert_called_once()

    arguments = constructor.call_args.kwargs

    assert arguments["verify"] is True
    assert arguments["trust_env"] is False
    assert arguments["retries"] == 0


def test_live_transport_requires_policy(
    transport_state,
):

    _, constructor = transport_state

    with pytest.raises(RuntimeError):

        SecureBackendClient(
            base_url=ORIGIN,
            trusted_origins=[ORIGIN],
            user_id=USER,
        )

    constructor.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("enable_live_backend", False),
        ("use_mock_api", True),
        ("use_jwt_auth", False),
    ],
)
def test_disabled_live_transport_rejected(
    transport_state,
    field,
    value,
):

    settings, constructor = transport_state

    setattr(settings, field, value)

    with pytest.raises(RuntimeError):

        SecureBackendClient(
            base_url=ORIGIN,
            trusted_origins=[ORIGIN],
            user_id=USER,
            live_policy=make_policy(),
        )

    constructor.assert_not_called()


def test_mismatched_policy_rejected(
    transport_state,
):

    settings, constructor = transport_state

    settings.live_backend_jwks_url = (
        "https://other.example.com/jwks"
    )

    with pytest.raises(RuntimeError):

        SecureBackendClient(
            base_url=ORIGIN,
            trusted_origins=[ORIGIN],
            user_id=USER,
            live_policy=make_policy(),
        )

    constructor.assert_not_called()


def test_mock_and_live_policy_cannot_mix(
    transport_state,
):

    _, constructor = transport_state

    with pytest.raises(ValueError):

        SecureBackendClient(
            base_url=ORIGIN,
            trusted_origins=[ORIGIN],
            user_id=USER,
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200)
            ),
            live_policy=make_policy(),
        )

    constructor.assert_not_called()


@pytest.mark.asyncio
async def test_existing_mock_transport_preserved(
    transport_state,
):

    _, constructor = transport_state

    async with SecureBackendClient(
        base_url=ORIGIN,
        trusted_origins=[ORIGIN],
        user_id=USER,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200)
        ),
    ) as client:

        assert client.base_url == ORIGIN

    constructor.assert_not_called()
