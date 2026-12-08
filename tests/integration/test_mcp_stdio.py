import sys

from pathlib import Path

import pytest

from mcp import Client, StdioServerParameters


PROJECT_ROOT = (
    Path(__file__).resolve().parents[2]
)


def create_stdio_parameters():

    return StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "services.mcp.server",
        ],
        cwd=str(PROJECT_ROOT),
        env={
            "APP_ENV": "local",
            "USE_MOCK_API": "true",
            "USE_MOCK_LLM": "true",
        },
    )


@pytest.mark.asyncio
async def test_stdio_tool_discovery():

    async with Client(
        create_stdio_parameters()
    ) as client:

        result = await client.list_tools()

        assert len(result.tools) == 9


@pytest.mark.asyncio
async def test_stdio_coaching_tools():

    async with Client(
        create_stdio_parameters()
    ) as client:

        for name in (
            "get_tomorrow_coaching",
            "get_posture_coaching",
            "get_weekly_coaching",
        ):

            result = await client.call_tool(
                name,
                {},
            )

            assert not result.is_error

            payload = result.structured_content

            assert payload["mock_mode"] is True
            assert payload["data"]["answer"]


@pytest.mark.asyncio
async def test_stdio_invalid_arguments():

    async with Client(
        create_stdio_parameters()
    ) as client:

        result = await client.call_tool(
            "get_weekly_progress",
            {"week_start": "invalid-date"},
        )

        assert result.is_error
