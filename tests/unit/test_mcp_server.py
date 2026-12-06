import pytest

from mcp import Client

from app.config import get_settings

from app.agent.coaching_agent import CoachingRegistry

from services.mcp.server import create_mcp_server
from services.mcp.tools import common

from app.services.routine_cards import (
    extract_routine_cards,
)


TOOL_CASES = [
    ("get_user_profile", {}),
    ("get_exercise_catalog", {}),
    (
        "get_workout_history",
        {
            "start_date": "2026-11-23",
            "end_date": "2026-12-05",
        },
    ),
    (
        "get_weekly_progress",
        {"week_start": "2026-11-30"},
    ),
    ("get_recommended_routines", {}),
    (
        "get_weekly_plan",
        {"week_start": "2026-11-30"},
    ),
    ("get_tomorrow_coaching", {}),
    ("get_posture_coaching", {}),
    ("get_weekly_coaching", {}),
]


def test_server_initialization():

    server = create_mcp_server()

    assert type(server).__name__ == "MCPServer"


@pytest.mark.asyncio
async def test_tool_discovery():

    server = create_mcp_server()

    async with Client(server) as client:

        result = await client.list_tools()

        actual = {
            tool.name
            for tool in result.tools
        }

        expected = {
            name
            for name, _ in TOOL_CASES
        }

        assert actual == expected
        assert len(result.tools) == 9


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,arguments",
    TOOL_CASES,
)
async def test_tool_execution(
    name,
    arguments,
):

    server = create_mcp_server()

    async with Client(server) as client:

        result = await client.call_tool(
            name,
            arguments,
        )

        assert not result.is_error

        payload = result.structured_content

        assert payload["mock_mode"] is True
        assert "data" in payload


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,arguments",
    TOOL_CASES[:6],
)
async def test_original_data_preserved(
    name,
    arguments,
):

    # MCP 결과와 기존 Registry 결과 비교
    registry = CoachingRegistry()

    expected = await registry.execute(
        name,
        arguments,
    )

    server = create_mcp_server()

    async with Client(server) as client:

        result = await client.call_tool(
            name,
            arguments,
        )

        assert not result.is_error

        actual = result.structured_content["data"]

        assert actual == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,arguments",
    [
        (
            "get_weekly_progress",
            {"week_start": "2026-12-01"},
        ),
        (
            "get_weekly_plan",
            {"week_start": "invalid-date"},
        ),
        (
            "get_workout_history",
            {
                "start_date": "2026-12-05",
                "end_date": "2026-12-01",
            },
        ),
        (
            "get_workout_history",
            {
                "start_date": "2026-01-01",
                "end_date": "2026-12-05",
            },
        ),
    ],
)
async def test_invalid_arguments(
    name,
    arguments,
):

    server = create_mcp_server()

    async with Client(server) as client:

        result = await client.call_tool(
            name,
            arguments,
        )

        assert result.is_error


@pytest.mark.asyncio
async def test_unknown_tool_blocked():

    with pytest.raises(
        ValueError,
        match="Unsupported tool",
    ):

        await common.execute_barofit_tool(
            "unknown_tool",
            {},
        )


@pytest.mark.asyncio
async def test_extra_arguments_blocked():

    with pytest.raises(ValueError):

        await common.execute_barofit_tool(
            "get_user_profile",
            {"unexpected": "value"},
        )


def test_production_environment_blocked(monkeypatch):

    settings = get_settings().model_copy(
        update={"app_env": "production"}
    )

    monkeypatch.setattr(
        common,
        "get_settings",
        lambda: settings,
    )

    with pytest.raises(RuntimeError):

        create_mcp_server()


def test_real_backend_blocked(monkeypatch):

    settings = get_settings().model_copy(
        update={"use_mock_api": False}
    )

    monkeypatch.setattr(
        common,
        "get_settings",
        lambda: settings,
    )

    with pytest.raises(RuntimeError):

        create_mcp_server()


@pytest.mark.asyncio
async def test_routine_card_compatibility():

    server = create_mcp_server()

    async with Client(server) as client:

        result = await client.call_tool(
            "get_tomorrow_coaching",
            {},
        )

        assert not result.is_error

        cards = extract_routine_cards(
            "get_tomorrow_coaching",
            result.structured_content["data"],
        )

        assert len(cards) == 2

        assert all(
            card.is_mock
            for card in cards
        )


@pytest.mark.asyncio
async def test_posture_coaching_data():

    server = create_mcp_server()

    async with Client(server) as client:

        result = await client.call_tool(
            "get_posture_coaching",
            {},
        )

        assert not result.is_error

        data = result.structured_content["data"]

        assert data["weakest_exercise"] == "스쿼트"

        assert len(data["posture_analysis"]) == 3


@pytest.mark.asyncio
async def test_weekly_coaching_data():

    server = create_mcp_server()

    async with Client(server) as client:

        result = await client.call_tool(
            "get_weekly_coaching",
            {},
        )

        assert not result.is_error

        data = result.structured_content["data"]

        assert data["remaining"] == 3
        assert isinstance(data["weekly_plan"], list)
