import asyncio

import pytest

from mcp import Client
from mcp.server import MCPServer


def create_probe_server():

    server = MCPServer(
        name="barofit-protocol-probe",
        debug=False,
    )

    @server.tool()
    async def protocol_probe(value: str) -> dict:
        """로컬 MCP 통신 검증용 Tool."""

        return {
            "value": value,
            "protocolProbe": True,
        }

    return server


@pytest.mark.asyncio
async def test_mcp_tool_discovery():

    server = create_probe_server()

    async with asyncio.timeout(10):

        async with Client(
            server,
            raise_exceptions=True,
            read_timeout_seconds=5,
        ) as client:

            result = await client.list_tools()

            # MCP 반환 객체에서 실제 Tool 목록 추출
            tools = result.tools

            names = {
                tool.name for tool in tools
            }

            assert "protocol_probe" in names


@pytest.mark.asyncio
async def test_mcp_tool_call():

    server = create_probe_server()

    async with asyncio.timeout(10):

        async with Client(
            server,
            raise_exceptions=True,
            read_timeout_seconds=5,
        ) as client:

            result = await client.call_tool(
                "protocol_probe",
                {"value": "barofit-test"},
            )

            assert result.is_error is False
            assert "barofit-test" in str(result)


@pytest.mark.asyncio
async def test_mcp_unknown_tool_rejected():

    server = create_probe_server()

    async with asyncio.timeout(10):

        async with Client(
            server,
            raise_exceptions=True,
            read_timeout_seconds=5,
        ) as client:

            # MCP 오류 응답을 직접 검증
            result = await client.call_tool(
                "unknown_tool",
                {},
            )

            assert result.is_error is True


@pytest.mark.asyncio
async def test_mcp_separate_server_instances():

    first = create_probe_server()
    second = create_probe_server()

    assert first is not second

    async with asyncio.timeout(10):

        async with Client(first) as client_a:

            result_a = await client_a.call_tool(
                "protocol_probe",
                {"value": "request-a"},
            )

        async with Client(second) as client_b:

            result_b = await client_b.call_tool(
                "protocol_probe",
                {"value": "request-b"},
            )

    assert "request-a" in str(result_a)
    assert "request-b" in str(result_b)
    assert "request-b" not in str(result_a)
    assert "request-a" not in str(result_b)
