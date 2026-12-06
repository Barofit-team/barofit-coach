import asyncio
import sys

from contextlib import asynccontextmanager
from pathlib import Path

from mcp import Client, StdioServerParameters

from app.config import get_settings


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class MCPConnectionError(RuntimeError):
    pass


class MCPToolError(RuntimeError):
    pass


class MCPTimeoutError(MCPToolError, TimeoutError):
    pass


class MCPTransportError(MCPConnectionError):
    pass


class MCPResponseError(MCPToolError):
    pass


def create_stdio_parameters():

    settings = get_settings()

    # 로컬 Mock 환경에서만 MCP 연결 허용
    if (
        settings.app_env != "local"
        or not settings.use_mock_api
    ):
        raise MCPConnectionError(
            "MCP requires local mock API mode"
        )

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
            "USE_MCP_TOOLS": "false",
            "GEMINI_API_KEY": "",
            "OPENAI_API_KEY": "",
        },
    )


@asynccontextmanager
async def open_mcp_client():

    params = create_stdio_parameters()

    # 연결 및 프로세스 종료를 SDK가 관리
    async with Client(params) as client:
        yield client


async def discover_mcp_tools(client):

    settings = get_settings()

    tools = []
    cursor = None
    seen_cursors = set()

    while True:

        kwargs = (
            {"cursor": cursor}
            if cursor is not None
            else {}
        )

        try:
            result = await asyncio.wait_for(
                client.list_tools(**kwargs),
                timeout=settings.mcp_timeout,
            )

        except TimeoutError:
            raise MCPTransportError(
                "MCP discovery timed out"
            ) from None

        except (ConnectionError, BrokenPipeError):
            raise MCPTransportError(
                "MCP transport failed"
            ) from None

        except Exception:
            raise MCPConnectionError(
                "MCP tool discovery failed"
            ) from None

        tools.extend(result.tools)

        cursor = result.next_cursor

        if cursor is None:
            break

        if cursor in seen_cursors:
            raise MCPConnectionError(
                "Invalid MCP pagination"
            )

        seen_cursors.add(cursor)

        if len(seen_cursors) > 20:
            raise MCPConnectionError(
                "MCP pagination limit exceeded"
            )

    return tools


async def execute_mcp_tool(
    client,
    name: str,
    arguments: dict,
):

    settings = get_settings()

    try:

        result = await asyncio.wait_for(
            client.call_tool(
                name,
                arguments,
            ),
            timeout=settings.mcp_timeout,
        )

    except TimeoutError:
        raise MCPTimeoutError(
            "MCP tool request timed out"
        ) from None

    except Exception:
        raise MCPToolError(
            "MCP tool request failed"
        ) from None

    if result.is_error:
        raise MCPToolError(
            "MCP server rejected tool request"
        )

    payload = result.structured_content

    # 서버 응답 및 Mock 데이터 여부 검증
    if not isinstance(payload, dict):
        raise MCPResponseError(
            "Invalid MCP response"
        )

    if payload.get("mock_mode") is not True:
        raise MCPResponseError(
            "Unexpected MCP data mode"
        )

    if "data" not in payload:
        raise MCPResponseError(
            "MCP response data is missing"
        )

    return payload["data"]
