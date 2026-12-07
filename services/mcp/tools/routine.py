from typing import Any

from mcp.server import MCPServer

from services.mcp.tools.common import (
    execute_barofit_tool,
)


def register_routine_tools(server: MCPServer):

    @server.tool()
    async def get_exercise_catalog() -> dict[str, Any]:
        """
        Retrieve available workout exercises.
        """

        return await execute_barofit_tool(
            "get_exercise_catalog"
        )

    @server.tool()
    async def get_recommended_routines() -> dict[str, Any]:
        """
        Retrieve recommended workout routine templates.
        """

        return await execute_barofit_tool(
            "get_recommended_routines"
        )

    @server.tool()
    async def get_weekly_plan(
        week_start: str,
    ) -> dict[str, Any]:
        """
        Retrieve the user's existing weekly workout plan.
        week_start must be a Monday in YYYY-MM-DD format.
        """

        return await execute_barofit_tool(
            "get_weekly_plan",
            {
                "week_start": week_start,
            },
        )
