from types import SimpleNamespace

import pytest

from app.clients.live_backend_factory import (
    build_live_policy,
)

from app.clients.live_backend_policy import (
    LiveBackendPolicyError,
)


ORIGIN = "https://gateway.example.com"

JWKS = (
    "https://identity.example.com/"
    ".well-known/jwks.json"
)


def make_settings(**overrides):

    values = {
        "app_env": "local",
        "enable_live_backend": True,
        "use_mock_api": False,
        "use_mock_llm": True,
        "use_jwt_auth": True,
        "barofit_api_base_url": ORIGIN,
        "live_backend_approved_origin": ORIGIN,
        "live_backend_jwks_url": JWKS,
        "api_timeout": 10.0,
    }

    values.update(overrides)

    return SimpleNamespace(**values)


def make_auth_settings(**overrides):

    values = {
        "jwt_jwks_url": JWKS,
        "jwt_allow_local_http": False,
    }

    values.update(overrides)

    return SimpleNamespace(**values)


def test_approved_live_policy():

    policy = build_live_policy(
        make_settings(),
        make_auth_settings(),
    )

    assert policy.enabled is True
    assert policy.approved_origin == ORIGIN
    assert policy.jwks_url == JWKS


@pytest.mark.parametrize(
    "field,value",
    [
        ("enable_live_backend", False),
        ("use_mock_api", True),
        ("use_mock_llm", False),
        ("use_jwt_auth", False),
    ],
)
def test_live_mode_requires_approved_settings(
    field,
    value,
):

    settings = make_settings(
        **{field: value}
    )

    with pytest.raises(RuntimeError):

        build_live_policy(
            settings,
            make_auth_settings(),
        )


@pytest.mark.parametrize(
    "environment",
    ["production", "staging", "test"],
)
def test_live_environment_restricted(environment):

    with pytest.raises(LiveBackendPolicyError):

        build_live_policy(
            make_settings(app_env=environment),
            make_auth_settings(),
        )


def test_unapproved_gateway_rejected():

    with pytest.raises(LiveBackendPolicyError):

        build_live_policy(
            make_settings(
                barofit_api_base_url=(
                    "https://other.example.com"
                )
            ),
            make_auth_settings(),
        )


def test_jwks_mismatch_rejected():

    with pytest.raises(RuntimeError):

        build_live_policy(
            make_settings(),
            make_auth_settings(
                jwt_jwks_url=(
                    "https://other.example.com/jwks"
                )
            ),
        )


def test_local_http_jwks_disabled():

    with pytest.raises(RuntimeError):

        build_live_policy(
            make_settings(),
            make_auth_settings(
                jwt_allow_local_http=True,
            ),
        )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://identity.example.com/jwks",
        "https://identity.example.com/jwks?secret=1",
    ],
)
def test_invalid_jwks_rejected(url):

    with pytest.raises(LiveBackendPolicyError):

        build_live_policy(
            make_settings(),
            make_auth_settings(
                jwt_jwks_url=url,
            ),
        )


def test_unapproved_http_gateway_rejected():

    with pytest.raises(LiveBackendPolicyError):

        build_live_policy(
            make_settings(
                barofit_api_base_url=(
                    "http://gateway.example.com"
                )
            ),
            make_auth_settings(),
        )
