from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.migrations import (
    migrate_usage_schema,
    migrate_idempotency_schema,
)

from app.repositories.session_repository import (
    SessionRepository,
)

from app.repositories.usage_repository import (
    UsageRepository,
)

from app.repositories.idempotency_repository import (
    IdempotencyRepository,
    IdempotencyConflictError,
    IdempotencyStateError,
)


USER = "mock-user"
KEY = "request-123456789"
HASH = "a" * 64


@pytest.fixture
def repository(tmp_path):

    return IdempotencyRepository(
        SQLiteDatabase(
            tmp_path / "idempotency.db"
        )
    )


def complete_request(repository):

    result = repository.begin(
        USER, KEY, HASH
    )

    sessions = SessionRepository(
        repository.database
    )

    sid = sessions.create_session()["session_id"]

    repository.bind_session(
        USER,
        KEY,
        result["attempt_id"],
        sid,
    )

    response = {
        "session_id": sid,
        "answer": "운동을 추천해요.",
        "success": True,
    }

    with repository.database.connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        repository.complete_in_transaction(
            conn,
            USER,
            KEY,
            result["attempt_id"],
            sid,
            response,
        )

    return sid, response


def test_schema_version(repository):

    health = repository.database.health_check()

    assert health["status"] == "ok"
    assert health["schema_version"] == 3


def test_migration_preserves_existing_data(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "migration.db"
    )

    sessions = SessionRepository(database)
    usage = UsageRepository(database)

    sid = sessions.create_session()["session_id"]

    sessions.append_turn(
        sid,
        "질문",
        "답변",
    )

    rid = usage.reserve(
        USER,
        "2026-11-30",
        "rest",
    )

    usage.commit(rid)

    assert migrate_idempotency_schema(database) == 3

    assert len(sessions.get_messages(sid)) == 2

    assert usage.get_request(rid)["status"] == "committed"


def test_schema_does_not_downgrade(repository):

    repository.database.initialize()

    migrate_usage_schema(
        repository.database
    )

    assert repository.database.health_check()[
        "schema_version"
    ] == 3


def test_migration_idempotent(repository):

    repository.begin(USER, KEY, HASH)

    migrate_idempotency_schema(
        repository.database
    )

    assert repository.get_request(
        USER, KEY
    )["status"] == "processing"


def test_new_request(repository):

    result = repository.begin(
        USER, KEY, HASH
    )

    assert result["action"] == "execute"
    assert result["attempt_id"]

    assert repository.get_request(
        USER, KEY
    )["status"] == "processing"


def test_duplicate_processing_request(repository):

    repository.begin(USER, KEY, HASH)

    result = repository.begin(
        USER, KEY, HASH
    )

    assert result["action"] == "in_progress"


def test_fingerprint_conflict(repository):

    repository.begin(USER, KEY, HASH)

    with pytest.raises(IdempotencyConflictError):

        repository.begin(
            USER, KEY, "b" * 64
        )


def test_completed_response_replay(repository):

    _, expected = complete_request(
        repository
    )

    replay = repository.begin(
        USER, KEY, HASH
    )

    assert replay["action"] == "replay"
    assert replay["response"] == expected


def test_failed_request_can_retry(repository):

    first = repository.begin(
        USER, KEY, HASH
    )

    assert repository.fail(
        USER,
        KEY,
        first["attempt_id"],
    )

    retry = repository.begin(
        USER, KEY, HASH
    )

    assert retry["action"] == "execute"

    assert retry["attempt_id"] != (
        first["attempt_id"]
    )


def test_stale_attempt_cannot_fail_retry(repository):

    first = repository.begin(
        USER, KEY, HASH
    )

    repository.fail(
        USER, KEY, first["attempt_id"]
    )

    second = repository.begin(
        USER, KEY, HASH
    )

    assert not repository.fail(
        USER, KEY, first["attempt_id"]
    )

    current = repository.get_request(
        USER, KEY
    )

    assert current["status"] == "processing"
    assert current["attempt_id"] == second["attempt_id"]


def test_completed_request_cannot_fail(repository):

    complete_request(repository)

    row = repository.get_request(
        USER, KEY
    )

    assert not repository.fail(
        USER,
        KEY,
        row["attempt_id"],
    )


def test_user_isolation(repository):

    repository.begin(USER, KEY, HASH)

    second = repository.begin(
        "another-user",
        KEY,
        HASH,
    )

    assert second["action"] == "execute"


def test_replay_after_reopen(repository):

    _, expected = complete_request(
        repository
    )

    reopened = IdempotencyRepository(
        SQLiteDatabase(
            repository.database.path
        )
    )

    assert reopened.begin(
        USER, KEY, HASH
    )["response"] == expected


def test_delete_session_purges_response(repository):

    sid, _ = complete_request(
        repository
    )

    sessions = SessionRepository(
        repository.database
    )

    sessions.delete_session(sid)

    record = repository.get_request(
        USER, KEY
    )

    assert record["status"] == "deleted"
    assert record["session_id"] is None
    assert record["response_json"] is None

    assert repository.begin(
        USER, KEY, HASH
    )["action"] == "deleted"


def test_recover_processing_requests(repository):

    repository.begin(USER, KEY, HASH)

    assert (
        repository.recover_interrupted_requests() == 1
    )

    assert repository.get_request(
        USER, KEY
    )["status"] == "failed"

    assert (
        repository.recover_interrupted_requests() == 0
    )


def test_concurrent_begin(repository):

    barrier = Barrier(10)

    def attempt(_):

        barrier.wait(timeout=10)

        return repository.begin(
            USER, KEY, HASH
        )["action"]

    # 동일 키 요청 10개에서 실행권은 하나만 허용
    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(attempt, range(10))
        )

    assert results.count("execute") == 1
    assert results.count("in_progress") == 9


def test_stale_attempt_cannot_complete(repository):

    first = repository.begin(
        USER, KEY, HASH
    )

    sessions = SessionRepository(
        repository.database
    )

    sid = sessions.create_session()["session_id"]

    repository.bind_session(
        USER,
        KEY,
        first["attempt_id"],
        sid,
    )

    repository.fail(
        USER, KEY, first["attempt_id"]
    )

    repository.begin(USER, KEY, HASH)

    with pytest.raises(IdempotencyStateError):

        with repository.database.connection() as conn:

            conn.execute("BEGIN IMMEDIATE")

            repository.complete_in_transaction(
                conn,
                USER,
                KEY,
                first["attempt_id"],
                sid,
                {
                    "session_id": sid,
                    "answer": "이전 실행 결과",
                    "success": True,
                },
            )


def test_completion_rollback(repository):

    result = repository.begin(
        USER, KEY, HASH
    )

    sessions = SessionRepository(
        repository.database
    )

    sid = sessions.create_session()["session_id"]

    repository.bind_session(
        USER,
        KEY,
        result["attempt_id"],
        sid,
    )

    with pytest.raises(RuntimeError):

        with repository.database.connection() as conn:

            conn.execute("BEGIN IMMEDIATE")

            repository.complete_in_transaction(
                conn,
                USER,
                KEY,
                result["attempt_id"],
                sid,
                {
                    "session_id": sid,
                    "answer": "답변",
                    "success": True,
                },
            )

            raise RuntimeError("Forced rollback")

    assert repository.get_request(
        USER, KEY
    )["status"] == "processing"
