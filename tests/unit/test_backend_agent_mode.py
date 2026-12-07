from types import SimpleNamespace

import pytest

from fastapi import HTTPException

from app.api import backend_agent_dependencies as module


def make_settings():

    return {
        "app_env": "local",
        "use_jwt_auth": True,
        "use_mock_api": True,
        "use_mock_llm": True,
        "use_mcp_tools": True,
        "use_persistent_sessions": True,
        "use_usage_limits": True,
        "use_idempotency": True,
    }


def test_default_backend_factory_disabled():

    assert module.get_authenticated_backend_factory() is None


def test_default_mock_path_preserved(monkeypatch):

    def unexpected_settings():
        pytest.fail("Default path must remain unchanged")

    monkeypatch.setattr(
        module,
        "get_settings",
        unexpected_settings,
    )

    module.validate_backend_agent_mode(None)


def test_valid_backend_agent_mode(monkeypatch):

    settings = SimpleNamespace(**make_settings())

    monkeypatch.setattr(
        module,
        "get_settings",
        lambda: settings,
    )

    module.validate_backend_agent_mode(lambda: None)


@pytest.mark.parametrize(
    "field,value",
    [
        ("app_env", "production"),
        ("use_jwt_auth", False),
        ("use_mock_api", False),
        ("use_mock_llm", False),
        ("use_mcp_tools", False),
        ("use_persistent_sessions", False),
        ("use_usage_limits", False),
        ("use_idempotency", False),
    ],
)
def test_unsafe_backend_mode_blocked(
    monkeypatch,
    field,
    value,
):

    values = make_settings()
    values[field] = value

    monkeypatch.setattr(
        module,
        "get_settings",
        lambda: SimpleNamespace(**values),
    )

    with pytest.raises(HTTPException) as captured:

        module.validate_backend_agent_mode(
            lambda: None
        )

    assert captured.value.status_code == 503


def test_invalid_factory_rejected(monkeypatch):

    monkeypatch.setattr(
        module,
        "get_settings",
        lambda: SimpleNamespace(**make_settings()),
    )

    with pytest.raises(HTTPException):

        module.validate_backend_agent_mode("invalid")
