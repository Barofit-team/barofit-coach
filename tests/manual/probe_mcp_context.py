import asyncio

from contextvars import ContextVar

from mcp import Client
from mcp.server import MCPServer


request_context = ContextVar(
    "mcp_probe_context",
    default=None,
)


def create_server():

    server = MCPServer(
        name="barofit-context-probe",
        debug=False,
    )

    @server.tool()
    async def context_probe() -> dict:
        """MCP 내부 Task의 Context 전달 확인."""

        return {
            "context": request_context.get(),
        }

    return server


async def run_probe(label, server, barrier):

    token = request_context.set(label)

    try:

        async with Client(
            server,
            raise_exceptions=True,
            read_timeout_seconds=5,
        ) as client:

            await barrier.wait()

            result = await client.call_tool(
                "context_probe",
                {},
            )

            print(label, "=>", result)

            return result

    finally:

        request_context.reset(token)


async def main():

    print("=== Separate MCP Server Context Probe ===")

    barrier = asyncio.Barrier(2)

    results = await asyncio.wait_for(
        asyncio.gather(
            run_probe(
                "context-a",
                create_server(),
                barrier,
            ),
            run_probe(
                "context-b",
                create_server(),
                barrier,
            ),
        ),
        timeout=20,
    )

    isolated = (
        "context-a" in str(results[0])
        and "context-b" not in str(results[0])
        and "context-b" in str(results[1])
        and "context-a" not in str(results[1])
    )

    print(
        "Context Isolation:",
        "OBSERVED" if isolated else "NOT OBSERVED",
    )

    print("\n=== Unbound Context Probe ===")

    async with Client(
        create_server(),
        raise_exceptions=True,
        read_timeout_seconds=5,
    ) as client:

        result = await client.call_tool(
            "context_probe",
            {},
        )

        print("Unbound Context:", result)

    print(
        "\nSTEP 30-I-5 Context Probe: COMPLETED"
    )


if __name__ == "__main__":

    asyncio.run(main())
