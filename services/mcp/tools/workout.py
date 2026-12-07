from typing import Any

from mcp.server import MCPServer

from services.mcp.tools.common import (
    execute_barofit_tool,
)


def register_workout_tools(server: MCPServer):

    @server.tool()
    async def get_workout_history(
        start_date: str,
        end_date: str,
    ) -> dict[str, Any]:
        """
        Retrieve workout history within a date range.
        Dates must use YYYY-MM-DD format.
        """

        return await execute_barofit_tool(
            "get_workout_history",
            {
                "start_date": start_date,
                "end_date": end_date,
            },
        )

    @server.tool()
    async def get_weekly_progress(
        week_start: str,
    ) -> dict[str, Any]:
        """
        Retrieve weekly workout goals and progress.
        week_start must be a Monday in YYYY-MM-DD format.
        """

        return await execute_barofit_tool(
            "get_weekly_progress",
            {
                "week_start": week_start,
            },
        )
