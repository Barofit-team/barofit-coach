from pathlib import Path

import pytest

from app.config import Settings

from app.security.auth_runtime import (
    validate_auth_mode,
)


def valid_settings(**changes):

    values = {
        "app_env": "local",
        "use_mock_api": True,
        "use_mock_llm": True,
        "use_persistent_sessions": True,
        "use_usage_limits": True,
        "use_idempotency": True,
        "use_jwt_auth": True,
        "session_database_path": "data/auth-test.db",
    }

    values.update(changes)

    return Settings(**values)


def test_valid_auth_configuration():

    validate_auth_mode(valid_settings())


@pytest.mark.parametrize(
    "field,value",
    [
        ("app_env", "production"),
        ("use_mock_api", False),
        ("use_mock_llm", False),
        ("use_persistent_sessions", False),
        ("use_usage_limits", False),
        ("use_idempotency", False),
        ("session_database_path", "data/chat_history.db"),
    ],
)
def test_invalid_auth_configuration(field, value):

    with pytest.raises(RuntimeError):

        validate_auth_mode(
            valid_settings(**{field: value})
        )


def test_legacy_mock_configuration():

    validate_auth_mode(
        valid_settings(
            use_jwt_auth=False,
            use_persistent_sessions=False,
            use_usage_limits=False,
            use_idempotency=False,
        )
    )
