from types import SimpleNamespace

import pytest

from fastapi import HTTPException

from app.api import backend_agent_dependencies as deps
from app.api import chat as chat_api

from app.clients.live_backend_factory import (
    open_live_backend,
)

from tests.unit.test_live_backend_factory import (
    make_settings,
    make_auth_settings,
)


@pytest.fixture
def live_environment(monkeypatch):

    settings = make_settings(
        use_mcp_tools=True,
        use_persistent_sessions=True,
        use_usage_limits=True,
        use_idempotency=True,
    )

    auth = make_auth_settings()

    monkeypatch.setattr(
        deps, "get_settings",
        lambda: settings,
    )

    monkeypatch.setattr(
        deps, "get_auth_settings",
        lambda: auth,
    )

    monkeypatch.setattr(
        chat_api, "get_settings",
        lambda: settings,
    )

    return settings, auth


def test_approved_live_factory(live_environment):

    factory = deps.get_authenticated_backend_factory()

    assert factory is open_live_backend

    deps.validate_backend_agent_mode(factory)


def test_approved_live_router(live_environment):

    chat_api.require_local_mock()


def test_mock_router_preserved(live_environment):

    settings, _ = live_environment

    settings.use_mock_api = True
    settings.enable_live_backend = False

    chat_api.require_local_mock()

    assert (
        deps.get_authenticated_backend_factory()
        is None
    )


@pytest.mark.parametrize(
    "field",
    [
        "enable_live_backend",
        "use_jwt_auth",
        "use_mock_llm",
        "use_mcp_tools",
        "use_persistent_sessions",
        "use_usage_limits",
        "use_idempotency",
    ],
)
def test_missing_live_protection_rejected(
    live_environment,
    field,
):

    settings, _ = live_environment

    setattr(settings, field, False)

    with pytest.raises(HTTPException):

        deps.get_authenticated_backend_factory()


@pytest.mark.parametrize(
    "environment",
    ["production", "staging", "test"],
)
def test_unapproved_environment(
    live_environment,
    environment,
):

    settings, _ = live_environment

    settings.app_env = environment

    with pytest.raises(HTTPException):

        chat_api.require_local_mock()

    with pytest.raises(HTTPException):

        deps.get_authenticated_backend_factory()


def test_unapproved_factory_rejected(
    live_environment,
):

    with pytest.raises(HTTPException):

        deps.validate_backend_agent_mode(
            lambda: None
        )


def test_gateway_mismatch(live_environment):

    settings, _ = live_environment

    settings.barofit_api_base_url = (
        "https://unapproved.example.com"
    )

    with pytest.raises(HTTPException):

        deps.get_authenticated_backend_factory()


def test_jwks_mismatch(live_environment):

    _, auth = live_environment

    auth.jwt_jwks_url = (
        "https://unapproved.example.com/jwks"
    )

    with pytest.raises(HTTPException):

        deps.get_authenticated_backend_factory()


def test_router_blocks_disabled_live_mode(
    live_environment,
):

    settings, _ = live_environment

    settings.enable_live_backend = False

    with pytest.raises(HTTPException):

        chat_api.require_local_mock()
