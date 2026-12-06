import json

from copy import deepcopy

from app.agent.coaching_agent import CoachingRegistry
from app.agent.tool_registry import ToolExecutionError

from app.services.routine_cards import extract_routine_cards

from services.mcp.client import (
    discover_mcp_tools,
    execute_mcp_tool,
    MCPToolError,
)


class MCPToolExecutor:

    def __init__(self, client):

        self.client = client

        self._definitions = (
            CoachingRegistry().list_tools()
        )

        self._allowed_tools = {
            tool["name"]: tool
            for tool in self._definitions
        }

        self._ready = False

        self._cards = {}

        self.completed_calls = 0

    async def initialize(self):

        tools = await discover_mcp_tools(
            self.client
        )

        actual = {
            tool.name
            for tool in tools
        }

        expected = set(self._allowed_tools)

        # 등록된 서버 Tool과 로컬 허용 목록 비교
        if (
            actual != expected
            or len(tools) != len(expected)
        ):
            raise MCPToolError(
                "MCP tool definitions do not match"
            )

        for tool in tools:

            expected_schema = self._allowed_tools[
                tool.name
            ]["parameters"]

            actual_schema = tool.input_schema

            expected_fields = expected_schema.get(
                "properties", {}
            )

            actual_fields = actual_schema.get(
                "properties", {}
            )

            if set(expected_fields) != set(actual_fields):
                raise MCPToolError(
                    "MCP tool parameter mismatch"
                )

            if set(
                expected_schema.get("required", [])
            ) != set(
                actual_schema.get("required", [])
            ):
                raise MCPToolError(
                    "MCP required parameter mismatch"
                )

            for name, definition in expected_fields.items():

                if definition.get("type") != (
                    actual_fields[name].get("type")
                ):
                    raise MCPToolError(
                        "MCP parameter type mismatch"
                    )

        self._ready = True

    def list_tools(self):

        if not self._ready:
            raise ToolExecutionError(
                "MCP executor is not initialized"
            )

        # 기존 Gemini/OpenAI Tool Schema 유지
        return deepcopy(self._definitions)

    def validate_arguments(self, name, arguments):

        if name not in self._allowed_tools:
            raise ToolExecutionError(
                "Unsupported MCP tool"
            )

        if isinstance(arguments, str):

            try:
                arguments = json.loads(arguments)

            except ValueError:
                raise ToolExecutionError(
                    "Invalid MCP arguments"
                ) from None

        if not isinstance(arguments, dict):
            raise ToolExecutionError(
                "MCP arguments must be an object"
            )

        schema = self._allowed_tools[
            name
        ]["parameters"]

        properties = schema.get("properties", {})

        allowed = set(properties)

        required = set(
            schema.get("required", [])
        )

        # 필수 인자 및 추가 인자 검증
        if set(arguments) - allowed:
            raise ToolExecutionError(
                "Unexpected MCP arguments"
            )

        if required - set(arguments):
            raise ToolExecutionError(
                "Missing MCP arguments"
            )

        for key, value in arguments.items():

            field_type = properties[key].get("type")

            if (
                field_type == "string"
                and not isinstance(value, str)
            ):
                raise ToolExecutionError(
                    "Invalid MCP argument type"
                )

        return arguments

    async def execute(self, name, arguments):

        if not self._ready:
            raise ToolExecutionError(
                "MCP executor is not initialized"
            )

        arguments = self.validate_arguments(
            name,
            arguments,
        )

        # 최신 추천 실패 시 이전 카드가 남지 않도록 처리
        if name == "get_tomorrow_coaching":
            self._cards.clear()

        result = await execute_mcp_tool(
            self.client,
            name,
            arguments,
        )

        self.completed_calls += 1

        if name == "get_tomorrow_coaching":

            cards = extract_routine_cards(
                name,
                result,
            )

            for card in cards:
                self._cards[card.routine_id] = card

        return result

    def get_cards(self):

        return [
            card.model_copy(deep=True)
            for card in self._cards.values()
        ]
