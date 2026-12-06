import time

from uuid import uuid4
from unittest.mock import AsyncMock

import httpx
import pytest

from pydantic import SecretStr

from app.clients.secure_backend import SecureBackendClient

from app.clients.exceptions import (
    BarofitAuthenticationError,
    BarofitPermissionError,
    BarofitConnectionError,
)

from app.agent.tool_registry import ToolExecutionError

from app.security.principal import AuthenticatedPrincipal
from app.security.credentials import BackendCredentials

from app.security.credential_context import (
    bind_backend_credentials,
)

from app.services.backend_coaching.facade import (
    BackendCoachingFacade,
)

from app.services.backend_coaching.executor import (
    BackendToolExecutor,
)


ORIGIN = "https://gateway.barofit.test"
WEEK = "2026-12-07"


def make_credentials(token="header.payload.signature", expired=False):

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


@pytest.fixture
def credentials():

    return make_credentials()


def make_client(credentials, handler):

    return SecureBackendClient(
        base_url=ORIGIN,
        trusted_origins=[ORIGIN],
        user_id=credentials.user_id,
        transport=httpx.MockTransport(handler),
    )


def unexpected_request(request):

    pytest.fail("Unexpected backend network request")


def profile_payload(credentials):

    return {
        "id": credentials.user_id,
        "role": "USER",
        "isOnboarded": True,
        "profile": {
            "goal": "STRENGTH",
            "experienceLevel": "BEGINNER",
            "weeklyWorkoutDays": 4,
            "discomfortAreas": [],
            "coachingStyle": "FRIENDLY",
        },
    }


@pytest.mark.asyncio
async def test_missing_credentials(credentials):

    async with make_client(
        credentials, unexpected_request
    ) as client:

        with bind_backend_credentials(None):

            with pytest.raises(BarofitAuthenticationError):

                BackendCoachingFacade(client)


@pytest.mark.asyncio
async def test_wrong_owner(credentials):

    other = make_credentials()

    async with make_client(
        credentials, unexpected_request
    ) as client:

        with bind_backend_credentials(other):

            with pytest.raises(BarofitPermissionError):

                BackendCoachingFacade(client)


@pytest.mark.asyncio
async def test_expired_credentials():

    credentials = make_credentials(expired=True)

    async with make_client(
        credentials, unexpected_request
    ) as client:

        with bind_backend_credentials(credentials):

            with pytest.raises(BarofitAuthenticationError):

                BackendCoachingFacade(client)


@pytest.mark.asyncio
async def test_revoked_context(credentials):

    async with make_client(
        credentials, unexpected_request
    ) as client:

        with bind_backend_credentials(credentials):

            facade = BackendCoachingFacade(client)

        with pytest.raises(BarofitAuthenticationError):

            await facade.get_user_profile()


@pytest.mark.asyncio
async def test_owner_changed_after_creation(credentials):

    other = make_credentials()

    async with make_client(
        credentials, unexpected_request
    ) as client:

        with bind_backend_credentials(credentials):

            executor = BackendToolExecutor(
                BackendCoachingFacade(client)
            )

        with bind_backend_credentials(other):

            with pytest.raises(BarofitPermissionError):

                await executor.execute(
                    "get_user_profile", {}
                )


@pytest.mark.asyncio
async def test_registered_tools(credentials):

    async with make_client(
        credentials, unexpected_request
    ) as client:

        with bind_backend_credentials(credentials):

            executor = BackendToolExecutor(
                BackendCoachingFacade(client)
            )

            names = {
                tool["name"]
                for tool in executor.list_tools()
            }

    assert names == {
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


@pytest.mark.asyncio
async def test_profile_tool(credentials):

    def handler(request):

        assert request.method == "GET"

        assert request.url.path == "/api/v1/users/me"

        assert request.headers["Authorization"] == (
            "Bearer header.payload.signature"
        )

        return httpx.Response(
            200,
            json=profile_payload(credentials),
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            executor = BackendToolExecutor(
                BackendCoachingFacade(client)
            )

            result = await executor.execute(
                "get_user_profile", {}
            )

    assert result["profile"]["goal"] == "STRENGTH"

    assert credentials.user_id not in str(result)

    assert "header.payload.signature" not in str(result)


@pytest.mark.parametrize(
    "name,arguments",
    [
        ("unknown_tool", {}),
        ("get_user_profile", {"user_id": "other"}),
        ("get_user_profile", {"access_token": "token"}),
        ("get_user_profile", {"Authorization": "token"}),
        ("get_user_profile", {"base_url": "https://evil.test"}),
        ("get_user_profile", "[]"),
        ("get_user_profile", "invalid-json"),
        (
            "get_weekly_plan",
            '{"week_start":"2026-12-07","week_start":"2026-12-14"}',
        ),
        (
            "get_weekly_plan",
            {"week_start": "2026-12-08"},
        ),
        (
            "get_weekly_plan",
            {"week_start": 20261207},
        ),
        (
            "get_weekly_plan",
            {"week_start": "20261207"},
        ),
        ("get_weekly_plan", {}),
        (
            "get_workout_history",
            {
                "start_date": "2026-12-08",
                "end_date": "2026-12-07",
            },
        ),
        (
            "get_workout_history",
            {
                "start_date": "2026-01-01",
                "end_date": "2026-12-07",
            },
        ),
    ],
)
@pytest.mark.asyncio
async def test_invalid_arguments(
    credentials, name, arguments
):

    async with make_client(
        credentials, unexpected_request
    ) as client:

        with bind_backend_credentials(credentials):

            executor = BackendToolExecutor(
                BackendCoachingFacade(client)
            )

            with pytest.raises(ToolExecutionError):

                await executor.execute(
                    name, arguments
                )


@pytest.mark.asyncio
async def test_weekly_progress_sources(credentials):

    requests = []

    def handler(request):

        path = request.url.path

        requests.append(path)

        if path == "/api/v1/workout-plans/weekly-progress":

            return httpx.Response(
                200,
                json={
                    "weekStart": WEEK,
                    "weeklyGoal": 4,
                    "completedCount": 3,
                    "goalProgress": 3,
                    "completedDates": [
                        "2026-12-07",
                        "2026-12-08",
                        "2026-12-09",
                    ],
                    "streakWeeks": 2,
                },
            )

        if path == "/api/v1/workout-sessions/weekly-progress":

            return httpx.Response(
                200,
                json={
                    "weekStart": WEEK,
                    "completedDates": [
                        "2026-12-07",
                        "2026-12-08",
                        "2026-12-09",
                    ],
                },
            )

        if path == "/api/v1/statistics/summary":

            return httpx.Response(
                200,
                json={
                    "sessionCount": 5,
                    "totalDurationSeconds": 1800,
                    "totalReps": 100,
                },
            )

        pytest.fail("Unexpected endpoint")

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            executor = BackendToolExecutor(
                BackendCoachingFacade(client)
            )

            result = await executor.execute(
                "get_weekly_progress",
                {"week_start": WEEK},
            )

    assert len(requests) == 3

    assert result["goalProgress"]["achievementRate"] == 75.0

    assert result["workoutProgress"]["completedDays"] == 3

    assert result["analytics"]["sessionCount"] == 5

    assert result["completedDatesConsistent"] is True


@pytest.mark.asyncio
async def test_inconsistent_completed_dates(credentials):

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, unexpected_request
        ) as client:

            facade = BackendCoachingFacade(client)

            facade._routine.get_weekly_goal_progress = AsyncMock(
                return_value={
                    "completedDates": ["2026-12-07"],
                    "completedCount": 1,
                }
            )

            facade._workout.get_weekly_progress = AsyncMock(
                return_value={
                    "completedDates": ["2026-12-08"],
                    "completedDays": 1,
                }
            )

            facade._analytics.get_statistics_summary = AsyncMock(
                return_value={"sessionCount": 2}
            )

            result = await facade.get_weekly_progress(WEEK)

    assert result["completedDatesConsistent"] is False

    assert result["goalProgress"]["completedDates"] == [
        "2026-12-07"
    ]

    assert result["workoutProgress"]["completedDates"] == [
        "2026-12-08"
    ]


@pytest.mark.asyncio
async def test_unverified_report_session(credentials):

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, unexpected_request
        ) as client:

            facade = BackendCoachingFacade(client)

            facade._workout.get_workout_history = AsyncMock(
                return_value=[]
            )

            facade._report.get_session_result = AsyncMock()

            with pytest.raises(BarofitPermissionError):

                await facade.get_verified_session_result(
                    str(uuid4()),
                    WEEK,
                    WEEK,
                )

            facade._report.get_session_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_verified_report_session(credentials):

    sid = str(uuid4())

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, unexpected_request
        ) as client:

            facade = BackendCoachingFacade(client)

            facade._workout.get_workout_history = AsyncMock(
                return_value=[{"sessionId": sid}]
            )

            facade._report.get_session_result = AsyncMock(
                return_value={
                    "sessionId": sid,
                    "routineScore": 80.0,
                }
            )

            result = await facade.get_verified_session_result(
                sid,
                WEEK,
                WEEK,
            )

            facade._report.get_session_result.assert_awaited_once_with(
                sid
            )

    assert result["routineScore"] == 80.0


@pytest.mark.asyncio
async def test_backend_failure_no_fallback(credentials):

    def handler(request):

        raise httpx.ConnectError(
            "Backend unavailable",
            request=request,
        )

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, handler
        ) as client:

            executor = BackendToolExecutor(
                BackendCoachingFacade(client)
            )

            with pytest.raises(BarofitConnectionError):

                await executor.execute(
                    "get_user_profile", {}
                )


@pytest.mark.asyncio
async def test_concurrent_user_isolation():

    import asyncio

    credentials_a = make_credentials(
        "user-a.payload.signature"
    )

    credentials_b = make_credentials(
        "user-b.payload.signature"
    )

    requests = []

    def handler(request):

        token = request.headers["Authorization"]

        requests.append(token)

        if token == "Bearer user-a.payload.signature":

            payload = profile_payload(credentials_a)

            payload["profile"]["goal"] = "STRENGTH"

        elif token == "Bearer user-b.payload.signature":

            payload = profile_payload(credentials_b)

            payload["profile"]["goal"] = "ENDURANCE"

        else:

            pytest.fail("Unexpected user credential")

        return httpx.Response(200, json=payload)

    async def execute(credentials):

        with bind_backend_credentials(credentials):

            async with make_client(
                credentials, handler
            ) as client:

                executor = BackendToolExecutor(
                    BackendCoachingFacade(client)
                )

                # 두 요청의 인증 컨텍스트 교차 실행
                await asyncio.sleep(0)

                return await executor.execute(
                    "get_user_profile", {}
                )

    result_a, result_b = await asyncio.gather(
        execute(credentials_a),
        execute(credentials_b),
    )

    assert result_a["profile"]["goal"] == "STRENGTH"

    assert result_b["profile"]["goal"] == "ENDURANCE"

    assert set(requests) == {
        "Bearer user-a.payload.signature",
        "Bearer user-b.payload.signature",
    }


@pytest.mark.parametrize(
    "name,method",
    [
        (
            "get_tomorrow_coaching",
            "recommend_tomorrow",
        ),
        (
            "get_posture_coaching",
            "analyze_posture",
        ),
        (
            "get_weekly_coaching",
            "recommend_weekly",
        ),
    ],
)
@pytest.mark.asyncio
async def test_coaching_tool_dispatch(
    credentials,
    monkeypatch,
    name,
    method,
):

    from app.services.backend_coaching import executor as module

    handler = AsyncMock(
        return_value={
            "answer": "테스트 코칭 결과",
        }
    )

    monkeypatch.setattr(module, method, handler)

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, unexpected_request
        ) as client:

            facade = BackendCoachingFacade(client)

            executor = BackendToolExecutor(facade)

            result = await executor.execute(
                name, {}
            )

            handler.assert_awaited_once_with(
                facade
            )

    assert result["answer"] == "테스트 코칭 결과"


@pytest.mark.parametrize(
    "name",
    [
        "get_tomorrow_coaching",
        "get_posture_coaching",
        "get_weekly_coaching",
    ],
)
@pytest.mark.asyncio
async def test_coaching_rejects_identity_arguments(
    credentials,
    name,
):

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, unexpected_request
        ) as client:

            executor = BackendToolExecutor(
                BackendCoachingFacade(client)
            )

            with pytest.raises(ToolExecutionError):

                await executor.execute(
                    name,
                    {"user_id": str(uuid4())},
                )


@pytest.mark.asyncio
async def test_posture_report_limit(credentials):

    history = [
        {
            "sessionId": str(uuid4()),
            "routineId": str(uuid4()),
            "status": "COMPLETED",
            "performedSets": 1,
            "workoutDate": WEEK,
        }
        for _ in range(5)
    ]

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, unexpected_request
        ) as client:

            facade = BackendCoachingFacade(client)

            facade._workout.get_workout_history = AsyncMock(
                return_value=history
            )

            async def report(session_id):

                session = next(
                    item for item in history
                    if item["sessionId"] == session_id
                )

                return {
                    "sessionId": session_id,
                    "routineId": session["routineId"],
                    "status": session["status"],
                }

            facade._report.get_session_result = AsyncMock(
                side_effect=report
            )

            result = await facade.get_recent_posture_reports(
                WEEK,
                WEEK,
                max_sessions=3,
            )

            assert result["selectedSessions"] == 3

            assert result["availableReports"] == 3

            facade._workout.get_workout_history.assert_awaited_once()

            assert (
                facade._report.get_session_result.await_count
                == 3
            )


@pytest.mark.asyncio
async def test_posture_report_not_found(credentials):

    from app.clients.exceptions import BarofitNotFoundError

    history = [{
        "sessionId": str(uuid4()),
        "routineId": str(uuid4()),
        "status": "COMPLETED",
        "performedSets": 1,
        "workoutDate": WEEK,
    }]

    with bind_backend_credentials(credentials):

        async with make_client(
            credentials, unexpected_request
        ) as client:

            facade = BackendCoachingFacade(client)

            facade._workout.get_workout_history = AsyncMock(
                return_value=history
            )

            facade._report.get_session_result = AsyncMock(
                side_effect=BarofitNotFoundError(
                    "Report unavailable"
                )
            )

            result = await facade.get_recent_posture_reports(
                WEEK, WEEK
            )

    assert result["missingReports"] == 1
    assert result["availableReports"] == 0
