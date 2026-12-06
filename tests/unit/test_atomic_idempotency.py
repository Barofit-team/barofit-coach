import pytest

from app.schemas.chat import ChatResponse

from app.repositories.database import SQLiteDatabase

from app.repositories.session_repository import (
    SessionRepository,
)

from app.repositories.usage_repository import (
    UsageRepository,
)

from app.repositories.idempotency_repository import (
    IdempotencyRepository,
    IdempotencyStateError,
)


USER = "mock-user"
KEY = "request-atomic-123456"
HASH = "a" * 64
WEEK = "2026-11-30"


@pytest.fixture
def state(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "atomic.db"
    )

    sessions = SessionRepository(database)
    usage = UsageRepository(database)
    idem = IdempotencyRepository(database)

    sid = sessions.create_session()["session_id"]

    attempt = idem.begin(
        USER,
        KEY,
        HASH,
    )["attempt_id"]

    idem.bind_session(
        USER,
        KEY,
        attempt,
        sid,
    )

    rid = usage.reserve(
        USER,
        WEEK,
        "rest",
    )

    response = ChatResponse(
        session_id=sid,
        answer="코어 운동을 추천해요.",
    )

    completion = {
        "user_id": USER,
        "key": KEY,
        "attempt_id": attempt,
        "response": response.model_dump(mode="json"),
    }

    return (
        sessions,
        usage,
        idem,
        sid,
        rid,
        completion,
    )


def save(state):

    sessions, _, _, sid, rid, completion = state

    sessions.append_turn(
        sid,
        "운동 추천",
        "코어 운동을 추천해요.",
        usage_request_id=rid,
        idempotency_completion=completion,
    )


def test_atomic_success(state):

    sessions, usage, idem, sid, rid, _ = state

    save(state)

    assert len(
        sessions.get_messages(sid)
    ) == 2

    assert usage.get_request(rid)[
        "status"
    ] == "committed"

    assert idem.get_request(USER, KEY)[
        "status"
    ] == "completed"


def test_invalid_attempt_rolls_back_everything(state):

    sessions, usage, idem, sid, rid, completion = state

    completion["attempt_id"] = "invalid-attempt"

    with pytest.raises(IdempotencyStateError):

        save(state)

    assert sessions.get_messages(sid) == []

    assert sessions.get_session(sid)[
        "message_count"
    ] == 0

    assert usage.get_request(rid)[
        "status"
    ] == "reserved"

    assert idem.get_request(USER, KEY)[
        "status"
    ] == "processing"


def test_completed_response_replay(state):

    sessions, usage, idem, sid, _, completion = state

    save(state)

    result = idem.begin(
        USER,
        KEY,
        HASH,
    )

    assert result["action"] == "replay"

    assert result["response"] == (
        completion["response"]
    )

    assert usage.get_usage(USER, WEEK)[
        "used"
    ] == 1

    assert len(sessions.get_messages(sid)) == 2


def test_delete_does_not_refund_usage(state):

    sessions, usage, idem, sid, _, _ = state

    save(state)

    sessions.delete_session(sid)

    assert usage.get_usage(USER, WEEK)[
        "used"
    ] == 1

    row = idem.get_request(USER, KEY)

    assert row["status"] == "deleted"
    assert row["response_json"] is None


def test_storage_failure_does_not_complete_request(state):

    sessions, usage, idem, sid, rid, _ = state

    # 메시지 저장 자체를 강제로 실패시킴
    with sessions.database.connection() as conn:

        conn.execute("""
            CREATE TRIGGER force_insert_failure
            BEFORE INSERT ON chat_messages
            BEGIN
                SELECT RAISE(ABORT, 'test failure');
            END
        """)

    import sqlite3

    with pytest.raises(sqlite3.IntegrityError):

        save(state)

    assert sessions.get_messages(sid) == []

    assert usage.get_request(rid)[
        "status"
    ] == "reserved"

    assert idem.get_request(USER, KEY)[
        "status"
    ] == "processing"


def test_completed_request_is_not_recovered(state):

    sessions, usage, idem, sid, _, _ = state

    save(state)

    assert idem.recover_interrupted_requests() == 0

    assert usage.recover_interrupted_requests() == 0

    assert len(sessions.get_messages(sid)) == 2

    assert idem.get_request(USER, KEY)[
        "status"
    ] == "completed"
