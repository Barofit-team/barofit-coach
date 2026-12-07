from typing import Any

from mcp.server import MCPServer

from services.mcp.tools.common import (
    execute_barofit_tool,
)


def register_coaching_tools(server: MCPServer):

    @server.tool()
    async def get_tomorrow_coaching() -> dict[str, Any]:
        """
        Recommend tomorrow's workout routines using
        workout history and user profile.
        Return structured routine recommendations.
        """

        return await execute_barofit_tool(
            "get_tomorrow_coaching"
        )

    @server.tool()
    async def get_posture_coaching() -> dict[str, Any]:
        """
        Analyze weak exercises, posture scores,
        repeated errors and improvement suggestions.
        """

        return await execute_barofit_tool(
            "get_posture_coaching"
        )

    @server.tool()
    async def get_weekly_coaching() -> dict[str, Any]:
        """
        Recommend a workout plan for the remaining
        days of the current week without saving it.
        """

        return await execute_barofit_tool(
            "get_weekly_coaching"
        )
