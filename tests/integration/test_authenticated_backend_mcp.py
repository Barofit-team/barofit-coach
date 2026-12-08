import asyncio
import time

from uuid import uuid4

import httpx
import pytest

from pydantic import SecretStr

from app.agent.tool_registry import ToolExecutionError

from app.clients.secure_backend import SecureBackendClient

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitConnectionError,
)

from app.security.principal import AuthenticatedPrincipal
from app.security.credentials import BackendCredentials

from app.security.credential_context import (
    bind_backend_credentials,
)

from services.mcp.authenticated_client import (
    open_authenticated_mcp,
)


ORIGIN = "https://gateway.barofit.test"

EXPECTED_TOOLS = {
    "get_user_profile",
    "get_exercise_catalog",
    "get_recommended_routines",
    "get_weekly_plan",
    "get_workout_history",
    "get_weekly_progress",
    "get_tomorrow_coaching",
    "get_posture_coaching",
    "get_weekly_coaching",
}


def make_credentials(
    token="header.payload.signature",
    expired=False,
):

    now = int(time.time())

    return BackendCredentials(
        principal=AuthenticatedPrincipal(
            user_id=uuid4(),
            role="USER",
            token_id=uuid4(),
            issued_at=now - 900 if expired else now,
            expires_at=now - 1 if expired else now + 900,
        ),
        access_token=SecretStr(token),
    )


def make_backend(credentials, handler):

    return SecureBackendClient(
        base_url=ORIGIN,
        trusted_origins=[ORIGIN],
        user_id=credentials.user_id,
        transport=httpx.MockTransport(handler),
    )


def make_profile(credentials, goal="STRENGTH"):

    return {
        "id": credentials.user_id,
        "role": "USER",
        "isOnboarded": True,
        "profile": {
            "goal": goal,
            "experienceLevel": "BEGINNER",
            "weeklyWorkoutDays": 4,
            "discomfortAreas": [],
            "coachingStyle": "FRIENDLY",
        },
    }


def unexpected_request(request):

    pytest.fail("Unexpected backend request")


@pytest.mark.asyncio
async def test_authenticated_tool_discovery():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, unexpected_request
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                tools = await mcp.list_tools()

    names = {
        item["name"] for item in tools
    }

    assert names == EXPECTED_TOOLS

    assert len(tools) == 9


@pytest.mark.asyncio
async def test_no_credentials():

    credentials = make_credentials()

    async with make_backend(
        credentials, unexpected_request
    ) as backend:

        with bind_backend_credentials(None):

            with pytest.raises(BarofitAuthenticationError):

                async with open_authenticated_mcp(backend):
                    pytest.fail("Unauthorized MCP opened")


@pytest.mark.asyncio
async def test_expired_credentials():

    credentials = make_credentials(expired=True)

    async with make_backend(
        credentials, unexpected_request
    ) as backend:

        with bind_backend_credentials(credentials):

            with pytest.raises(BarofitAuthenticationError):

                async with open_authenticated_mcp(backend):
                    pytest.fail("Expired MCP opened")


@pytest.mark.asyncio
async def test_authenticated_profile():

    credentials = make_credentials()

    def handler(request):

        assert request.method == "GET"

        assert request.url.path == "/api/v1/users/me"

        assert request.headers["Authorization"] == (
            "Bearer header.payload.signature"
        )

        return httpx.Response(
            200,
            json=make_profile(credentials),
        )

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, handler
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                result = await mcp.execute(
                    "get_user_profile", {}
                )

    assert result["profile"]["goal"] == "STRENGTH"

    assert credentials.user_id not in str(result)

    assert "header.payload.signature" not in str(result)


@pytest.mark.asyncio
async def test_public_catalog_without_token():

    credentials = make_credentials()

    def handler(request):

        assert request.url.path == "/api/v1/exercises"

        assert "Authorization" not in request.headers

        return httpx.Response(200, json=[])

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, handler
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                result = await mcp.execute(
                    "get_exercise_catalog", {}
                )

    assert result == []


@pytest.mark.asyncio
async def test_weekly_plan_arguments():

    credentials = make_credentials()

    def handler(request):

        assert request.url.path == "/api/v1/workout-plans"

        assert request.url.params["weekStart"] == (
            "2026-12-07"
        )

        # 실제 Adapter 응답 검증을 위한 7일 데이터
        return httpx.Response(
            200,
            json={
                "weekStart": "2026-12-07",
                "days": [
                    {
                        "date": f"2026-12-{day:02d}",
                        "planId": None,
                        "routine": None,
                        "steps": [],
                        "estimatedMinutes": None,
                        "estimatedKcal": None,
                    }
                    for day in range(7, 14)
                ],
            },
        )

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, handler
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                result = await mcp.execute(
                    "get_weekly_plan",
                    {"week_start": "2026-12-07"},
                )

    assert len(result["days"]) == 7

    assert result["plannedDays"] == 0


@pytest.mark.parametrize(
    "name,arguments",
    [
        ("unknown_tool", {}),
        ("get_user_profile", {"user_id": "other"}),
        ("get_user_profile", {"access_token": "secret"}),
        ("get_user_profile", {"base_url": "https://evil.test"}),
        ("get_weekly_plan", {"week_start": "2026-12-08"}),
        ("get_weekly_plan", {}),
    ],
)
@pytest.mark.asyncio
async def test_invalid_arguments(name, arguments):

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, unexpected_request
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                with pytest.raises(ToolExecutionError):

                    await mcp.execute(
                        name, arguments
                    )


@pytest.mark.asyncio
async def test_other_user_client_reuse_blocked():

    first = make_credentials()
    second = make_credentials()

    with bind_backend_credentials(first):

        async with make_backend(
            first, unexpected_request
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                with bind_backend_credentials(second):

                    with pytest.raises(BarofitPermissionError):

                        await mcp.execute(
                            "get_user_profile", {}
                        )


@pytest.mark.asyncio
async def test_closed_client_not_reused():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, unexpected_request
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                pass

            with pytest.raises(BarofitAuthenticationError):

                await mcp.execute(
                    "get_user_profile", {}
                )


@pytest.mark.asyncio
async def test_unbound_context_blocked():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, unexpected_request
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                with bind_backend_credentials(None):

                    with pytest.raises(BarofitAuthenticationError):

                        await mcp.execute(
                            "get_user_profile", {}
                        )


@pytest.mark.asyncio
async def test_backend_failure_no_mock_fallback():

    credentials = make_credentials()

    def handler(request):

        raise httpx.ConnectError(
            "untrusted backend exception",
            request=request,
        )

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, handler
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                with pytest.raises(
                    BarofitConnectionError
                ) as captured:

                    await mcp.execute(
                        "get_user_profile", {}
                    )

                assert (
                    "untrusted backend exception"
                    not in str(captured.value)
                )


@pytest.mark.asyncio
async def test_concurrent_user_isolation():

    first = make_credentials(
        "user-a.payload.signature"
    )

    second = make_credentials(
        "user-b.payload.signature"
    )

    barrier = asyncio.Barrier(2)

    observed = []

    async def run(credentials, token, goal):

        async def handler(request):

            assert request.headers["Authorization"] == (
                f"Bearer {token}"
            )

            observed.append(token)

            # 실제 Backend 요청 처리 구간에서 교차 실행
            await barrier.wait()

            return httpx.Response(
                200,
                json=make_profile(
                    credentials,
                    goal,
                ),
            )

        with bind_backend_credentials(credentials):

            async with make_backend(
                credentials, handler
            ) as backend:

                async with open_authenticated_mcp(backend) as mcp:

                    return await mcp.execute(
                        "get_user_profile",
                        {},
                    )

    result_a, result_b = await asyncio.wait_for(
        asyncio.gather(
            run(
                first,
                "user-a.payload.signature",
                "STRENGTH",
            ),
            run(
                second,
                "user-b.payload.signature",
                "ENDURANCE",
            ),
        ),
        timeout=15,
    )

    assert result_a["profile"]["goal"] == "STRENGTH"

    assert result_b["profile"]["goal"] == "ENDURANCE"

    assert set(observed) == {
        "user-a.payload.signature",
        "user-b.payload.signature",
    }


@pytest.mark.asyncio
async def test_tool_schema_no_authentication_parameters():

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, unexpected_request
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                tools = await mcp.list_tools()

    expected_arguments = {
        "get_user_profile": set(),
        "get_exercise_catalog": set(),
        "get_recommended_routines": set(),
        "get_weekly_plan": {"week_start"},
        "get_workout_history": {
            "start_date",
            "end_date",
        },
        "get_weekly_progress": {"week_start"},
        "get_tomorrow_coaching": set(),
        "get_posture_coaching": set(),
        "get_weekly_coaching": set(),
    }

    for tool in tools:

        schema = tool["inputSchema"]

        properties = set(
            schema.get("properties", {})
        )

        assert properties == expected_arguments[
            tool["name"]
        ]

        assert set(
            schema.get("required", [])
        ) == properties
