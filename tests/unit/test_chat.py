from datetime import timedelta
from uuid import uuid4

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.config import get_settings
from app.api import chat as chat_api

from app.agent.orchestrator import (
    AgentOrchestrator,
    AgentResult,
)

from app.agent.session import (
    SessionManager,
    SessionNotFoundError,
    SessionCapacityError,
    SessionBusyError,
    utc_now,
)


CHAT_URL = "/api/v1/chat"
SESSION_URL = "/api/v1/chat/sessions"


@pytest.fixture
def client():

    manager = SessionManager()

    app.dependency_overrides[
        chat_api.get_session_manager
    ] = lambda: manager

    try:
        with TestClient(app) as test_client:
            yield test_client

    finally:
        app.dependency_overrides.pop(
            chat_api.get_session_manager,
            None,
        )


def test_create_session(client):

    response = client.post(
        SESSION_URL
    )

    assert response.status_code == 201

    data = response.json()

    assert data["session_id"]
    assert data["message_count"] == 0


def test_chat_auto_create_session(client):

    response = client.post(
        CHAT_URL,
        json={
            "message": (
                "이번 주 운동 목표를 얼마나 달성했어?"
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["mock_mode"] is True
    assert data["mock_llm"] is True
    assert data["session_id"]
    assert "3회" in data["answer"]

    assert (
        "get_weekly_progress"
        in data["tools_used"]
    )


def test_chat_with_context(client):

    first = client.post(
        CHAT_URL,
        json={
            "message": (
                "이번 주 운동 목표를 얼마나 달성했어?"
            )
        },
    ).json()

    session_id = first["session_id"]

    second = client.post(
        CHAT_URL,
        json={
            "message": "그럼 얼마나 남았어?",
            "session_id": session_id,
        },
    )

    assert second.status_code == 200

    data = second.json()

    assert data["success"] is True
    assert data["session_id"] == session_id
    assert "3회 남았습니다" in data["answer"]

    assert (
        "get_weekly_progress"
        in data["tools_used"]
    )

    history = client.get(
        f"{SESSION_URL}/{session_id}"
    ).json()

    assert history["message_count"] == 4

    assert [
        message["role"]
        for message in history["messages"]
    ] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_session_isolation(client):

    first = client.post(
        CHAT_URL,
        json={
            "message": "내 운동 목표 알려줘"
        },
    ).json()

    second = client.post(
        CHAT_URL,
        json={
            "message": "그럼 얼마나 남았어?"
        },
    ).json()

    assert (
        first["session_id"]
        != second["session_id"]
    )

    assert second["tools_used"] == []

    for result in (first, second):

        history = client.get(
            f"{SESSION_URL}/{result['session_id']}"
        ).json()

        assert history["message_count"] == 2


def test_delete_session(client):

    created = client.post(
        SESSION_URL
    ).json()

    session_id = created["session_id"]

    deleted = client.delete(
        f"{SESSION_URL}/{session_id}"
    )

    assert deleted.status_code == 204
    assert deleted.content == b""

    response = client.get(
        f"{SESSION_URL}/{session_id}"
    )

    assert response.status_code == 404


def test_unknown_session(client):

    session_id = str(uuid4())

    response = client.post(
        CHAT_URL,
        json={
            "message": "운동 추천해 줘",
            "session_id": session_id,
        },
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "message",
    [
        "",
        "   ",
        "가" * 2001,
    ],
)
def test_invalid_message(client, message):

    response = client.post(
        CHAT_URL,
        json={
            "message": message
        },
    )

    assert response.status_code == 422


def test_failed_chat_not_saved(
    client,
    monkeypatch,
):

    class FailingAgent:

        async def run(
            self,
            question,
            history=None,
        ):

            return AgentResult(
                answer="AI 응답 생성 실패",
                success=False,
                error="llm_error",
            )

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        FailingAgent,
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "운동 추천해 줘"
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is False

    history = client.get(
        f"{SESSION_URL}/{data['session_id']}"
    ).json()

    assert history["message_count"] == 0


def test_chat_environment_guard(
    client,
    monkeypatch,
):

    settings = get_settings().model_copy(
        update={"app_env": "production"}
    )

    monkeypatch.setattr(
        chat_api,
        "get_settings",
        lambda: settings,
    )

    response = client.post(
        CHAT_URL,
        json={
            "message": "운동 기록 알려줘"
        },
    )

    assert response.status_code == 403


def test_session_history_limit():

    manager = SessionManager(
        max_messages=4,
        context_messages=2,
    )

    session = manager.create_session()

    for i in range(5):

        manager.append_turn(
            session,
            question=f"Question {i}",
            answer=f"Answer {i}",
        )

    history = manager.get_history(
        session.session_id
    )

    context = manager.get_context(
        session
    )

    assert history.message_count == 4
    assert len(context) == 2

    assert (
        context[-1]["content"]
        == "Answer 4"
    )


def test_expired_session():

    manager = SessionManager(
        ttl_minutes=60
    )

    session = manager.create_session()

    session.updated_at = (
        utc_now()
        - timedelta(minutes=61)
    )

    with pytest.raises(
        SessionNotFoundError
    ):

        manager.get_session(
            session.session_id
        )


def test_session_capacity():

    manager = SessionManager(
        max_sessions=1
    )

    manager.create_session()

    with pytest.raises(
        SessionCapacityError
    ):

        manager.create_session()


@pytest.mark.asyncio
async def test_invalid_agent_history():

    agent = AgentOrchestrator()

    result = await agent.run(
        question="운동 추천해 줘",
        history=[
            {
                "role": "system",
                "content": "Invalid role",
            }
        ],
    )

    assert result.success is False
    assert result.error == "invalid_history"


@pytest.mark.asyncio
async def test_busy_session_cannot_be_deleted():

    manager = SessionManager()

    session = manager.create_session()

    async with manager.use_session(
        session.session_id
    ):

        with pytest.raises(
            SessionBusyError
        ):

            manager.delete_session(
                session.session_id
            )

    manager.delete_session(
        session.session_id
    )

    with pytest.raises(
        SessionNotFoundError
    ):

        manager.get_session(
            session.session_id
        )
