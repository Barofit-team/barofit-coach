import json

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.config import get_settings
from app.agent.session import SessionManager
from app.api import chat as chat_api


@pytest.fixture
def client(monkeypatch):

    # MCP 테스트 환경 설정
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("USE_MOCK_API", "true")
    monkeypatch.setenv("USE_MOCK_LLM", "true")
    monkeypatch.setenv("USE_MCP_TOOLS", "true")

    get_settings.cache_clear()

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

        get_settings.cache_clear()


def parse_events(response):

    # SSE 이벤트를 JSON 데이터로 변환
    events = []

    for block in response.text.strip().split("\n\n"):

        lines = block.splitlines()

        event = lines[0].removeprefix("event: ")

        payload = json.loads(
            lines[1].removeprefix("data: ")
        )

        events.append((event, payload))

    return events


def test_streaming_media_type(client):

    response = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "내일 운동 루틴 추천해줘",
        },
    )

    assert response.status_code == 200

    assert response.headers[
        "content-type"
    ].startswith("text/event-stream")


@pytest.mark.parametrize(
    "question,expected_tool",
    [
        (
            "내일 운동 루틴 추천해줘",
            "get_tomorrow_coaching",
        ),
        (
            "내가 어려워하는 운동 개선점 알려줘",
            "get_posture_coaching",
        ),
        (
            "이번 주 운동 계획 어떻게 해볼까?",
            "get_weekly_coaching",
        ),
    ],
)
def test_streaming_questions(
    client,
    question,
    expected_tool,
):

    response = client.post(
        "/api/v1/chat/stream",
        json={"message": question},
    )

    assert response.status_code == 200

    events = parse_events(response)

    assert events[0][0] == "start"
    assert events[-1][0] == "done"

    assert not any(
        name == "error"
        for name, _ in events
    )

    final = events[-1][1]

    assert final["success"] is True
    assert final["tools_used"] == [expected_tool]

    answer = "".join(
        data["text"]
        for name, data in events
        if name == "delta"
    )

    assert answer == final["answer"]

    if expected_tool == "get_tomorrow_coaching":

        assert len(final["recommended_routines"]) == 2

        assert any(
            name == "routine_cards"
            for name, _ in events
        )

    else:
        assert final["recommended_routines"] == []


def test_streaming_history(client):

    response = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "내일 운동 루틴 추천해줘",
        },
    )

    events = parse_events(response)

    final = events[-1][1]

    session_id = final["session_id"]

    history = client.get(
        f"/api/v1/chat/sessions/{session_id}"
    )

    assert history.status_code == 200

    messages = history.json()["messages"]

    assert len(messages) == 2

    assert messages[1]["content"] == final["answer"]

    assert (
        messages[1]["recommended_routines"]
        == final["recommended_routines"]
    )


def test_unsupported_question_not_saved(client):

    response = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "안녕하세요",
        },
    )

    events = parse_events(response)

    assert events[-1][0] == "error"

    session_id = events[0][1]["session_id"]

    history = client.get(
        f"/api/v1/chat/sessions/{session_id}"
    )

    assert history.status_code == 200
    assert history.json()["messages"] == []


def test_invalid_session(client):

    response = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "내일 운동 루틴 추천해줘",
            "session_id":
                "00000000-0000-4000-8000-000000000001",
        },
    )

    assert response.status_code == 404


def test_streaming_then_rest(client):

    response = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "내일 운동 루틴 추천해줘",
        },
    )

    final = parse_events(response)[-1][1]

    second = client.post(
        "/api/v1/chat",
        json={
            "message":
                "내가 어려워하는 운동 개선점 알려줘",
            "session_id": final["session_id"],
        },
    )

    assert second.status_code == 200
    assert second.json()["success"] is True

    history = client.get(
        "/api/v1/chat/sessions/"
        + final["session_id"]
    )

    assert history.status_code == 200
    assert len(history.json()["messages"]) == 4
