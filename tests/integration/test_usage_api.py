import asyncio
import json

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest

from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.main import app
from app.config import get_settings
from app.api import chat as chat_api

from app.services import usage_runtime
from app.services.usage_factory import get_usage_service

from app.agent.session import SessionManager
from app.agent.persistent_session import PersistentSessionManager

from app.repositories.database import SQLiteDatabase
from app.repositories.session_repository import SessionRepository

from app.repositories.usage_repository import (
    UsageStateError,
)

from app.api.usage_helpers import UsageStreamingResponse


QUESTION = "내일 운동 루틴 추천해줘"

CHAT = "/api/v1/chat"
STREAM = "/api/v1/chat/stream"
USAGE = "/api/v1/chat/usage"


@pytest.fixture
def state(tmp_path, monkeypatch):

    # 실제 DB 및 실제 Gemini 호출 방지
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("USE_MOCK_API", "true")
    monkeypatch.setenv("USE_MOCK_LLM", "true")
    monkeypatch.setenv("USE_MCP_TOOLS", "true")
    monkeypatch.setenv("USE_PERSISTENT_SESSIONS", "true")
    monkeypatch.setenv("USE_USAGE_LIMITS", "true")

    get_settings.cache_clear()

    manager = PersistentSessionManager(
        SessionRepository(
            SQLiteDatabase(
                tmp_path / "usage_api.db"
            )
        )
    )

    service = get_usage_service(manager)

    app.dependency_overrides[
        chat_api.get_session_manager
    ] = lambda: manager

    monkeypatch.setattr(
        usage_runtime,
        "get_configured_session_manager",
        lambda: manager,
    )

    try:

        yield manager, service

    finally:

        app.dependency_overrides.pop(
            chat_api.get_session_manager,
            None,
        )

        get_settings.cache_clear()


@pytest.fixture
def client(state):

    with TestClient(app) as test_client:
        yield test_client


def status(client):

    response = client.get(USAGE)

    assert response.status_code == 200

    return response.json()


def send_rest(client, session_id=None):

    return client.post(
        CHAT,
        json={
            "message": QUESTION,
            "session_id": session_id,
        },
    )


def send_stream(client, session_id=None):

    return client.post(
        STREAM,
        json={
            "message": QUESTION,
            "session_id": session_id,
        },
    )


def events(response):

    result = []

    for block in response.text.strip().split("\n\n"):

        lines = block.splitlines()

        event = lines[0].removeprefix("event: ")

        data = json.loads(
            lines[1].removeprefix("data: ")
        )

        result.append((event, data))

    return result


class SuccessfulAgent:

    async def run(self, question, history=None):

        await asyncio.sleep(0.05)

        return SimpleNamespace(
            answer="코어 운동을 추천해요.",
            tools_used=[],
            iterations=1,
            success=True,
            error=None,
            recommended_routines=[],
        )


def test_initial_usage(client):

    result = status(client)

    assert result["limit"] == 5
    assert result["used"] == 0
    assert result["reserved"] == 0
    assert result["remaining"] == 5


def test_rest_usage(client):

    response = send_rest(client)

    assert response.status_code == 200
    assert response.json()["success"] is True

    result = status(client)

    assert result["used"] == 1
    assert result["reserved"] == 0
    assert result["remaining"] == 4


def test_sse_usage(client):

    response = send_stream(client)

    assert response.status_code == 200
    assert events(response)[-1][0] == "done"

    result = status(client)

    assert result["used"] == 1
    assert result["reserved"] == 0


def test_rest_and_sse_share_usage(client):

    first = send_rest(client)

    sid = first.json()["session_id"]

    second = send_stream(client, sid)

    assert events(second)[-1][0] == "done"

    assert status(client)["used"] == 2
    assert status(client)["remaining"] == 3


def test_rest_weekly_limit(client, state, monkeypatch):

    manager, service = state

    for _ in range(5):

        rid = service.reserve("rest")
        service.commit(rid)

    class ForbiddenAgent:

        def __init__(self):

            pytest.fail(
                "Agent called after usage limit"
            )

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        ForbiddenAgent,
    )

    response = send_rest(client)

    assert response.status_code == 429

    assert response.json()["detail"]["code"] == (
        "weekly_usage_limit_exceeded"
    )

    assert manager.repository.list_sessions()[
        "total"
    ] == 0


def test_sse_weekly_limit(client, state, monkeypatch):

    _, service = state

    for _ in range(5):

        rid = service.reserve("rest")
        service.commit(rid)

    class ForbiddenStream:

        def __init__(self):

            pytest.fail(
                "Streaming Agent called after usage limit"
            )

    monkeypatch.setattr(
        chat_api,
        "StreamingCoachingAgent",
        ForbiddenStream,
    )

    response = send_stream(client)

    assert response.status_code == 429

    assert response.json()["detail"][
        "remaining"
    ] == 0


def test_failed_rest_releases_usage(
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

    response = send_rest(client)

    assert response.json()["success"] is False

    result = status(client)

    assert result["used"] == 0
    assert result["reserved"] == 0
    assert result["remaining"] == 5


def test_failed_sse_releases_usage(client, state):

    manager, _ = state

    response = client.post(
        STREAM,
        json={"message": "안녕하세요"},
    )

    parsed = events(response)

    assert parsed[-1][0] == "error"

    sid = parsed[0][1]["session_id"]

    assert manager.repository.get_messages(
        sid
    ) == []

    assert status(client)["remaining"] == 5


def test_sse_error_after_delta(
    client, state, monkeypatch
):

    manager, _ = state

    class BrokenStream:

        async def stream(self, question, history=None):

            yield "delta", {"text": "부분 답변"}

            yield "error", {
                "code": "test_failure",
                "message": "강제 실패",
            }

    monkeypatch.setattr(
        chat_api,
        "StreamingCoachingAgent",
        BrokenStream,
    )

    response = send_stream(client)

    parsed = events(response)

    assert any(
        event == "delta"
        for event, _ in parsed
    )

    assert parsed[-1][0] == "error"

    sid = parsed[0][1]["session_id"]

    assert manager.repository.get_messages(
        sid
    ) == []

    assert status(client)["remaining"] == 5


def test_new_session_does_not_reset_usage(
    client, monkeypatch
):

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        SuccessfulAgent,
    )

    first = send_rest(client).json()
    second = send_rest(client).json()

    assert first["session_id"] != second["session_id"]

    assert status(client)["used"] == 2


def test_delete_session_does_not_reset_usage(
    client, monkeypatch
):

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        SuccessfulAgent,
    )

    result = send_rest(client).json()

    sid = result["session_id"]

    response = client.delete(
        f"{CHAT}/sessions/{sid}"
    )

    assert response.status_code == 204

    assert status(client)["used"] == 1


def test_missing_session_does_not_charge(client):

    response = send_rest(
        client,
        str(uuid4()),
    )

    assert response.status_code == 404

    assert status(client)["remaining"] == 5


def test_atomic_duplicate_commit(state):

    manager, service = state

    sid = manager.create_session().session_id

    rid = service.reserve("rest")

    manager.repository.append_turn(
        sid,
        "질문",
        "답변",
        usage_request_id=rid,
    )

    with pytest.raises(UsageStateError):

        manager.repository.append_turn(
            sid,
            "중복 질문",
            "중복 답변",
            usage_request_id=rid,
        )

    assert len(
        manager.repository.get_messages(sid)
    ) == 2

    assert service.get_status()["used"] == 1


def test_atomic_rollback_on_released_request(state):

    manager, service = state

    sid = manager.create_session().session_id

    rid = service.reserve("sse")

    service.release(rid)

    with pytest.raises(UsageStateError):

        manager.repository.append_turn(
            sid,
            "질문",
            "답변",
            usage_request_id=rid,
        )

    assert manager.repository.get_messages(sid) == []

    assert service.get_status()["used"] == 0


def test_startup_recovers_pending_requests(state):

    _, service = state

    committed = service.reserve("rest")
    service.commit(committed)

    interrupted = service.reserve("sse")

    assert service.get_status()["reserved"] == 1

    # FastAPI lifespan 실행 및 예약 복구 확인
    with TestClient(app) as client:

        result = status(client)

        assert result["used"] == 1
        assert result["reserved"] == 0
        assert result["remaining"] == 4

    assert service.repository.get_request(
        interrupted
    )["status"] == "released"


def test_usage_disabled(client, monkeypatch):

    monkeypatch.setenv(
        "USE_USAGE_LIMITS", "false"
    )

    get_settings.cache_clear()

    response = client.get(USAGE)

    assert response.status_code == 403


def test_invalid_persistence_configuration(
    state, monkeypatch
):

    monkeypatch.setenv(
        "USE_PERSISTENT_SESSIONS", "false"
    )

    get_settings.cache_clear()

    with pytest.raises(
        RuntimeError,
        match="Usage limits require persistence",
    ):

        with TestClient(app):
            pass


def test_concurrent_rest_requests(
    client, monkeypatch
):

    monkeypatch.setattr(
        chat_api,
        "AgentOrchestrator",
        SuccessfulAgent,
    )

    def attempt(_):

        return send_rest(client).status_code

    # 여러 요청이 같은 주간 할당량 경쟁
    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(attempt, range(10))
        )

    assert results.count(200) == 5
    assert results.count(429) == 5

    result = status(client)

    assert result["used"] == 5
    assert result["reserved"] == 0
    assert result["remaining"] == 0


@pytest.mark.asyncio
async def test_stream_response_cancellation(
    state, monkeypatch
):

    _, service = state

    rid = service.reserve("sse")

    async def cancelled(*args, **kwargs):

        raise asyncio.CancelledError()

    monkeypatch.setattr(
        StreamingResponse,
        "__call__",
        cancelled,
    )

    async def content():
        yield b"data"

    response = UsageStreamingResponse(
        content(),
        usage_service=service,
        usage_request_id=rid,
    )

    with pytest.raises(asyncio.CancelledError):

        await response({}, None, None)

    assert service.get_status()["remaining"] == 5


def test_duplicate_server_lock(state):

    # 같은 DB에 대한 두 번째 lifespan 시작 차단
    with TestClient(app):

        with pytest.raises(
            RuntimeError,
            match="Another usage-enabled server",
        ):

            with TestClient(app):
                pass
