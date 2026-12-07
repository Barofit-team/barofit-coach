from typing import Any

from mcp.server import MCPServer

from services.mcp.tools.common import (
    execute_barofit_tool,
)


def register_profile_tools(server: MCPServer):

    @server.tool()
    async def get_user_profile() -> dict[str, Any]:
        """
        Retrieve the user's workout profile,
        goals and registered discomfort areas.
        """

        return await execute_barofit_tool(
            "get_user_profile"
        )
