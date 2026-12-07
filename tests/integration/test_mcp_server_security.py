import pytest

from mcp import Client

from app.services.backend_coaching.facade import (
    BackendCoachingFacade,
)

from app.services.backend_coaching.executor import (
    BackendToolExecutor,
)

from app.security.credential_context import (
    bind_backend_credentials,
)

from services.mcp.auth_boundary import (
    MCPAuthBoundary,
)

from services.mcp.authenticated_server import (
    create_authenticated_server,
)

from services.mcp.authenticated_client import (
    decode_mcp_result,
    open_authenticated_mcp,
)

from app.clients.exceptions import (
    BarofitPermissionError,
)

from tests.integration.test_authenticated_backend_mcp import (
    make_credentials,
    make_backend,
)


@pytest.mark.parametrize(
    "name,arguments",
    [
        (
            "get_user_profile",
            {"user_id": "other-user"},
        ),
        (
            "get_user_profile",
            {"access_token": "untrusted-token"},
        ),
        (
            "get_user_profile",
            {"base_url": "https://invalid.test"},
        ),
        (
            "get_weekly_plan",
            {
                "week_start": "2026-12-07",
                "user_id": "other-user",
            },
        ),
        (
            "get_weekly_plan",
            {"week_start": 20261207},
        ),
        (
            "get_weekly_plan",
            {},
        ),
    ],
)
@pytest.mark.asyncio
async def test_direct_mcp_invalid_arguments(
    name,
    arguments,
):

    credentials = make_credentials()

    requests = []

    def handler(request):

        requests.append(request.url.path)

        pytest.fail(
            "Invalid tool input reached backend"
        )

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, handler
        ) as backend:

            boundary = MCPAuthBoundary()

            executor = BackendToolExecutor(
                BackendCoachingFacade(backend)
            )

            server = create_authenticated_server(
                executor,
                boundary,
            )

            try:

                # 기존 Wrapper를 우회하여 Server 직접 호출
                async with Client(
                    server,
                    raise_exceptions=False,
                    read_timeout_seconds=5,
                ) as client:

                    result = await client.call_tool(
                        name,
                        arguments,
                    )

                    assert result.is_error is True

            finally:

                boundary.close()

    assert requests == []


@pytest.mark.asyncio
async def test_same_credential_mcp_reuse_blocked():

    credentials = make_credentials()

    def handler(request):

        pytest.fail(
            "Wrong credential lease reached backend"
        )

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials, handler
        ) as backend:

            async with open_authenticated_mcp(backend) as mcp:

                with bind_backend_credentials(credentials):

                    with pytest.raises(BarofitPermissionError):

                        await mcp.execute(
                            "get_user_profile",
                            {},
                        )


@pytest.mark.parametrize(
    "name,valid_arguments",
    [
        ("get_user_profile", {}),
        ("get_exercise_catalog", {}),
        ("get_recommended_routines", {}),
        (
            "get_weekly_plan",
            {"week_start": "2026-12-07"},
        ),
        (
            "get_workout_history",
            {
                "start_date": "2026-12-01",
                "end_date": "2026-12-07",
            },
        ),
        (
            "get_weekly_progress",
            {"week_start": "2026-12-07"},
        ),
        ("get_tomorrow_coaching", {}),
        ("get_posture_coaching", {}),
        ("get_weekly_coaching", {}),
    ],
)
@pytest.mark.asyncio
async def test_all_tools_reject_extra_arguments(
    name,
    valid_arguments,
):

    credentials = make_credentials()

    requests = []

    def handler(request):

        requests.append(request.url.path)

        pytest.fail(
            "Unexpected backend request"
        )

    # 정상 Argument에 허용되지 않은 필드 추가
    arguments = {
        **valid_arguments,
        "user_id": "untrusted-user",
    }

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials,
            handler,
        ) as backend:

            boundary = MCPAuthBoundary()

            executor = BackendToolExecutor(
                BackendCoachingFacade(backend)
            )

            server = create_authenticated_server(
                executor,
                boundary,
            )

            try:

                async with Client(
                    server,
                    raise_exceptions=False,
                    read_timeout_seconds=5,
                ) as client:

                    result = await client.call_tool(
                        name,
                        arguments,
                    )

                    assert result.is_error is True

                    assert (
                        "untrusted-user"
                        not in str(result)
                    )

            finally:

                boundary.close()

    assert requests == []


@pytest.mark.asyncio
async def test_direct_valid_tool_still_works():

    import httpx

    credentials = make_credentials()

    requests = []

    def handler(request):

        requests.append(request.url.path)

        assert request.method == "GET"

        assert request.url.path == (
            "/api/v1/users/me"
        )

        return httpx.Response(
            200,
            json={
                "id": credentials.user_id,
                "role": "USER",
                "isOnboarded": False,
                "profile": None,
            },
        )

    with bind_backend_credentials(credentials):

        async with make_backend(
            credentials,
            handler,
        ) as backend:

            boundary = MCPAuthBoundary()

            executor = BackendToolExecutor(
                BackendCoachingFacade(backend)
            )

            server = create_authenticated_server(
                executor,
                boundary,
            )

            try:

                async with Client(
                    server,
                    raise_exceptions=False,
                    read_timeout_seconds=5,
                ) as client:

                    result = await client.call_tool(
                        "get_user_profile",
                        {},
                    )

                    assert result.is_error is False

                    data = decode_mcp_result(result)

                    assert data["isOnboarded"] is False

            finally:

                boundary.close()

    assert requests == ["/api/v1/users/me"]
