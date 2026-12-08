from uuid import uuid4

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.ownership_migration import (
    migrate_ownership_schema,
)

from app.repositories.session_repository import (
    SessionRepository,
)

from app.repositories.idempotency_repository import (
    IdempotencyRepository,
    IdempotencyStateError,
)

from app.repositories.usage_repository import (
    UsageRepository,
)

from app.services.idempotency_service import (
    IdempotencyService,
)

from app.services.usage_service import UsageService

from app.schemas.chat import ChatRequest, ChatResponse


USER_A = str(uuid4())
USER_B = str(uuid4())

KEY = "shared-idempotency-key-001"


@pytest.fixture
def storage(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "idempotency_ownership.db"
    )

    migrate_ownership_schema(database)

    sessions = SessionRepository(database)
    requests = IdempotencyRepository(database)

    a = IdempotencyService(requests, USER_A)
    b = IdempotencyService(requests, USER_B)

    return database, sessions, requests, a, b


def test_same_key_independent_users(storage):

    _, _, _, a, b = storage

    request = ChatRequest(message="운동 추천")

    first = a.begin(KEY, request)
    second = b.begin(KEY, request)

    assert first["action"] == "execute"
    assert second["action"] == "execute"

    assert first["attempt_id"] != second["attempt_id"]


def test_different_fingerprints_same_key(storage):

    _, _, _, a, b = storage

    first = a.begin(
        KEY,
        ChatRequest(message="사용자 A 질문"),
    )

    second = b.begin(
        KEY,
        ChatRequest(message="사용자 B 질문"),
    )

    assert first["action"] == "execute"
    assert second["action"] == "execute"


def test_cross_user_session_binding_blocked(storage):

    _, sessions, _, a, _ = storage

    sid = sessions.create_session(
        user_id=USER_B,
    )["session_id"]

    result = a.begin(
        KEY,
        ChatRequest(message="운동 추천"),
    )

    with pytest.raises(IdempotencyStateError):

        a.bind_session(
            KEY,
            result["attempt_id"],
            sid,
        )


def test_owner_session_binding(storage):

    _, sessions, requests, a, _ = storage

    sid = sessions.create_session(
        user_id=USER_A,
    )["session_id"]

    result = a.begin(
        KEY,
        ChatRequest(message="운동 추천"),
    )

    a.bind_session(
        KEY,
        result["attempt_id"],
        sid,
    )

    assert requests.get_request(
        USER_A, KEY
    )["session_id"] == sid


def test_other_user_attempt_not_failed(storage):

    _, _, requests, a, b = storage

    result = a.begin(
        KEY,
        ChatRequest(message="운동 추천"),
    )

    assert b.fail(
        KEY,
        result["attempt_id"],
    ) is False

    assert requests.get_request(
        USER_A, KEY
    )["status"] == "processing"


def complete_request(
    database,
    sessions,
    service,
    message,
    answer,
):

    request = ChatRequest(message=message)

    result = service.begin(KEY, request)

    sid = sessions.create_session(
        user_id=service.user_id,
    )["session_id"]

    service.bind_session(
        KEY,
        result["attempt_id"],
        sid,
    )

    usage = UsageService(
        UsageRepository(database),
        user_id=service.user_id,
    )

    rid = usage.reserve("rest")

    response = ChatResponse(
        session_id=sid,
        answer=answer,
    )

    sessions.append_turn(
        sid,
        message,
        answer,
        user_id=service.user_id,
        usage_request_id=rid,
        idempotency_completion={
            "user_id": service.user_id,
            "key": KEY,
            "attempt_id": result["attempt_id"],
            "response": response.model_dump(mode="json"),
        },
    )

    return request, response


def test_completed_response_isolation(storage):

    database, sessions, _, a, b = storage

    request_a, response_a = complete_request(
        database,
        sessions,
        a,
        "운동 추천",
        "사용자 A 답변",
    )

    request_b, response_b = complete_request(
        database,
        sessions,
        b,
        "운동 추천",
        "사용자 B 답변",
    )

    replay_a = a.begin(KEY, request_a)
    replay_b = b.begin(KEY, request_b)

    assert replay_a["response"] == response_a
    assert replay_b["response"] == response_b

    assert response_a.session_id != response_b.session_id
    assert response_a.answer != response_b.answer


def test_replay_does_not_charge_usage(storage):

    database, sessions, _, a, _ = storage

    request, response = complete_request(
        database,
        sessions,
        a,
        "운동 추천",
        "추천 결과",
    )

    usage = UsageService(
        UsageRepository(database),
        user_id=USER_A,
    )

    before = usage.get_status()["used"]

    for _ in range(5):

        assert a.begin(
            KEY, request
        )["response"] == response

    assert usage.get_status()["used"] == before


def test_deleted_session_isolates_other_user(storage):

    database, sessions, requests, a, b = storage

    _, response_a = complete_request(
        database,
        sessions,
        a,
        "운동 추천",
        "A 답변",
    )

    request_b, response_b = complete_request(
        database,
        sessions,
        b,
        "운동 추천",
        "B 답변",
    )

    sessions.delete_session(
        response_a.session_id,
        user_id=USER_A,
    )

    assert requests.get_request(
        USER_A, KEY
    )["status"] == "deleted"

    assert b.begin(
        KEY, request_b
    )["response"] == response_b


def test_cross_user_completion_rolls_back(storage):

    database, sessions, requests, a, _ = storage

    sid = sessions.create_session(
        user_id=USER_A,
    )["session_id"]

    usage = UsageService(
        UsageRepository(database),
        user_id=USER_A,
    )

    rid = usage.reserve("rest")

    result = a.begin(
        KEY,
        ChatRequest(message="운동 추천"),
    )

    a.bind_session(
        KEY,
        result["attempt_id"],
        sid,
    )

    response = ChatResponse(
        session_id=sid,
        answer="답변",
    )

    with pytest.raises(ValueError):

        sessions.append_turn(
            sid,
            "질문",
            "답변",
            user_id=USER_A,
            usage_request_id=rid,
            idempotency_completion={
                "user_id": USER_B,
                "key": KEY,
                "attempt_id": result["attempt_id"],
                "response": response.model_dump(mode="json"),
            },
        )

    assert sessions.get_messages(
        sid,
        user_id=USER_A,
    ) == []

    assert usage.get_status()["reserved"] == 1
    assert usage.get_status()["used"] == 0

    assert requests.get_request(
        USER_A, KEY
    )["status"] == "processing"


def test_service_identity_read_only(storage):

    _, _, _, a, _ = storage

    with pytest.raises(AttributeError):

        a.user_id = USER_B


def test_invalid_service_identity(storage):

    _, _, requests, _, _ = storage

    with pytest.raises(ValueError):

        IdempotencyService(
            requests,
            user_id="invalid-owner",
        )
