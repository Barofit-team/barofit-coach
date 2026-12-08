import sqlite3

import pytest

from app.repositories.database import SQLiteDatabase

from app.repositories.idempotency_repository import (
    IdempotencyRepository,
)

from app.repositories.usage_repository import (
    UsageRepository,
)

from app.services.request_cleanup import (
    finalize_failed_request,
    recover_pending_requests,
)


USER = "mock-user"
KEY = "request-cleanup-123456"
WEEK = "2026-11-30"
HASH = "a" * 64


@pytest.fixture
def state(tmp_path):

    database = SQLiteDatabase(
        tmp_path / "cleanup.db"
    )

    idem = IdempotencyRepository(database)
    usage = UsageRepository(database)

    attempt = idem.begin(
        USER,
        KEY,
        HASH,
    )["attempt_id"]

    rid = usage.reserve(
        USER,
        WEEK,
        "rest",
    )

    return database, idem, usage, attempt, rid


def test_atomic_failure_cleanup(state):

    db, idem, usage, attempt, rid = state

    assert finalize_failed_request(
        db,
        USER,
        KEY,
        attempt,
        rid,
    )

    assert idem.get_request(
        USER, KEY
    )["status"] == "failed"

    assert usage.get_request(
        rid
    )["status"] == "released"


def test_cleanup_rollback(state):

    db, idem, usage, attempt, rid = state

    # Idempotency 상태 변경에서 강제로 실패
    with db.connection() as conn:

        conn.execute("""
            CREATE TRIGGER force_cleanup_failure
            BEFORE UPDATE ON chat_idempotency_requests
            BEGIN
                SELECT RAISE(ABORT, 'test failure');
            END
        """)

    with pytest.raises(sqlite3.IntegrityError):

        finalize_failed_request(
            db,
            USER,
            KEY,
            attempt,
            rid,
        )

    assert usage.get_request(
        rid
    )["status"] == "reserved"

    assert idem.get_request(
        USER, KEY
    )["status"] == "processing"


def test_stale_cleanup_rejected(state):

    db, idem, usage, attempt, rid = state

    assert not finalize_failed_request(
        db,
        USER,
        KEY,
        "invalid-attempt",
        rid,
    )

    assert usage.get_request(
        rid
    )["status"] == "reserved"

    assert idem.get_request(
        USER, KEY
    )["status"] == "processing"


def test_cleanup_can_repeat(state):

    db, idem, usage, attempt, rid = state

    for _ in range(2):

        finalize_failed_request(
            db,
            USER,
            KEY,
            attempt,
            rid,
        )

    assert usage.get_usage(
        USER, WEEK
    )["remaining"] == 5


def test_atomic_startup_recovery(state):

    db, idem, usage, _, rid = state

    recovered = recover_pending_requests(
        db,
        include_idempotency=True,
    )

    assert recovered == {
        "usage": 1,
        "requests": 1,
    }

    assert usage.get_request(
        rid
    )["status"] == "released"

    assert idem.get_request(
        USER, KEY
    )["status"] == "failed"


def test_startup_recovery_idempotent(state):

    db, _, _, _, _ = state

    recover_pending_requests(
        db,
        include_idempotency=True,
    )

    assert recover_pending_requests(
        db,
        include_idempotency=True,
    ) == {
        "usage": 0,
        "requests": 0,
    }


def test_startup_recovery_rollback(state):

    db, idem, usage, _, rid = state

    with db.connection() as conn:

        conn.execute("""
            CREATE TRIGGER force_recovery_failure
            BEFORE UPDATE ON chat_idempotency_requests
            BEGIN
                SELECT RAISE(ABORT, 'test recovery failure');
            END
        """)

    with pytest.raises(sqlite3.IntegrityError):

        recover_pending_requests(
            db,
            include_idempotency=True,
        )

    assert usage.get_request(
        rid
    )["status"] == "reserved"

    assert idem.get_request(
        USER, KEY
    )["status"] == "processing"


def test_committed_usage_is_preserved(state):

    db, _, usage, _, _ = state

    committed = usage.reserve(
        USER,
        WEEK,
        "sse",
    )

    usage.commit(committed)

    recover_pending_requests(
        db,
        include_idempotency=True,
    )

    assert usage.get_request(
        committed
    )["status"] == "committed"
