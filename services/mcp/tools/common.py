from typing import Any

from app.config import get_settings

from app.agent.coaching_agent import CoachingRegistry
from app.agent.tool_registry import ToolExecutionError

from app.clients.exceptions import BarofitAPIError


def ensure_local_mock_mode():
    # 실제 운영 환경 및 백엔드 접근 제한
    settings = get_settings()

    if (
        settings.app_env != "local"
        or not settings.use_mock_api
    ):
        raise RuntimeError(
            "MCP requires local mock API mode"
        )


async def execute_barofit_tool(
    name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:

    ensure_local_mock_mode()

    registry = CoachingRegistry()

    allowed_tools = {
        tool["name"]
        for tool in registry.list_tools()
    }

    if name not in allowed_tools:
        raise ValueError("Unsupported tool")

    try:
        result = await registry.execute(
            name,
            arguments or {},
        )

    except ToolExecutionError:
        raise ValueError(
            "Invalid tool arguments"
        ) from None

    except BarofitAPIError:
        raise RuntimeError(
            "Backend request failed"
        ) from None

    return {
        "data": result,
        "mock_mode": True,
    }
