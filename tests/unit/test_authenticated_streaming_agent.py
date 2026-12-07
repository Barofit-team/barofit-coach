import asyncio
import time

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pydantic import SecretStr

from app.agent.authenticated_streaming_agent import (
    AuthenticatedStreamingAgent,
)

from app.agent.orchestrator import AgentResult

from app.security.principal import AuthenticatedPrincipal
from app.security.credentials import BackendCredentials

from app.security.credential_context import (
    bind_backend_credentials,
)

from app.schemas.routine import RoutineCard


QUESTION = "내일 운동 루틴 추천해줘"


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


async def collect_events(agent):

    return [
        (event, payload)
        async for event, payload in agent.stream(
            QUESTION
        )
    ]


@pytest.fixture
def agent():

    instance = AuthenticatedStreamingAgent(
        lambda: None
    )

    instance._agent.run = AsyncMock(
        return_value=AgentResult(
            answer="운동 코칭 테스트 답변" * 20,
            tools_used=["get_tomorrow_coaching"],
            success=True,
            mock_mode=True,
        )
    )

    return instance


@pytest.mark.asyncio
async def test_stream_success(agent):

    with bind_backend_credentials(make_credentials()):

        events = await collect_events(agent)

    assert events[-1][0] == "done"

    assert events[-1][1]["success"] is True

    assert events[-1][1]["mock_mode"] is True


@pytest.mark.asyncio
async def test_stream_delta_matches_final_answer(agent):

    with bind_backend_credentials(make_credentials()):

        events = await collect_events(agent)

    answer = "".join(
        data["text"]
        for event, data in events
        if event == "delta"
    )

    assert answer == events[-1][1]["answer"]


@pytest.mark.asyncio
async def test_stream_status_order(agent):

    with bind_backend_credentials(make_credentials()):

        events = await collect_events(agent)

    stages = [
        payload["stage"]
        for event, payload in events
        if event == "status"
    ]

    assert stages == [
        "connecting",
        "fetching_data",
        "generating",
    ]


@pytest.mark.asyncio
async def test_stream_card_serialization(agent):

    card = RoutineCard(
        routine_id=str(uuid4()),
        name="테스트 상체 루틴",
        category="UPPER_BODY",
        exercises=["푸시업"],
        exercise_count=1,
        estimated_minutes=None,
        estimated_kcal=None,
        is_mock=True,
    )

    agent._agent.run.return_value.recommended_routines = [
        card
    ]

    with bind_backend_credentials(make_credentials()):

        events = await collect_events(agent)

    cards = events[-1][1]["recommended_routines"]

    assert cards == [
        card.model_dump(mode="json")
    ]


@pytest.mark.asyncio
async def test_stream_missing_authentication(agent):

    with bind_backend_credentials(None):

        events = await collect_events(agent)

    assert events == [
        (
            "error",
            {"code": "authentication_failed"},
        )
    ]

    agent._agent.run.assert_not_awaited()


@pytest.mark.asyncio
async def test_stream_backend_failure(agent):

    agent._agent.run.return_value = AgentResult(
        answer="Backend unavailable",
        success=False,
        mock_mode=True,
        error="backend_unavailable",
    )

    with bind_backend_credentials(make_credentials()):

        events = await collect_events(agent)

    assert events[-1] == (
        "error",
        {"code": "backend_unavailable"},
    )

    assert not any(
        event == "done"
        for event, _ in events
    )

    assert not any(
        event == "delta"
        for event, _ in events
    )


@pytest.mark.asyncio
async def test_stream_cancelled(agent):

    agent._agent.run.side_effect = (
        asyncio.CancelledError()
    )

    with bind_backend_credentials(make_credentials()):

        with pytest.raises(asyncio.CancelledError):

            await collect_events(agent)


@pytest.mark.asyncio
async def test_stream_internal_error_sanitized(agent):

    agent._agent.run.side_effect = RuntimeError(
        "private exception"
    )

    with bind_backend_credentials(make_credentials()):

        events = await collect_events(agent)

    assert events[-1] == (
        "error",
        {"code": "internal_error"},
    )

    assert "private exception" not in str(events)


@pytest.mark.asyncio
async def test_stream_rebound_lease_before_backend(agent):

    from contextlib import aclosing

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        async with aclosing(
            agent.stream(QUESTION)
        ) as stream:

            assert (await anext(stream))[0] == "status"

            assert (await anext(stream))[0] == "status"

            # 동일 Credential을 새 Lease에 바인딩
            with bind_backend_credentials(credentials):

                event, payload = await anext(stream)

                assert event == "error"

                assert payload["code"] == (
                    "authentication_failed"
                )

    agent._agent.run.assert_not_awaited()


@pytest.mark.asyncio
async def test_stream_rebound_lease_before_delta(agent):

    from contextlib import aclosing

    credentials = make_credentials()

    with bind_backend_credentials(credentials):

        async with aclosing(
            agent.stream(QUESTION)
        ) as stream:

            # connecting, fetching_data, generating
            for _ in range(3):

                assert (
                    await anext(stream)
                )[0] == "status"

            with bind_backend_credentials(credentials):

                event, payload = await anext(stream)

                assert event == "error"

                assert payload["code"] == (
                    "authentication_failed"
                )
