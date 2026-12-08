from mcp.server import MCPServer

from services.mcp.tools.common import (
    ensure_local_mock_mode,
)

from services.mcp.tools.profile import (
    register_profile_tools,
)

from services.mcp.tools.workout import (
    register_workout_tools,
)

from services.mcp.tools.routine import (
    register_routine_tools,
)

from services.mcp.tools.coaching import (
    register_coaching_tools,
)


def create_mcp_server() -> MCPServer:

    # 로컬 Mock 환경에서만 서버 생성
    ensure_local_mock_mode()

    server = MCPServer(
        "Barofit AI Coach",
        instructions=(
            "Provide read-only workout data "
            "and personalized coaching tools. "
            "All current workout data is simulated. "
            "Do not treat mock data as real user data. "
            "Workout recommendations do not modify "
            "or save actual workout plans."
        ),
    )

    register_profile_tools(server)
    register_workout_tools(server)
    register_routine_tools(server)
    register_coaching_tools(server)

    return server


def main():

    server = create_mcp_server()

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
