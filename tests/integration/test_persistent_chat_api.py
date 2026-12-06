import json

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.config import get_settings
from app.api import chat as chat_api

from app.agent.session import SessionManager

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.repositories.database import (
    SQLiteDatabase,
)

from app.repositories.session_repository import (
    SessionRepository,
)


QUESTION = "내일 운동 루틴 추천해줘"


@pytest.fixture
def manager(tmp_path):

    repository = SessionRepository(
        SQLiteDatabase(
            tmp_path / "integration.db"
        )
    )

    return PersistentSessionManager(repository)


@pytest.fixture
def client(manager, monkeypatch):

    # 테스트에서는 실제 Gemini 호출 금지
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("USE_MOCK_API", "true")
    monkeypatch.setenv("USE_MOCK_LLM", "true")
    monkeypatch.setenv("USE_MCP_TOOLS", "true")
    monkeypatch.setenv(
        "USE_PERSISTENT_SESSIONS", "true"
    )

    get_settings.cache_clear()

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

    events = []

    for block in response.text.strip().split("\n\n"):

        lines = block.splitlines()

        event = lines[0].removeprefix("event: ")

        payload = json.loads(
            lines[1].removeprefix("data: ")
        )

        events.append((event, payload))

    return events


def create_chat(client, session_id=None):

    response = client.post(
        "/api/v1/chat",
        json={
            "message": QUESTION,
            "session_id": session_id,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True

    return data


def test_create_persistent_session(
    client, manager
):

    response = client.post(
        "/api/v1/chat/sessions"
    )

    assert response.status_code == 201

    sid = response.json()["session_id"]

    assert manager.repository.get_session(
        sid
    )["message_count"] == 0


def test_rest_persistence(client, manager):

    result = create_chat(client)

    sid = result["session_id"]

    messages = manager.repository.get_messages(
        sid
    )

    assert len(messages) == 2

    assert messages[0].content == QUESTION

    assert messages[1].content == result["answer"]


def test_rest_cards_persistence(
    client, manager
):

    result = create_chat(client)

    assistant = manager.repository.get_messages(
        result["session_id"]
    )[-1]

    assert assistant.response_type == (
        "routine_recommendation"
    )

    assert len(
        assistant.recommended_routines
    ) == 2

    assert [
        card.model_dump(mode="json")
        for card in assistant.recommended_routines
    ] == result["recommended_routines"]


def test_sse_persistence(client, manager):

    response = client.post(
        "/api/v1/chat/stream",
        json={"message": QUESTION},
    )

    assert response.status_code == 200

    events = parse_events(response)

    assert events[-1][0] == "done"

    final = events[-1][1]

    messages = manager.repository.get_messages(
        final["session_id"]
    )

    assert len(messages) == 2

    assert messages[-1].content == final["answer"]


def test_sse_cards_persistence(
    client, manager
):

    response = client.post(
        "/api/v1/chat/stream",
        json={"message": QUESTION},
    )

    events = parse_events(response)

    assert events[-1][0] == "done"

    final = events[-1][1]

    assistant = manager.repository.get_messages(
        final["session_id"]
    )[-1]

    assert len(
        assistant.recommended_routines
    ) == 2

    assert [
        card.model_dump(mode="json")
        for card in assistant.recommended_routines
    ] == final["recommended_routines"]


def test_rest_sse_shared_session(
    client, manager
):

    first = create_chat(client)

    sid = first["session_id"]

    response = client.post(
        "/api/v1/chat/stream",
        json={
            "message": QUESTION,
            "session_id": sid,
        },
    )

    events = parse_events(response)

    assert events[-1][0] == "done"

    assert events[-1][1]["session_id"] == sid

    assert len(
        manager.repository.get_messages(sid)
    ) == 4


def test_persistent_session_listing(client):

    result = create_chat(client)

    response = client.get(
        "/api/v1/chat/sessions"
    )

    assert response.status_code == 200

    listing = response.json()

    assert listing["total"] == 1

    item = listing["items"][0]

    assert item["session_id"] == (
        result["session_id"]
    )

    assert item["title"] == QUESTION

    assert item["message_count"] == 2


def test_empty_session_listing(client):

    response = client.get(
        "/api/v1/chat/sessions"
    )

    assert response.status_code == 200

    assert response.json()["total"] == 0

    assert response.json()["items"] == []


def test_list_pagination(client, manager):

    for _ in range(5):
        manager.create_session()

    first = client.get(
        "/api/v1/chat/sessions",
        params={"limit": 2, "offset": 0},
    )

    second = client.get(
        "/api/v1/chat/sessions",
        params={"limit": 2, "offset": 2},
    )

    assert first.status_code == 200
    assert second.status_code == 200

    a = first.json()
    b = second.json()

    assert a["total"] == 5
    assert b["total"] == 5

    assert len(a["items"]) == 2
    assert len(b["items"]) == 2

    assert {
        item["session_id"]
        for item in a["items"]
    }.isdisjoint({
        item["session_id"]
        for item in b["items"]
    })


def test_list_sort_order(client, manager):

    first = manager.create_session()
    second = manager.create_session()

    manager.append_turn(
        first,
        "첫 질문",
        "첫 답변",
    )

    result = client.get(
        "/api/v1/chat/sessions"
    ).json()

    assert result["items"][0]["session_id"] == (
        str(first.session_id)
    )

    assert result["items"][1]["session_id"] == (
        str(second.session_id)
    )


def test_last_message_preview(
    client, manager
):

    session = manager.create_session()

    answer = "운동을 추천합니다. " * 30

    manager.append_turn(
        session,
        "운동 추천",
        answer,
    )

    listing = client.get(
        "/api/v1/chat/sessions"
    ).json()

    preview = listing["items"][0]["last_message"]

    assert preview == answer[:120]


def test_history_pagination(
    client, manager
):

    session = manager.create_session()

    for index in range(3):

        manager.append_turn(
            session,
            f"질문 {index}",
            f"답변 {index}",
        )

    result = client.get(
        f"/api/v1/chat/sessions/{session.session_id}",
        params={"limit": 2, "offset": 2},
    )

    assert result.status_code == 200

    data = result.json()

    assert data["message_count"] == 6

    assert len(data["messages"]) == 2

    assert data["messages"][0]["content"] == (
        "질문 1"
    )


def test_delete_persistent_history(
    client, manager
):

    result = create_chat(client)

    sid = result["session_id"]

    response = client.delete(
        f"/api/v1/chat/sessions/{sid}"
    )

    assert response.status_code == 204

    missing = client.get(
        f"/api/v1/chat/sessions/{sid}"
    )

    assert missing.status_code == 404

    assert manager.repository.list_sessions()[
        "total"
    ] == 0

    with manager.repository.database.connection() as conn:

        assert conn.execute(
            "SELECT COUNT(*) FROM chat_messages"
        ).fetchone()[0] == 0


def test_restore_with_new_manager(
    client, manager
):

    result = create_chat(client)

    sid = result["session_id"]

    reopened = PersistentSessionManager(
        SessionRepository(
            SQLiteDatabase(
                manager.repository.database.path
            )
        )
    )

    app.dependency_overrides[
        chat_api.get_session_manager
    ] = lambda: reopened

    response = client.get(
        f"/api/v1/chat/sessions/{sid}"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message_count"] == 2

    assert len(
        data["messages"][-1]["recommended_routines"]
    ) == 2


def test_failed_stream_not_saved(
    client, manager
):

    response = client.post(
        "/api/v1/chat/stream",
        json={"message": "안녕하세요"},
    )

    events = parse_events(response)

    assert events[-1][0] == "error"

    sid = events[0][1]["session_id"]

    assert manager.repository.get_messages(
        sid
    ) == []


def test_memory_mode_listing_blocked(client):

    memory = SessionManager()

    app.dependency_overrides[
        chat_api.get_session_manager
    ] = lambda: memory

    response = client.get(
        "/api/v1/chat/sessions"
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
    ],
)
def test_invalid_list_pagination(
    client, params
):

    response = client.get(
        "/api/v1/chat/sessions",
        params=params,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 201},
        {"offset": -1},
    ],
)
def test_invalid_history_pagination(
    client, manager, params
):

    session = manager.create_session()

    response = client.get(
        f"/api/v1/chat/sessions/{session.session_id}",
        params=params,
    )

    assert response.status_code == 422
