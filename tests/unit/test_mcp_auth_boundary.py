import json

import pytest

from app.agent.coaching_agent import (
    CoachingRegistry,
)

from app.agent.mcp_executor import (
    MCPToolExecutor,
)

from app.agent.tool_registry import (
    ToolExecutionError,
)


@pytest.fixture
def executor():

    return MCPToolExecutor(
        client=None
    )


def test_tool_schema_has_no_credentials():

    tools = CoachingRegistry().list_tools()

    forbidden = {
        "access_token",
        "refresh_token",
        "authorization",
        "jwt",
        "password",
        "user_id",
        "userid",
        "api_key",
    }

    for tool in tools:

        properties = tool["parameters"].get(
            "properties",
            {},
        )

        assert not (
            forbidden
            & {
                name.lower()
                for name in properties
            }
        )


@pytest.mark.parametrize(
    "field",
    [
        "access_token",
        "refresh_token",
        "Authorization",
        "jwt",
        "user_id",
        "password",
        "api_key",
    ],
)
def test_credential_tool_arguments_rejected(
    executor,
    field,
):

    with pytest.raises(ToolExecutionError):

        executor.validate_arguments(
            "get_user_profile",
            {
                field: "test-value"
            },
        )


def test_json_credential_argument_rejected(
    executor,
):

    with pytest.raises(ToolExecutionError):

        executor.validate_arguments(
            "get_tomorrow_coaching",
            json.dumps({
                "access_token": "test-value",
            }),
        )


def test_normal_tool_arguments_accepted(executor):

    result = executor.validate_arguments(
        "get_user_profile",
        {},
    )

    assert result == {}
