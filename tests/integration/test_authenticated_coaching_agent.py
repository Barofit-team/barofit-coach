import asyncio
import time

from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest

from pydantic import SecretStr

from app.agent.authenticated_agent import (
    AuthenticatedCoachingAgent,
    MOCK_NOTICE,
)

from app.clients.secure_backend import (
    SecureBackendClient,
)

from app.security.credentials import BackendCredentials

from app.security.principal import AuthenticatedPrincipal

from app.security.credential_context import (
    bind_backend_credentials,
)


ORIGIN = "https://gateway.barofit.test"

TOMORROW = "내일 운동 루틴 추천해줘"
POSTURE = "내가 어려워하는 운동 개선점 알려줘"
WEEKLY = "이번 주 운동 계획 어떻게 해볼까"


def make_credentials():

    now = int(time.time())

    return BackendCredentials(
        principal=AuthenticatedPrincipal(
            user_id=uuid4(),
            role="USER",
            token_id=uuid4(),
            issued_at=now,
            expires_at=now + 900,
        ),
        access_token=SecretStr(
            "header.payload.signature"
        ),
    )


def make_factory(credentials, handler):

    @asynccontextmanager
    async def factory():

        async with SecureBackendClient(
            base_url=ORIGIN,
            trusted_origins=[ORIGIN],
            user_id=credentials.user_id,
            transport=httpx.MockTransport(handler),
        ) as backend:

            yield backend

    return factory


def not_onboarded(credentials):

    return {
        "id": credentials.user_id,
        "role": "USER",
        "isOnboarded": False,
        "profile": None,
    }


def unexpected_request(request):

    pytest.fail("Unexpected backend request")


@pytest.mark.asyncio
async def test_unsupported_question():

    credentials = make_credentials()

    agent = AuthenticatedCoachingAgent(
        make_factory(
            credentials,
            unexpected_request,
        )
    )

    result = await agent.run("지원하지 않는 질문")

    assert result.success is False

    assert result.error == "unsupported_question"


@pytest.mark.asyncio
async def test_missing_credentials():

    credentials = make_credentials()

    agent = AuthenticatedCoachingAgent(
        make_factory(
            credentials,
            unexpected_request,
        )
    )

    with bind_backend_credentials(None):

        result = await agent.run(TOMORROW)

    assert result.success is False

    assert result.error == "authentication_failed"


@pytest.mark.parametrize(
    "question,tool",
    [
        (
            TOMORROW,
            "get_tomorrow_coaching",
        ),
        (
            WEEKLY,
            "get_weekly_coaching",
        ),
    ],
)
@pytest.mark.asyncio
async def test_not_onboarded_coaching(
    question,
    tool,
):

    credentials = make_credentials()

    requests = []

    def handler(request):

        requests.append(request.url.path)

        assert request.url.path == (
            "/api/v1/users/me"
        )

        assert request.headers["Authorization"] == (
            "Bearer header.payload.signature"
        )

        return httpx.Response(
            200,
            json=not_onboarded(credentials),
        )

    agent = AuthenticatedCoachingAgent(
        make_factory(credentials, handler)
    )

    with bind_backend_credentials(credentials):

        result = await agent.run(question)

    assert result.success is True

    assert result.tools_used == [tool]

    assert result.mock_mode is True

    assert MOCK_NOTICE in result.answer

    assert "프로필" in result.answer

    assert requests == ["/api/v1/users/me"]


@pytest.mark.asyncio
async def test_posture_without_history():

    credentials = make_credentials()

    def handler(request):

        # 운동 기록이 없는 신규 사용자의 온보딩 정보
        if request.url.path == "/api/v1/users/me":

            assert request.method == "GET"

            return httpx.Response(
                200,
                json={
                    "id": credentials.user_id,
                    "role": "USER",
                    "isOnboarded": True,
                    "profile": {
                        "goal": "HABIT",
                        "experienceLevel": "NOVICE",
                        "weeklyWorkoutDays": 3,
                        "discomfortAreas": [],
                        "coachingStyle": "FRIENDLY",
                    },
                },
            )

        assert request.url.path == (
            "/api/v1/workout-sessions/history"
        )

        return httpx.Response(
            200,
            json=[],
        )

    agent = AuthenticatedCoachingAgent(
        make_factory(credentials, handler)
    )

    with bind_backend_credentials(credentials):

        result = await agent.run(POSTURE)

    assert result.success is True

    assert result.tools_used == [
        "get_posture_coaching"
    ]

    assert "판단할 수 없어요" in result.answer

    assert result.recommended_routines == []


@pytest.mark.asyncio
async def test_backend_failure():

    credentials = make_credentials()

    def handler(request):

        raise httpx.ConnectError(
            "private backend exception",
            request=request,
        )

    agent = AuthenticatedCoachingAgent(
        make_factory(credentials, handler)
    )

    with bind_backend_credentials(credentials):

        result = await agent.run(TOMORROW)

    assert result.success is False

    assert result.error == "backend_unavailable"

    assert "private backend exception" not in result.answer


@pytest.mark.asyncio
async def test_agent_resource_cleanup():

    credentials = make_credentials()

    state = {
        "opened": 0,
        "closed": 0,
    }

    def handler(request):

        return httpx.Response(
            200,
            json=not_onboarded(credentials),
        )

    original = make_factory(
        credentials,
        handler,
    )

    @asynccontextmanager
    async def factory():

        state["opened"] += 1

        try:

            async with original() as backend:

                yield backend

        finally:

            state["closed"] += 1

    agent = AuthenticatedCoachingAgent(factory)

    with bind_backend_credentials(credentials):

        result = await agent.run(TOMORROW)

    assert result.success is True

    assert state == {
        "opened": 1,
        "closed": 1,
    }


@pytest.mark.asyncio
async def test_cancelled_agent_cleanup():

    credentials = make_credentials()

    started = asyncio.Event()
    released = asyncio.Event()

    async def handler(request):

        started.set()

        await asyncio.sleep(60)

        pytest.fail("Cancelled request continued")

    original = make_factory(
        credentials,
        handler,
    )

    @asynccontextmanager
    async def factory():

        try:

            async with original() as backend:

                yield backend

        finally:

            released.set()

    agent = AuthenticatedCoachingAgent(factory)

    with bind_backend_credentials(credentials):

        task = asyncio.create_task(
            agent.run(TOMORROW)
        )

        try:

            await asyncio.wait_for(
                started.wait(),
                timeout=10,
            )

        finally:

            task.cancel()

            with pytest.raises(asyncio.CancelledError):

                await asyncio.wait_for(
                    task,
                    timeout=10,
                )

    assert released.is_set()
