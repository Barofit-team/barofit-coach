import pytest

from app.clients.live_backend_policy import (
    LiveBackendPolicy,
    LiveBackendPolicyError,
    validate_https_origin,
    validate_jwks_url,
)


# 외부 요청을 발생시키지 않는 합성 주소
ORIGIN = "https://gateway.example.com"

JWKS = (
    "https://identity.example.com/"
    ".well-known/jwks.json"
)


def make_policy(**overrides):

    values = {
        "enabled": True,
        "approved_origin": ORIGIN,
        "jwks_url": JWKS,
    }

    values.update(overrides)

    return LiveBackendPolicy(**values)


@pytest.mark.parametrize(
    "value",
    [
        ORIGIN,
        ORIGIN + "/",
        ORIGIN + ":443",
        "https://GATEWAY.EXAMPLE.COM",
    ],
)
def test_valid_origin(value):

    assert validate_https_origin(value) == ORIGIN


@pytest.mark.parametrize(
    "value",
    [
        "",
        None,
        "http://gateway.example.com",
        "ftp://gateway.example.com",
        "https://localhost",
        "https://127.0.0.1",
        "https://192.168.0.10",
        "https://[::1]",
        "https://service.local",
        "https://service.internal",
        "https://service.localhost",
        "https://gateway.example.com:8080",
        "https://user@gateway.example.com",
        "https://user:pass@gateway.example.com",
        ORIGIN + "/api/v1",
        ORIGIN + "?query=1",
        ORIGIN + "#fragment",
        ORIGIN + "\\path",
        ORIGIN + "%2f",
        " " + ORIGIN,
        ORIGIN + "\n",
        "https://bad_host.example.com",
        "https://-gateway.example.com",
        "https://gateway-.example.com",
        "https://gateway..example.com",
    ],
)
def test_unsafe_origin_rejected(value):

    with pytest.raises(LiveBackendPolicyError):

        validate_https_origin(value)


@pytest.mark.parametrize(
    "value",
    [
        JWKS,
        ORIGIN + "/.well-known/jwks.json",
        ORIGIN + "/api/v1/auth/jwks",
    ],
)
def test_valid_jwks_url(value):

    assert validate_jwks_url(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        None,
        ORIGIN,
        ORIGIN + "/",
        ORIGIN + "/../jwks",
        ORIGIN + "/./jwks",
        JWKS + "?token=secret",
        JWKS + "#fragment",
        "http://identity.example.com/jwks",
        "https://user@identity.example.com/jwks",
    ],
)
def test_invalid_jwks_url(value):

    with pytest.raises(LiveBackendPolicyError):

        validate_jwks_url(value)


def test_live_connection_disabled_by_default():

    policy = LiveBackendPolicy()

    with pytest.raises(LiveBackendPolicyError):

        policy.validate(
            app_env="local",
            base_url=ORIGIN,
        )


@pytest.mark.parametrize(
    "enabled",
    [False, None, 1, "true"],
)
def test_explicit_approval_required(enabled):

    policy = make_policy(enabled=enabled)

    with pytest.raises(LiveBackendPolicyError):

        policy.validate(
            app_env="local",
            base_url=ORIGIN,
        )


@pytest.mark.parametrize(
    "environment",
    [
        "production",
        "prod",
        "staging",
        "test",
        None,
    ],
)
def test_unapproved_environment_rejected(environment):

    policy = make_policy()

    with pytest.raises(LiveBackendPolicyError):

        policy.validate(
            app_env=environment,
            base_url=ORIGIN,
        )


def test_unapproved_origin_rejected():

    policy = make_policy()

    with pytest.raises(LiveBackendPolicyError):

        policy.validate(
            app_env="local",
            base_url="https://other.example.com",
        )


def test_missing_approved_origin_rejected():

    policy = make_policy(
        approved_origin=""
    )

    with pytest.raises(LiveBackendPolicyError):

        policy.validate(
            app_env="local",
            base_url=ORIGIN,
        )


def test_missing_jwks_rejected():

    policy = make_policy(
        jwks_url=""
    )

    with pytest.raises(LiveBackendPolicyError):

        policy.validate(
            app_env="local",
            base_url=ORIGIN,
        )


def test_approved_local_connection_policy():

    policy = make_policy()

    assert policy.validate(
        app_env="local",
        base_url=ORIGIN,
    ) == ORIGIN


def test_policy_is_immutable():

    policy = make_policy()

    with pytest.raises(AttributeError):

        policy.enabled = False
