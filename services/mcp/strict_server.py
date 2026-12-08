from mcp.server import MCPServer
from mcp.types import CallToolResult

from app.agent.tool_registry import ToolExecutionError

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
)


def build_protocol_error(message):

    # 원본 입력값이나 인증 정보를 오류에 포함하지 않음
    return CallToolResult.model_validate({
        "isError": True,
        "content": [
            {
                "type": "text",
                "text": message,
            }
        ],
    })


class StrictAuthenticatedMCPServer(MCPServer):

    def __init__(
        self,
        *,
        executor,
        boundary,
        **kwargs,
    ):

        self._backend_executor = executor
        self._auth_boundary = boundary

        super().__init__(**kwargs)

    async def call_tool(
        self,
        name,
        arguments,
        context=None,
    ):

        # SDK의 Tool Argument 변환 이전에 인증 검증
        try:

            self._auth_boundary.verify()

        except (
            BarofitAuthenticationError,
            BarofitPermissionError,
        ):

            return build_protocol_error(
                "Tool authorization failed"
            )

        # MCP 요청 객체에 포함된 Argument 검증
        try:

            if type(arguments) is not dict:

                raise ToolExecutionError(
                    "Invalid tool arguments"
                )

            validated = (
                self._backend_executor.validate_arguments(
                    name,
                    arguments,
                )
            )

        except ToolExecutionError:

            return build_protocol_error(
                "Invalid tool arguments"
            )

        # 검증된 Argument만 기존 MCP 실행기로 전달
        return await super().call_tool(
            name,
            validated,
            context,
        )
