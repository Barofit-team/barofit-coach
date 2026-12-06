from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agent.coaching_agent import CoachingRegistry
from app.agent.tool_registry import ToolExecutionError
from app.agent.mcp_executor import MCPToolExecutor

from services.mcp.client import (
    execute_mcp_tool,
    MCPToolError,
)


@pytest.fixture
def client():

    # 외부 호출 없이 MCP Client 응답 재현
    definitions = CoachingRegistry().list_tools()

    tools = [
        SimpleNamespace(
            name=tool["name"],
            input_schema=deepcopy(
                tool["parameters"]
            ),
        )
        for tool in definitions
    ]

    mock = SimpleNamespace(
        list_tools=AsyncMock(
            return_value=SimpleNamespace(
                tools=tools,
                next_cursor=None,
            )
        ),
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                is_error=False,
                structured_content={
                    "mock_mode": True,
                    "data": {"weeklyGoal": 3},
                },
            )
        ),
    )

    return mock


def test_uninitialized_executor(client):

    executor = MCPToolExecutor(client)

    with pytest.raises(ToolExecutionError):
        executor.list_tools()


@pytest.mark.asyncio
async def test_executor_initialization(client):

    executor = MCPToolExecutor(client)

    await executor.initialize()

    assert len(executor.list_tools()) == 9


@pytest.mark.asyncio
async def test_missing_server_tool(client):

    client.list_tools.return_value.tools.pop()

    executor = MCPToolExecutor(client)

    with pytest.raises(MCPToolError):
        await executor.initialize()


@pytest.mark.asyncio
async def test_schema_mismatch(client):

    for tool in client.list_tools.return_value.tools:

        if tool.name == "get_weekly_progress":
            tool.input_schema["required"] = []

    executor = MCPToolExecutor(client)

    with pytest.raises(MCPToolError):
        await executor.initialize()


@pytest.mark.asyncio
async def test_execute_through_mcp(client):

    executor = MCPToolExecutor(client)

    await executor.initialize()

    result = await executor.execute(
        "get_weekly_progress",
        '{"week_start": "2026-11-30"}',
    )

    assert result["weeklyGoal"] == 3

    client.call_tool.assert_awaited_once_with(
        "get_weekly_progress",
        {"week_start": "2026-11-30"},
    )

    assert executor.completed_calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,arguments",
    [
        ("unknown_tool", {}),
        ("get_user_profile", {"extra": True}),
        ("get_weekly_progress", {}),
        ("get_weekly_progress", {"week_start": 123}),
        ("get_user_profile", "invalid-json"),
        ("get_user_profile", "[]"),
    ],
)
async def test_invalid_arguments(
    client,
    name,
    arguments,
):

    executor = MCPToolExecutor(client)

    await executor.initialize()

    with pytest.raises(ToolExecutionError):

        await executor.execute(
            name,
            arguments,
        )

    client.call_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_mcp_tool_error(client):

    client.call_tool.return_value.is_error = True

    with pytest.raises(MCPToolError):

        await execute_mcp_tool(
            client,
            "get_user_profile",
            {},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        None,
        {"mock_mode": False, "data": {}},
        {"mock_mode": True},
    ],
)
async def test_invalid_mcp_payload(
    client,
    payload,
):

    client.call_tool.return_value.structured_content = (
        payload
    )

    with pytest.raises(MCPToolError):

        await execute_mcp_tool(
            client,
            "get_user_profile",
            {},
        )


@pytest.mark.asyncio
async def test_transport_failure(client):

    client.call_tool.side_effect = RuntimeError(
        "connection lost"
    )

    with pytest.raises(MCPToolError):

        await execute_mcp_tool(
            client,
            "get_user_profile",
            {},
        )


@pytest.mark.asyncio
async def test_card_data_preserved(client):

    client.call_tool.return_value.structured_content = {
        "mock_mode": True,
        "data": {
            "mock_mode": True,
            "recommended_routines": [
                {
                    "routine_id": "mock-routine-001",
                    "name": "초급 상체 루틴",
                    "category": "UPPER_BODY",
                    "exercises": ["푸시업"],
                    "exercise_count": 1,
                    "estimated_minutes": 15,
                    "estimated_kcal": None,
                }
            ],
        },
    }

    executor = MCPToolExecutor(client)

    await executor.initialize()

    await executor.execute(
        "get_tomorrow_coaching",
        {},
    )

    cards = executor.get_cards()

    assert len(cards) == 1
    assert cards[0].routine_id == "mock-routine-001"


@pytest.mark.asyncio
async def test_cards_cleared_after_failed_recommendation(
    client,
):

    executor = MCPToolExecutor(client)

    await executor.initialize()

    client.call_tool.return_value.structured_content = {
        "mock_mode": True,
        "data": {
            "mock_mode": True,
            "recommended_routines": [
                {
                    "routine_id": "mock-routine-001",
                    "name": "초급 상체 루틴",
                    "category": "UPPER_BODY",
                    "exercises": ["푸시업"],
                    "estimated_minutes": 15,
                }
            ],
        },
    }

    await executor.execute(
        "get_tomorrow_coaching",
        {},
    )

    assert len(executor.get_cards()) == 1

    client.call_tool.return_value.is_error = True

    with pytest.raises(MCPToolError):

        await executor.execute(
            "get_tomorrow_coaching",
            {},
        )

    assert executor.get_cards() == []
