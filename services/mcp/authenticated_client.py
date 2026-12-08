import asyncio
import json

from contextlib import asynccontextmanager

from mcp import Client

from app.security.json_safety import (
    strict_json_loads,
    validate_json_value,
)

from app.agent.tool_registry import ToolExecutionError

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitConnectionError,
    BarofitNotFoundError,
    BarofitResponseError,
)

from app.services.backend_coaching.facade import (
    BackendCoachingFacade,
)

from app.services.backend_coaching.executor import (
    BackendToolExecutor,
)

from services.mcp.auth_boundary import (
    MCPAuthBoundary,
)

from services.mcp.authenticated_server import (
    create_authenticated_server,
)


MCP_READ_TIMEOUT = 40

MAX_MCP_RESULT_BYTES = 2 * 1024 * 1024


def reject_duplicate_keys(pairs):

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError("Duplicate MCP response key")

        result[key] = value

    return result


def reject_constant(value):

    raise ValueError("Invalid MCP numeric constant")


def decode_mcp_result(result):

    if result.is_error:

        raise ToolExecutionError(
            "MCP protocol tool error"
        )

    try:

        structured = getattr(
            result,
            "structured_content",
            None,
        )

        if structured is not None:

            # 구조화 응답도 JSON 자료형과 자원 제한 검증
            validate_json_value(structured)

            encoded = json.dumps(
                structured,
                ensure_ascii=False,
                allow_nan=False,
            )

        else:

            content = result.content

            if len(content) != 1:
                raise ValueError("Unexpected MCP content")

            item = content[0]

            if getattr(item, "type", None) != "text":
                raise ValueError("Unexpected content type")

            encoded = item.text

        if (
            len(encoded.encode("utf-8"))
            > MAX_MCP_RESULT_BYTES
        ):
            raise ValueError("MCP result too large")

        payload = strict_json_loads(encoded)

        if type(payload) is not dict:
            raise ValueError("Invalid MCP response")

        if type(payload.get("ok")) is not bool:
            raise ValueError("Invalid MCP response status")

        if payload["ok"]:

            if set(payload) != {"ok", "data"}:
                raise ValueError("Invalid success envelope")

            if type(payload["data"]) not in (dict, list):
                raise ValueError("Invalid MCP result data")

        else:

            if set(payload) != {"ok", "error"}:
                raise ValueError("Invalid error envelope")

            if type(payload["error"]) is not str:
                raise ValueError("Invalid MCP error code")

    except (
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
    ):

        raise BarofitResponseError(
            "Invalid MCP response"
        ) from None

    if payload["ok"]:
        return payload["data"]

    error = payload["error"]

    if error == "AUTHORIZATION_FAILED":

        raise BarofitAuthenticationError(
            "MCP authorization failed"
        )

    if error == "INVALID_TOOL_ARGUMENTS":

        raise ToolExecutionError(
            "Invalid MCP tool arguments"
        )

    if error == "RESOURCE_UNAVAILABLE":

        raise BarofitNotFoundError(
            "MCP resource unavailable"
        )

    if error == "BACKEND_UNAVAILABLE":

        raise BarofitConnectionError(
            "MCP backend unavailable"
        )

    raise BarofitResponseError(
        "MCP backend tool failed"
    )


class AuthenticatedMCPClient:

    def __init__(
        self,
        client,
        executor,
        boundary,
    ):

        self._client = client
        self._executor = executor
        self._boundary = boundary

        self._active = True

        # MCP Client는 요청별로 생성하며 동시 호출을 직렬화
        self._lock = asyncio.Lock()

    def _verify(self):

        if not self._active:

            raise BarofitAuthenticationError(
                "MCP client is closed"
            )

        self._boundary.verify()

    async def list_tools(self):

        self._verify()

        async with self._lock:

            self._verify()

            result = await self._client.list_tools()

            self._verify()

            tools = result.tools

            names = [
                tool.name for tool in tools
            ]

            expected = {
                item["name"]
                for item in self._executor.list_tools()
            }

            if (
                set(names) != expected
                or len(names) != len(expected)
            ):

                raise BarofitResponseError(
                    "MCP tool registry mismatch"
                )

            return [
                tool.model_dump(
                    mode="json",
                    by_alias=True,
                )
                for tool in tools
            ]

    async def execute(
        self,
        name,
        arguments,
    ):

        self._verify()

        # SDK 호출 이전에 허용된 Argument만 통과
        validated = self._executor.validate_arguments(
            name,
            arguments,
        )

        async with self._lock:

            self._verify()

            try:

                result = await self._client.call_tool(
                    name,
                    validated,
                )

            except TimeoutError:

                raise BarofitConnectionError(
                    "MCP tool request timed out"
                ) from None

            self._verify()

            return decode_mcp_result(result)

    def invalidate(self):

        self._active = False


@asynccontextmanager
async def open_authenticated_mcp(backend_client):

    boundary = MCPAuthBoundary()
    wrapper = None

    try:

        facade = BackendCoachingFacade(
            backend_client
        )

        executor = BackendToolExecutor(
            facade
        )

        server = create_authenticated_server(
            executor,
            boundary,
        )

        # 별도 프로세스 없이 실제 MCP Protocol 사용
        async with Client(
            server,
            raise_exceptions=True,
            read_timeout_seconds=MCP_READ_TIMEOUT,
        ) as client:

            wrapper = AuthenticatedMCPClient(
                client,
                executor,
                boundary,
            )

            try:

                yield wrapper

            finally:

                # SDK 종료 이전에 추가 Tool 호출 차단
                wrapper.invalidate()

    finally:

        boundary.close()
