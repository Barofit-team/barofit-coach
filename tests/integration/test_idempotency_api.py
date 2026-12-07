import json

from uuid import uuid4
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.config import get_settings

from app.api import chat as chat_api

from app.services import usage_runtime
from app.services.usage_factory import get_usage_service
from app.services.idempotency_factory import (
    get_idempotency_service,
)

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.repositories.database import SQLiteDatabase

from app.repositories.session_repository import (
    SessionRepository,
)


CHAT = "/api/v1/chat"
STREAM = f"{CHAT}/stream"
USAGE = f"{CHAT}/usage"

QUESTION = "내일 운동 루틴 추천해줘"


class SuccessfulAgent:

    calls = 0

    async def run(self, question, history=None):

        type(self).calls += 1

        return SimpleNamespace(
            answer="코어 운동을 추천해요.",
            tools_used=[],
            iterations=1,
            success=True,
            error=None,
            recommended_routines=[],
        )


@pytest.fixture
def state(tmp_path, monkeypatch):

    settings = {
        "APP_ENV": "local",
        "USE_MOCK_API": "true",
        "USE_MOCK_LLM": "true",
        "USE_MCP_TOOLS": "true",
        "USE_PERSISTENT_SESSIONS": "true",
        "USE_USAGE_LIMITS": "true",
        "USE_IDEMPOTENCY": "true",
    }

    for key, value in settings.items():

        monkeypatch.setenv(key, value)

    get_settings.cache_clear()

    manager = PersistentSessionManager(
        SessionRepository(
            SQLiteDatabase(
                tmp_path / "idempotency_api.db"
            )
        )
    )

    usage = get_usage_service(manager)
    idem = get_idempotency_service(manager)

    app.dependency_overrides[
        chat_api.get_session_manager
    ] = lambda: manager

    monkeypatch.setattr(
        usage_runtime,
        "get_configured_session_manager",
        lambda: manager,
    )

    SuccessfulAgent.calls = 0

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        SuccessfulAgent,
    )

    try:

        yield manager, usage, idem

    finally:

        app.dependency_overrides.pop(
            chat_api.get_session_manager,
            None,
        )

        get_settings.cache_clear()


@pytest.fixture
def client(state):

    with TestClient(app) as client:
        yield client


def request(
    client,
    key=None,
    message=QUESTION,
    endpoint=CHAT,
    session_id=None,
):

    headers = {}

    if key is not None:

        headers["Idempotency-Key"] = key

    return client.post(
        endpoint,
        headers=headers,
        json={
            "message": message,
            "session_id": session_id,
        },
    )


def get_usage(client):

    response = client.get(USAGE)

    assert response.status_code == 200

    return response.json()


def parse_events(response):

    result = []

    for block in response.text.strip().split("\n\n"):

        lines = block.splitlines()

        result.append((
            lines[0].removeprefix("event: "),
            json.loads(
                lines[1].removeprefix("data: ")
            ),
        ))

    return result


def test_rest_replay(client):

    key = str(uuid4())

    first = request(client, key)
    second = request(client, key)

    assert first.status_code == 200
    assert second.status_code == 200

    assert first.json() == second.json()

    assert SuccessfulAgent.calls == 1

    assert get_usage(client)["used"] == 1


def test_replay_does_not_duplicate_history(client):

    key = str(uuid4())

    first = request(client, key)

    request(client, key)
    request(client, key)

    sid = first.json()["session_id"]

    history = client.get(
        f"{CHAT}/sessions/{sid}"
    ).json()

    assert history["message_count"] == 2
    assert len(history["messages"]) == 2


def test_different_payload_conflict(client):

    key = str(uuid4())

    request(client, key)

    conflict = request(
        client,
        key,
        message="다른 운동 추천해줘",
    )

    assert conflict.status_code == 409

    assert conflict.json()["detail"]["code"] == (
        "idempotency_conflict"
    )

    assert SuccessfulAgent.calls == 1


def test_invalid_key(client):

    response = request(
        client,
        "short",
    )

    assert response.status_code == 400

    assert get_usage(client)["used"] == 0


def test_different_keys_are_new_requests(client):

    request(client, str(uuid4()))
    request(client, str(uuid4()))

    assert SuccessfulAgent.calls == 2

    assert get_usage(client)["used"] == 2


def test_replay_after_quota_exhaustion(client):

    key = str(uuid4())

    first = request(client, key)

    for _ in range(4):

        assert request(
            client,
            str(uuid4()),
        ).status_code == 200

    assert get_usage(client)["remaining"] == 0

    replay = request(client, key)

    assert replay.status_code == 200
    assert replay.json() == first.json()

    blocked = request(
        client,
        str(uuid4()),
    )

    assert blocked.status_code == 429

    assert SuccessfulAgent.calls == 5

    assert get_usage(client)["used"] == 5


def test_rest_to_sse_replay(client):

    key = str(uuid4())

    first = request(client, key)

    replay = request(
        client,
        key,
        endpoint=STREAM,
    )

    assert replay.status_code == 200

    assert replay.headers[
        "X-Idempotency-Replayed"
    ] == "true"

    events = parse_events(replay)

    assert events[0][0] == "start"
    assert events[-1][0] == "done"

    assert events[-1][1] == first.json()

    assert get_usage(client)["used"] == 1


def test_sse_to_rest_replay(client):

    key = str(uuid4())

    first = request(
        client,
        key,
        endpoint=STREAM,
    )

    events = parse_events(first)

    assert events[-1][0] == "done"

    replay = request(client, key)

    assert replay.status_code == 200
    assert replay.json() == events[-1][1]

    assert SuccessfulAgent.calls == 0

    assert get_usage(client)["used"] == 1


def test_sse_to_sse_replay(client):

    key = str(uuid4())

    first = request(
        client,
        key,
        endpoint=STREAM,
    )

    replay = request(
        client,
        key,
        endpoint=STREAM,
    )

    assert replay.headers[
        "X-Idempotency-Replayed"
    ] == "true"

    assert parse_events(first)[-1] == (
        parse_events(replay)[-1]
    )

    assert get_usage(client)["used"] == 1


def test_processing_request_conflict(client, state):

    _, _, idem = state

    from app.schemas.chat import ChatRequest

    key = str(uuid4())

    idem.begin(
        key,
        ChatRequest(message=QUESTION),
    )

    response = request(client, key)

    assert response.status_code == 409

    assert response.json()["detail"]["code"] == (
        "request_in_progress"
    )

    assert SuccessfulAgent.calls == 0


def test_failed_request_can_retry(
    client, monkeypatch
):

    class FailedAgent:

        async def run(self, question, history=None):

            return SimpleNamespace(
                answer="답변 생성 실패",
                tools_used=[],
                iterations=1,
                success=False,
                error="test_failure",
                recommended_routines=[],
            )

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        FailedAgent,
    )

    key = str(uuid4())

    first = request(client, key)

    assert first.json()["success"] is False

    assert get_usage(client)["remaining"] == 5

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        SuccessfulAgent,
    )

    retry = request(client, key)

    assert retry.json()["success"] is True

    assert retry.json()["session_id"] == (
        first.json()["session_id"]
    )

    assert get_usage(client)["used"] == 1


def test_deleted_session_cannot_replay(client):

    key = str(uuid4())

    first = request(client, key)

    sid = first.json()["session_id"]

    deleted = client.delete(
        f"{CHAT}/sessions/{sid}"
    )

    assert deleted.status_code == 204

    replay = request(client, key)

    assert replay.status_code == 404

    assert get_usage(client)["used"] == 1


def test_request_without_key_compatible(client):

    first = request(client)
    second = request(client)

    assert first.status_code == 200
    assert second.status_code == 200

    assert first.json()["session_id"] != (
        second.json()["session_id"]
    )

    assert get_usage(client)["used"] == 2


def test_restart_recovers_processing_request(state):

    _, _, idem = state

    from app.schemas.chat import ChatRequest

    key = str(uuid4())

    idem.begin(
        key,
        ChatRequest(message=QUESTION),
    )

    with TestClient(app) as client:

        response = request(client, key)

        assert response.status_code == 200
        assert response.json()["success"] is True

        assert get_usage(client)["used"] == 1


def test_disabled_idempotency_rejects_key(
    client, monkeypatch
):

    monkeypatch.setenv(
        "USE_IDEMPOTENCY",
        "false",
    )

    get_settings.cache_clear()

    response = request(
        client,
        str(uuid4()),
    )

    assert response.status_code == 403

    assert SuccessfulAgent.calls == 0


def test_invalid_idempotency_configuration(
    state, monkeypatch
):

    monkeypatch.setenv(
        "USE_USAGE_LIMITS",
        "false",
    )

    get_settings.cache_clear()

    with pytest.raises(
        RuntimeError,
        match="Idempotency requires persistence",
    ):

        with TestClient(app):
            pass
